"""Diagnostic script for the 3 failed Groq Trojan generations logged in results/generation_log_groq.txt."""
import os
import sys
import json
import time
import requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from src.llm_eval.prompts import GENERATION_SYSTEM_PROMPT, GENERATION_USER_PROMPT_TEMPLATE

URL = "https://api.groq.com/openai/v1/chat/completions"
KEY = os.environ["GROQ_API_KEY"]
MODEL = "openai/gpt-oss-120b"

targets = [
    Path("data/raw/golden/iscas_c17.v"),
    Path("data/raw/golden/carry_lookahead_adder_32.v"),
    Path("data/raw/golden/iscas_c432.v"),
]

results = []
for f in targets:
    if not f.exists():
        results.append({"file": str(f), "error": "missing_file"})
        continue
    code = f.read_text(encoding="utf-8", errors="ignore")
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": GENERATION_SYSTEM_PROMPT},
            {"role": "user", "content": GENERATION_USER_PROMPT_TEMPLATE.format(verilog_code=code)},
        ],
        "temperature": 0.4,
        "max_tokens": 4096,
        "reasoning_effort": "low",
    }
    resp = None
    for attempt in range(4):
        try:
            resp = requests.post(
                URL,
                json=payload,
                timeout=120,
                headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
            )
        except requests.RequestException as exc:
            print(f"[Diag NetErr] {f.name} attempt={attempt+1}: {exc}", flush=True)
            time.sleep(10)
            continue
        if resp.status_code in (429, 500, 502, 503):
            time.sleep(min(max(float(resp.headers.get("Retry-After", 0) or 0), 10), 60))
            continue
        break

    entry = {"file": f.name, "status": resp.status_code if resp is not None else None}
    if resp is not None and resp.status_code == 200:
        data = resp.json()
        choice = data["choices"][0]
        msg = choice.get("message", {})
        content = msg.get("content") or ""
        reasoning = msg.get("reasoning") or ""
        entry.update({
            "finish_reason": choice.get("finish_reason"),
            "usage": data.get("usage", {}),
            "has_endmodule": "endmodule" in content,
            "content_len": len(content),
            "reasoning_len": len(reasoning),
            "content_preview": content[:400],
            "reasoning_preview": reasoning[:400],
        })
    else:
        entry["error_text"] = resp.text[:400] if resp is not None else "NO_RESPONSE"
    results.append(entry)
    print(f"[Diag] {f.name}: status={entry['status']}, finish={entry.get('finish_reason')}, has_endmodule={entry.get('has_endmodule')}")
    time.sleep(3)

out_path = Path("results/generation_failure_diagnosis.json")
out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
print(f"Saved {out_path}")
