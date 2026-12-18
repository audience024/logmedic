"""Core types and output parsing for LogMedic."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

SECTIONS = ("root_cause", "evidence", "mitigation", "verification")

_HEADINGS = {
    "root cause": "root_cause",
    "evidence": "evidence",
    "immediate mitigation": "mitigation",
    "mitigation": "mitigation",
    "verification": "verification",
    "verification checklist": "verification",
}

PROMPT_TEMPLATE = """You are LogMedic, an incident-diagnosis assistant for backend systems.
Given the log excerpt below, respond with exactly these four sections:

Root cause: <most likely cause, one or two sentences>
Evidence: <log lines / signals that support it>
Immediate mitigation: <what to do right now to stop the bleeding>
Verification: <how to confirm the fix worked>

Log excerpt:
{log}
"""


@dataclass
class Diagnosis:
    root_cause: str
    evidence: list[str] = field(default_factory=list)
    mitigation: list[str] = field(default_factory=list)
    verification: list[str] = field(default_factory=list)
    mode: str = "demo"
    category: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    def render(self) -> str:
        lines = [f"Root cause: {self.root_cause}", "", "Evidence:"]
        lines += [f"  - {item}" for item in self.evidence] or ["  - (none)"]
        lines += ["", "Immediate mitigation:"]
        lines += [f"  - {item}" for item in self.mitigation] or ["  - (none)"]
        lines += ["", "Verification:"]
        lines += [f"  - {item}" for item in self.verification] or ["  - (none)"]
        if self.mode == "demo":
            lines += ["", "[demo mode: rule-based match, not model output]"]
        return "\n".join(lines)


def parse_model_output(text: str, mode: str) -> Diagnosis:
    """Parse the four-section format the model was trained to emit.

    Falls back to putting the whole text in root_cause if no headings match,
    so raw model output is never silently dropped.
    """
    buckets: dict[str, list[str]] = {name: [] for name in SECTIONS}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip().strip("*#").strip()
        match = re.match(r"^([A-Za-z ]+):\s*(.*)$", line)
        if match and match.group(1).strip().lower() in _HEADINGS:
            current = _HEADINGS[match.group(1).strip().lower()]
            if match.group(2):
                buckets[current].append(match.group(2))
        elif current and line:
            buckets[current].append(line.lstrip("-• ").strip())
    if not any(buckets.values()):
        return Diagnosis(root_cause=text.strip(), mode=mode)
    return Diagnosis(
        root_cause=" ".join(buckets["root_cause"]) or "(not stated)",
        evidence=buckets["evidence"],
        mitigation=buckets["mitigation"],
        verification=buckets["verification"],
        mode=mode,
    )


def diagnose(log_text: str, backend: str = "auto") -> Diagnosis:
    """Diagnose a log excerpt with the requested backend.

    backend: "demo" (rules), "api" (OpenAI-compatible endpoint),
    "local" (transformers + PEFT adapter), or "auto" (api if configured,
    otherwise demo).
    """
    from .backends import get_backend

    return get_backend(backend).diagnose(log_text)
