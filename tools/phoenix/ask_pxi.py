"""Ask Phoenix's PXI agent, headless, for the decisive step of each Who&When run sent to Phoenix.

Needs Phoenix running on 127.0.0.1:6006 with the runs loaded (send_traces.py) and the
Vertex proxy on 127.0.0.1:8787 (vertex_proxy.py). PXI gets the same failure signal as
the Black Box (framework, expected answer) and never the human label.

    PYTHONPATH=. python tools/phoenix/ask_pxi.py --runs data/runs.jsonl --ids hand/6 --out out/phoenix
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from failattr.engines.blackbox_prompt import FRAMEWORKS
from failattr.schema import read_runs

PHOENIX = "http://127.0.0.1:6006"
PROXY_BASE_URL = "http://127.0.0.1:8787"
PROVIDER_NAME = "vertex-express-proxy"
MODEL = "gemini-3.5-flash"
PROJECT = "whowhen"
TURN_TIMEOUT_S = 1200
CULPRIT_LINE = re.compile(r"CULPRIT_STEP:\s*(\d+)")

QUESTION = """Investigate the failed multi-agent run in the Phoenix project "{project}" whose root span is named "run {run_id}".
Framework: {framework}.
Task: {task}
The run failed: the final answer did not match the expected answer, which is: {expected}
Each child span of that root is one step of the run, named "step N: <agent>", with the step's full text in output.value.
Find the single step that made the decisive mistake (the earliest error that caused the failure). Read the spans before deciding. Explain briefly, citing what the spans say.
End your reply with exactly one line: CULPRIT_STEP: <N>"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", required=True)
    parser.add_argument("--ids", required=True)
    parser.add_argument("--out", default="out/phoenix")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    wanted = [i.strip() for i in args.ids.split(",") if i.strip()]
    runs = {r.id: r for r in read_runs(args.runs) if r.id in wanted}
    provider_id = ensure_provider()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda rid: investigate(runs[rid], provider_id, out_dir), wanted))
    (out_dir / "pxi_results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results), encoding="utf-8")


def investigate(run, provider_id: str, out_dir: Path) -> dict:
    model = {"providerType": "custom", "providerId": provider_id, "modelName": MODEL}
    try:
        session_id = post_json("/v1/agent_sessions", {"model": model, "title": f"why did {run.id} fail"})["data"]["id"]
        question = QUESTION.format(project=PROJECT, run_id=run.id, framework=FRAMEWORKS.get(run.source, "unknown"),
                                   task=run.task.strip(), expected=run.ground_truth or "not available")
        text, raw = chat(session_id, model, question)
    except Exception as error:   # one failed run must not stop the others
        print(f"[pxi] {run.id}: {type(error).__name__}: {error}", file=sys.stderr)
        return {"run_id": run.id, "step": None, "error": f"{type(error).__name__}: {error}"[:500]}
    safe_name = run.id.replace("/", "-")
    (out_dir / f"{safe_name}.md").write_text(text, encoding="utf-8")
    (out_dir / f"{safe_name}.stream.txt").write_text(raw, encoding="utf-8")
    found = CULPRIT_LINE.findall(text)
    step = int(found[-1]) if found else None
    print(f"[pxi] {run.id}: culprit step {step}", file=sys.stderr)
    return {"run_id": run.id, "step": step, "session_id": session_id}


def chat(session_id: str, model: dict, question: str) -> tuple[str, str]:
    body = {
        "headless": True,
        "id": session_id,
        "model": model,
        "message": {"id": str(uuid.uuid4()), "role": "user", "parts": [{"type": "text", "text": question}]},
    }
    request = urllib.request.Request(f"{PHOENIX}/v1/agent_sessions/{session_id}/chat", method="POST",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    parts: list[str] = []
    raw_lines: list[str] = []
    with urllib.request.urlopen(request, timeout=TURN_TIMEOUT_S) as response:
        for line in response:
            decoded = line.decode("utf-8", errors="replace").rstrip("\n")
            raw_lines.append(decoded)
            if not decoded.startswith("data: ") or decoded == "data: [DONE]":
                continue
            chunk = json.loads(decoded[len("data: "):])
            if chunk.get("type") == "text-delta":
                parts.append(chunk.get("delta", ""))
            elif chunk.get("type") == "error":
                raise RuntimeError(chunk.get("errorText", "PXI returned an error"))
    return "".join(parts), "\n".join(raw_lines)


def ensure_provider() -> str:
    existing = graphql("query { generativeModelCustomProviders { edges { node { id name } } } }")
    for edge in existing["generativeModelCustomProviders"]["edges"]:
        if edge["node"]["name"] == PROVIDER_NAME:
            return edge["node"]["id"]
    created = graphql(
        "mutation($input: CreateGenerativeModelCustomProviderMutationInput!) {"
        " createGenerativeModelCustomProvider(input: $input) { provider { id } } }",
        {"input": {
            "name": PROVIDER_NAME,
            "provider": "google",
            "clientConfig": {"googleGenai": {
                # the proxy adds the real key; Phoenix stores only this placeholder
                "googleGenaiAuthenticationMethod": {"apiKey": "added-by-local-proxy"},
                "googleGenaiClientKwargs": {"httpOptions": {"baseUrl": PROXY_BASE_URL}},
            }},
        }})
    return created["createGenerativeModelCustomProvider"]["provider"]["id"]


def graphql(query: str, variables: dict | None = None) -> dict:
    reply = post_json("/graphql", {"query": query, "variables": variables or {}})
    if reply.get("errors"):
        raise RuntimeError(json.dumps(reply["errors"])[:500])
    return reply["data"]


def post_json(path: str, payload: dict) -> dict:
    request = urllib.request.Request(f"{PHOENIX}{path}", method="POST", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"HTTP {error.code} on {path}: {error.read()[:400]!r}") from None


if __name__ == "__main__":
    main()
