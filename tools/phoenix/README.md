# Phoenix side-by-side

Loads Who&When runs into a local [Arize Phoenix](https://github.com/Arize-ai/phoenix) and asks its PXI agent, headless, which step caused each failure, so its answers can be compared with the Black Box's on the same runs. These scripts are an experiment, not part of the `failattr` package. Phoenix lives in its own environment, so the package gains no dependency.

## Run it

```bash
# 1. Phoenix in its own environment (Python 3.11+; tested with arize-phoenix 22.1.0)
py -3.12 -m venv ext/phoenix-venv
ext/phoenix-venv/Scripts/python -m pip install "arize-phoenix==22.1.0" arize-phoenix-otel \
    openinference-semantic-conventions opentelemetry-sdk opentelemetry-exporter-otlp-proto-http
PHOENIX_WORKING_DIR=ext/phoenix-data PHOENIX_HOST=127.0.0.1 ext/phoenix-venv/Scripts/phoenix serve

# 2. The Vertex proxy (another terminal)
PYTHONPATH=. python tools/phoenix/vertex_proxy.py

# 3. Send runs, then ask PXI
PYTHONPATH=. ext/phoenix-venv/Scripts/python tools/phoenix/send_traces.py --runs data/runs.jsonl --ids hand/6,algorithm/81
PYTHONPATH=. python tools/phoenix/ask_pxi.py --runs data/runs.jsonl --ids hand/6,algorithm/81 --out out/phoenix
```

Then open http://127.0.0.1:6006. The `whowhen` project has the traces, and each PXI investigation is saved as an agent session.

## Why the proxy

Phoenix's Gemini provider calls the Gemini Developer API, which blocks Vertex AI express-mode keys. `vertex_proxy.py` forwards the same request to Vertex and adds the key from `.env`, so Phoenix stores only a placeholder. It listens on 127.0.0.1 only, and it retries rate limits the same way the Black Box's own client does.

## Fairness

- PXI gets the same redacted, untruncated step text and the same failure signal as the Black Box: framework, task and expected answer.
- The human label is removed before anything is sent.
- PXI uses the same model, `gemini-3.5-flash`.
- PXI runs with its default headless tools, which let it query spans through Phoenix's own API.
