# LogMedic — backend incident copilot

Paste a raw backend log excerpt, get a structured diagnosis:
**root cause → evidence → immediate mitigation → verification checklist**.

LogMedic is built around a small open model (2B base + LoRA adapter) that you
can self-host next to your log pipeline, so production logs never have to leave
your network for a frontier-model API. It was built for
[Holiday Hacks](https://luma.com/holiday-hacks) (Best Use of Adaption track)
using [Adaption](https://adaptionlabs.ai) end to end: dataset adaptation,
training, and evaluation.

- **Model (open weights):** https://huggingface.co/audience024/adaption_logmedic_incident_diagnosis
- **Base model:** Qwen/Qwen3.5-2B, LoRA SFT adapter
- **License:** Apache-2.0 (this repo)

## Quick start

No dependencies for the demo path (Python ≥ 3.10, standard library only):

```bash
git clone https://github.com/audience024/logmedic.git && cd logmedic
pip install .

# Rule-based demo mode — works out of the box, clearly labelled as demo
logmedic diagnose examples/db-connection-pool.log --backend demo

# Pipe logs from anywhere
kubectl logs deploy/payment-worker --tail=200 | logmedic diagnose --json

# Web UI
logmedic serve --port 8000   # http://127.0.0.1:8000
```

Example output (demo mode):

```
Root cause: Database connection pool exhaustion: all pooled connections are
in use and new requests queue until they time out.

Evidence:
  - HikariPool-1 - Pool stats (total=50, active=50, idle=0, waiting=137)
  ...

Immediate mitigation:
  - Check for leaked/long-held connections and slow transactions holding them.
  ...

Verification:
  - Pool active/idle counts return to normal range.
  ...

[demo mode: rule-based match, not model output]
```

## Inference backends

| Backend | Command | What it does |
|---|---|---|
| `demo` | `--backend demo` | Keyword rules over 12 failure categories. Zero setup; for trying the UX. **Not the model** — output is labelled demo mode. |
| `local` | `--backend local` | Loads Qwen/Qwen3.5-2B + the published LoRA adapter with transformers/PEFT. `pip install 'logmedic[local]'`. Override with `LOGMEDIC_BASE_MODEL` / `LOGMEDIC_ADAPTER` (HF id or local path). |
| `api` | `--backend api` | Any OpenAI-compatible chat endpoint. Set `LOGMEDIC_API_BASE`, `LOGMEDIC_API_KEY`, `LOGMEDIC_API_MODEL`. |
| `auto` (default) | — | `api` if the env vars are set, otherwise `demo`. |

Docker:

```bash
docker build -t logmedic .
docker run -p 8000:8000 logmedic
```

## Architecture

```
log excerpt ──► CLI / Web UI ──► backend ──► structured Diagnosis
                                  ├─ demo   (rules.py, 12 categories)
                                  ├─ local  (transformers + PEFT adapter)
                                  └─ api    (OpenAI-compatible endpoint)
```

The model is trained to emit exactly four sections (Root cause / Evidence /
Immediate mitigation / Verification); `core.parse_model_output` parses that
format and never drops unstructured output. The 12 trained failure categories:
DB connection-pool exhaustion, slow SQL, Redis eviction/miss storm, Kafka
consumer lag, upstream failure/429, Kubernetes OOMKilled, DNS failure, TLS
certificate expiry, disk full, bad deploy/config, JVM GC/heap OOM, and
thread-pool saturation. English and Chinese log prompts are both in the
training data.

## How Adaption was used (evidence chain)

1. **Seed dataset (self-generated, 1,200 rows).** Synthetic backend-incident
   cases across the 12 categories above (100 each): anonymized log excerpt →
   structured diagnosis. No real company or personal data.
2. **Adaptive Data.** The seed set was uploaded to Adaption and processed with
   Adaptive Data. Reported data quality improved from **8/10 to 9.1/10**
   (grade B → A) over the 1,200 rows.
3. **AutoScientist training.** Instruction tuning (LoRA SFT, 3 epochs) on
   **Qwen/Qwen3.5-2B**, fully automated by AutoScientist.
4. **Evaluation.** Adaption's evaluation reported a **97% win rate vs. the
   base model** (base: 3%). See `win-rates.png` / `training-metrics.png` in
   the model repo.
5. **Open release.** The adapter is published on Hugging Face (link above) and
   this copilot app is open source, so the whole loop — data → training →
   evaluation → self-hosted inference — is reproducible.
6. **Cost.** Total spend was **12 Adaption credits** (Adaptive Data
   processing; the training run itself was covered by a platform voucher).

## Limitations & disclaimer

- Training data is **synthetic**. Real incidents are messier: mixed failures,
  cascading errors, and vocabulary the model has never seen.
- Diagnoses are **hypotheses for an on-call engineer to verify**, not
  automated remediation. Always confirm root cause before acting, especially
  before restarts, rollbacks, or scaling changes in production.
- The 2B model is small by design (cheap, self-hostable); expect it to be
  weaker than frontier models on novel or multi-cause incidents.
- Demo mode is keyword matching, not the model — it exists so the project
  runs with zero setup, and it labels itself in every output.
- Scrub secrets/PII from logs before sending them to any external API backend.

## Development

```bash
python -m unittest discover -s tests -v
```

## License

Apache-2.0. See [LICENSE](LICENSE).
