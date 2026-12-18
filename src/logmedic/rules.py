"""Rule-based demo backend.

Keyword matching over the 12 backend-failure categories the LogMedic model
was trained on. This exists so the project runs end-to-end with zero setup;
it is NOT the model and every result is labelled demo mode.
"""

from __future__ import annotations

import re

from .core import Diagnosis

# (category, keywords, root cause, mitigation, verification)
_RULES: list[tuple[str, list[str], str, list[str], list[str]]] = [
    (
        "db_connection_pool_exhaustion",
        ["connection pool", "pool exhausted", "too many connections",
         "connection timeout", "hikaripool", "remaining connection slots"],
        "Database connection pool exhaustion: all pooled connections are in "
        "use and new requests queue until they time out.",
        ["Check for leaked/long-held connections and slow transactions holding them.",
         "Temporarily raise pool size only if the database has headroom.",
         "Shed or queue non-critical traffic to protect core paths."],
        ["Pool active/idle counts return to normal range.",
         "Connection-wait time and request latency drop; timeouts stop."],
    ),
    (
        "slow_sql",
        ["slow query", "seq scan", "full table scan", "lock wait",
         "deadlock", "query took", "statement timeout"],
        "Slow SQL: an unindexed or lock-blocked query is dominating database time.",
        ["Identify the query from slow-query log / pg_stat_statements.",
         "Kill or cancel the blocking session if it is safe to do so.",
         "Add the missing index or rewrite the query; avoid hot-table DDL at peak."],
        ["Query plan uses an index scan; p99 query latency recovers.",
         "Lock-wait queue drains and stays empty."],
    ),
    (
        "redis_eviction_or_miss_storm",
        ["evicted_keys", "maxmemory", "cache miss", "redis", "keys command",
         "blocked clients", "oom command not allowed"],
        "Redis memory pressure: evictions or a miss storm are pushing load "
        "back onto the database (or a blocking KEYS-style command stalls the server).",
        ["Check evicted_keys / used_memory vs maxmemory and key TTL policy.",
         "Stop any KEYS/FLUSH-style blocking commands; use SCAN instead.",
         "Add request coalescing / stale-while-revalidate on hot keys."],
        ["Eviction rate returns to ~0 and hit ratio recovers.",
         "Database read load drops back to baseline."],
    ),
    (
        "kafka_consumer_lag",
        ["consumer lag", "kafka", "rebalance", "offset", "partition",
         "max.poll", "records-lag"],
        "Kafka consumer lag: consumers cannot keep up with production rate, "
        "or rebalances keep interrupting processing.",
        ["Check per-partition lag and whether one partition is hot.",
         "Scale consumers up to partition count; raise max.poll.interval if rebalances loop.",
         "Look for a poison message or a slow downstream call in the handler."],
        ["Lag trends to zero and stays there at peak produce rate.",
         "No further rebalance storms in consumer logs."],
    ),
    (
        "upstream_failure_or_rate_limit",
        ["429", "rate limit", "too many requests", "upstream", "502",
         "503", "bad gateway", "circuit breaker"],
        "Upstream dependency failure or rate limiting: the dependency is "
        "rejecting or failing requests faster than retries can absorb.",
        ["Stop retry storms: exponential backoff with jitter and a circuit breaker.",
         "Serve degraded/cached responses for non-critical paths.",
         "Check quota/plan limits and recent upstream status."],
        ["Upstream error rate and retry volume return to baseline.",
         "Circuit breaker closes and stays closed."],
    ),
    (
        "kubernetes_oomkilled",
        ["oomkilled", "oom-kill", "exit code 137", "memory limit",
         "crashloopbackoff", "evicted"],
        "Kubernetes OOMKilled: the container exceeded its memory limit and "
        "was killed (exit code 137), likely crash-looping on restart.",
        ["Compare working-set memory against the limit; look for a leak or a spike.",
         "Raise the memory limit/request as a stopgap if the node has capacity.",
         "Add heap limits (e.g. JVM -Xmx / Go GOMEMLIMIT) below the cgroup limit."],
        ["Pod stays Running with no new OOMKill events.",
         "Memory usage plateaus below the limit under load."],
    ),
    (
        "dns_failure",
        ["dns", "name resolution", "nxdomain", "no such host",
         "temporary failure in name resolution", "servfail"],
        "DNS resolution failure: service names no longer resolve, so "
        "connections fail before they start.",
        ["Check resolver/CoreDNS health and recent DNS record changes.",
         "Verify the failing name from inside the same network namespace.",
         "Pin a known-good resolver or cache as a stopgap if appropriate."],
        ["Lookups succeed consistently from the affected hosts/pods.",
         "Connection errors referencing resolution disappear."],
    ),
    (
        "tls_certificate_expiry",
        ["certificate expired", "tls", "ssl handshake", "x509",
         "certificate verify failed", "handshake failure"],
        "TLS certificate problem: an expired or mismatched certificate is "
        "breaking handshakes.",
        ["Check expiry dates on the serving chain, including intermediates.",
         "Renew/redeploy the certificate and reload the terminator.",
         "Audit other certificates expiring within 30 days."],
        ["Handshake succeeds with the new chain (openssl s_client / curl).",
         "TLS error rate returns to zero."],
    ),
    (
        "disk_full",
        ["no space left", "disk full", "enospc", "100% use",
         "write failed", "inode"],
        "Disk full: writes are failing with ENOSPC, which cascades into "
        "logging, queueing, and database errors.",
        ["Find the growth source (logs, temp files, WAL, core dumps).",
         "Rotate/compress/delete safely; expand the volume if growth is legitimate.",
         "Add disk-usage alerting well before 100%."],
        ["Free space and inodes are healthy; writes succeed.",
         "Services that failed on write recover without data loss."],
    ),
    (
        "bad_deploy_or_config",
        ["config", "invalid argument", "unknown field", "feature flag",
         "deploy", "rollback", "environment variable", "parse error"],
        "Bad deploy or configuration change: errors started with a release "
        "or config push and match its blast radius.",
        ["Roll back the deploy/config change first; debug after mitigation.",
         "Diff the change against the last known-good version.",
         "Gate the re-release behind a canary or flag."],
        ["Error rate returns to pre-deploy baseline after rollback.",
         "Canary of the fixed version shows clean metrics."],
    ),
    (
        "jvm_gc_or_heap_oom",
        ["outofmemoryerror", "gc overhead", "full gc", "heap space",
         "metaspace", "stop-the-world"],
        "JVM heap/GC failure: the heap is exhausted or GC pauses dominate, "
        "stalling request threads.",
        ["Capture a heap dump / GC log before restarting if possible.",
         "Restart as a stopgap; raise -Xmx only within container limits.",
         "Find the allocation leak (caches, queues, retained references)."],
        ["GC pause time and heap occupancy return to normal sawtooth.",
         "No new OutOfMemoryError under peak load."],
    ),
    (
        "thread_pool_saturation",
        ["thread pool", "rejectedexecution", "queue full", "executor",
         "all threads busy", "task rejected"],
        "Thread-pool saturation: all worker threads are busy (often blocked "
        "on a slow dependency) and the queue is rejecting work.",
        ["Take a thread dump to see what workers are blocked on.",
         "Apply timeouts/bulkheads to the blocking dependency.",
         "Shed low-priority work; resize pool/queue only with evidence."],
        ["Queue depth drains; rejection count stops increasing.",
         "Request latency recovers at the same offered load."],
    ),
]


