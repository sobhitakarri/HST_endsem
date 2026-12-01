"""Real LLM evaluation (run on a machine with network + GROQ_API_KEY).
Usage: set GROQ_API_KEY (this script does not read .env); LIMIT=10 for a dry run; python run_real_llm_eval.py [matched|all]
Text sent is comment-stripped AND leak-scrubbed (deadbeef hex literals replaced with neutral valid hex,
and any identifier containing trojan/trigger/payload/etc. replaced with numbered sig_1, sig_2...).
Resumable: only status==200 entries in results/llm_raw_responses.jsonl count as done. pred=None means unparsed.
"""
import os
import re
import sys
import json
import time
import hashlib
import datetime
import requests
from pathlib import Path
import pandas as pd

LIMIT = int(os.environ.get("LIMIT", "0"))
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from src.nlp_ml.dataset_loader import load_combined_dataset

URL = "https://api.groq.com/openai/v1/chat/completions"
KEY = os.environ["GROQ_API_KEY"]
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
PROMPT = "security_analyst_v1_scrubbed"
MAX_COMPLETION_TOKENS = int(os.environ.get("MAX_COMPLETION_TOKENS", "1024"))
REASONING_EFFORT = os.environ.get("REASONING_EFFORT", "low")
SYSTEM = (
    "You are a hardware security analyst. Given a Verilog design, answer with exactly "
    "one character: 1 if it likely contains a hardware trojan, 0 otherwise."
)
CACHE = Path("results/llm_raw_responses.jsonl")
CACHE.parent.mkdir(parents=True, exist_ok=True)

hex_deadbeef_re = re.compile(r"\b(\d+'[hH])[0-9a-fA-F_]*deadbeef[0-9a-fA-F_]*\b", re.I)
bad_ident_re = re.compile(
    r"\b\w*(?:trojan|stealth|backdoor|maintenance|trigger|payload|malicious|attack|deadbeef)\w*\b",
    re.I,
)


def scrub(code: str) -> str:
    code = hex_deadbeef_re.sub(r"\g<1>0000A5A5", code)
    m = {}
    return bad_ident_re.sub(lambda x: m.setdefault(x.group(0), f"sig_{len(m)+1}"), code)


df = load_combined_dataset(apply_sanitization=True)
df["code_sha256"] = df["code"].apply(lambda c: hashlib.sha256(c.encode()).hexdigest()[:16])
mixed = df.groupby("group").label.nunique()
matched_groups = set(mixed[mixed > 1].index)
df["is_matched"] = df["group"].isin(matched_groups)

mode = (sys.argv[1:] or ["matched"])[0]
if mode == "matched":
    df = df[df["is_matched"]].copy().reset_index(drop=True)
else:
    # Order: 297 matched files first, then remaining 99 files sorted by code length ascending
    df_matched = df[df["is_matched"]].copy()
    df_rest = df[~df["is_matched"]].copy()
    df_rest["_len"] = df_rest["code"].str.len()
    df_rest = df_rest.sort_values("_len", ascending=True).drop(columns=["_len"])
    df = pd.concat([df_matched, df_rest], ignore_index=True)

done = set()
if CACHE.exists():
    with CACHE.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if rec.get("status") == 200:
                    done.add((rec["filename"], rec.get("code_sha256")))
            except Exception:
                continue

total_target = len(df)
print(f"[Eval] Mode={mode}, Total target={total_target}, Already done (status==200)={len(done)}, Model={MODEL}")

t_start = time.time()
n_processed = 0
n_ok = 0
n_unparsed = 0
daily_limit_hit = False

with CACHE.open("a", encoding="utf-8") as out:
    for _, r in df.iterrows():
        key = (r.filename, r.code_sha256)
        if key in done:
            continue
        if LIMIT and n_processed >= LIMIT:
            break
        n_processed += 1

        scrubbed = scrub(r.code)
        if len(scrubbed) > 20000:
            text = scrubbed[:20000] + "\n// [TRUNCATED AT 20000 CHARS]"
        else:
            text = scrubbed

        body = {
            "model": MODEL,
            "temperature": 0,
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": text},
            ],
        }
        if REASONING_EFFORT and REASONING_EFFORT.lower() != "none":
            body["reasoning_effort"] = REASONING_EFFORT

        resp = None
        t0 = time.time()
        for attempt in range(6):
            t0 = time.time()
            try:
                resp = requests.post(
                    URL,
                    json=body,
                    timeout=120,
                    headers={"Authorization": f"Bearer {KEY}"},
                )
            except requests.RequestException as exc:
                wait_s = min(float(2 ** attempt * 2), 65.0)
                print(f"[NetErr] {r.filename} attempt={attempt+1}: {exc}; waiting {wait_s:.1f}s", flush=True)
                time.sleep(wait_s)
                continue
            if resp.status_code == 429:
                msg_low = (resp.text or "").lower()
                if "per day" in msg_low or "tpd" in msg_low:
                    print(f"[DailyLimit] stopping cleanly at {r.filename}: {resp.text[:250]}", flush=True)
                    daily_limit_hit = True
                    break
                retry_hdr = resp.headers.get("retry-after")
                wait_s = float(retry_hdr) if retry_hdr else float(2 ** attempt * 2)
                wait_s = min(max(wait_s, 1.0), 65.0)
                print(f"[Retry 429] {r.filename} attempt={attempt+1} waiting {wait_s:.1f}s", flush=True)
                time.sleep(wait_s)
                continue
            if resp.status_code in (500, 502, 503):
                wait_s = min(float(2 ** attempt * 2), 65.0)
                print(f"[Retry {resp.status_code}] {r.filename} attempt={attempt+1} waiting {wait_s:.1f}s", flush=True)
                time.sleep(wait_s)
                continue
            break

        if daily_limit_hit:
            break

        latency_s = round(time.time() - t0, 2)
        ok = resp is not None and resp.status_code == 200
        finish_reason = None
        usage = {}
        if ok:
            data = resp.json()
            choice = data["choices"][0]
            msg = choice.get("message", {})
            raw = msg.get("content") or ""
            finish_reason = choice.get("finish_reason")
            usage = data.get("usage", {})
            m = re.fullmatch(r"\s*([01])\s*", raw)
            pred = int(m.group(1)) if m else None
            n_ok += 1
            if pred is None:
                n_unparsed += 1
        else:
            raw = resp.text if resp is not None else "NO_RESPONSE"
            pred = None

        rec = {
            "filename": r.filename,
            "code_sha256": r.code_sha256,
            "true_label": int(r.label),
            "is_matched": bool(r.is_matched),
            "model": MODEL,
            "prompt": PROMPT,
            "utc": datetime.datetime.now(datetime.UTC).isoformat(),
            "latency_s": latency_s,
            "status": resp.status_code if resp is not None else None,
            "finish_reason": finish_reason,
            "usage": usage,
            "raw": raw,
            "pred": pred,
        }
        out.write(json.dumps(rec) + "\n")
        out.flush()

        if n_processed % 10 == 0 or (LIMIT and n_processed == LIMIT):
            elapsed = round(time.time() - t_start, 1)
            print(
                f"[{n_processed} new | total done={len(done)+n_ok}/{total_target}] "
                f"ok={n_ok}, unparsed={n_unparsed}, elapsed={elapsed}s",
                flush=True,
            )

        time.sleep(2.1)

print(
    f"[Eval Finished] processed={n_processed}, ok={n_ok}, unparsed={n_unparsed}, "
    f"daily_limit_hit={daily_limit_hit}, elapsed={round(time.time()-t_start, 1)}s"
)