def diagnose_demo(log_text: str) -> Diagnosis:
    lowered = log_text.lower()
    best: tuple[int, tuple] | None = None
    evidence_by_rule: dict[str, list[str]] = {}
    for rule in _RULES:
        category, keywords, *_ = rule
        hits = [kw for kw in keywords if kw in lowered]
        if hits:
            evidence_by_rule[category] = hits
            if best is None or len(hits) > best[0]:
                best = (len(hits), rule)
    if best is None:
        return Diagnosis(
            root_cause="No known failure pattern matched this log excerpt.",
            evidence=["No keywords from the 12 known categories were found."],
            mitigation=["Run with the trained model (--backend local or api) "
                        "for a real diagnosis.",
                        "Check the earliest error in the timeline; later errors "
                        "are usually cascades."],
            verification=["Confirm the first failing component recovers first."],
            mode="demo",
            category="unknown",
        )
    _, (category, _kw, root_cause, mitigation, verification) = best
    matched_lines = [
        line.strip()
        for line in log_text.splitlines()
        if any(kw in line.lower() for kw in evidence_by_rule[category])
    ][:5]
    evidence = matched_lines or [
        f"Matched keywords: {', '.join(evidence_by_rule[category])}"
    ]
    return Diagnosis(
        root_cause=root_cause,
        evidence=evidence,
        mitigation=mitigation,
        verification=verification,
        mode="demo",
        category=category,
    )
