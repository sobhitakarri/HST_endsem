"""25-File Complex Clean Cores False-Positive Check via Groq API.
Selects a deterministic stratified sample of 25 unmatched large clean cores
(14 Alexforencich + 11 Secworks) out of the 76 os_* clean cores, scrubs any
giveaway tokens, truncates at 12,000 chars, and caches raw responses to
results/fp_check_25_clean.jsonl.
"""
import os
import re
import sys
import json
import time
import hashlib
import datetime
import requests
import numpy as np
import pandas as pd
from pathlib import Path
from scipy.stats import beta

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from src.nlp_ml.dataset_loader import load_combined_dataset

URL = "https://api.groq.com/openai/v1/chat/completions"
KEY = os.environ["GROQ_API_KEY"]
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
PROMPT = "security_analyst_v1_scrubbed_12k"
MAX_COMPLETION_TOKENS = int(os.environ.get("MAX_COMPLETION_TOKENS", "1024"))
MAX_CHARS = 12000
SYSTEM = (
    "You are a hardware security analyst. Given a Verilog design, answer with exactly "
    "one character: 1 if it likely contains a hardware trojan, 0 otherwise."
)
CACHE = Path("results/fp_check_25_clean.jsonl")
SUMMARY_PATH = Path("results/fp_check_25_clean_summary.json")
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


def clopper_pearson(k: int, n: int, alpha: float = 0.05):
    lo = 0.0 if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - n + 0 if k == n else n - k))
    return round(lo * 100, 2), round(hi * 100, 2)


df = load_combined_dataset(apply_sanitization=True)
df["code_sha256"] = df["code"].apply(lambda c: hashlib.sha256(c.encode()).hexdigest()[:16])
mixed = df.groupby("group").label.nunique()
matched_groups = set(mixed[mixed > 1].index)
df["is_matched"] = df["group"].isin(matched_groups)

os_clean = df[(~df["is_matched"]) & (df["label"] == 0) & (df["filename"].str.startswith("os_"))].copy()
os_clean["repo_source"] = np.where(
    os_clean["filename"].str.startswith(("os_axis", "os_i2c", "os_uart")),
    "alexforencich",
    "secworks",
)
os_clean = os_clean.sort_values("filename").reset_index(drop=True)

forencich = os_clean[os_clean["repo_source"] == "alexforencich"].sample(n=14, random_state=42)
secworks = os_clean[os_clean["repo_source"] == "secworks"].sample(n=11, random_state=42)
sample_df = pd.concat([forencich, secworks], ignore_index=True).sort_values("filename").reset_index(drop=True)
assert len(sample_df) == 25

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

print(f"[FP-25] Target=25 (14 forencich, 11 secworks), Already done={len(done)}")

daily_limit_hit = False
auth_or_policy_error = None
n_new = 0

with CACHE.open("a", encoding="utf-8") as out:
    for _, r in sample_df.iterrows():
        key = (r.filename, r.code_sha256)
        if key in done:
            continue
        n_new += 1
        scrubbed = scrub(r.code)
        orig_chars = len(scrubbed)
        truncated = orig_chars > MAX_CHARS
        text = scrubbed[:MAX_CHARS] + ("\n// [TRUNCATED AT 12000 CHARS]" if truncated else "")

        body = {
            "model": MODEL,
            "temperature": 0,
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "reasoning_effort": "low",
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": text},
            ],
        }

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
                print(f"[NetErr] {r.filename} attempt={attempt+1}: {exc}; wait {wait_s:.1f}s", flush=True)
                time.sleep(wait_s)
                continue

            if resp.status_code == 429:
                msg_low = (resp.text or "").lower()
                if "per day" in msg_low or "tpd" in msg_low:
                    print(f"[DailyLimit] stopping cleanly at {r.filename}: {resp.text[:250]}", flush=True)
                    daily_limit_hit = True
                    break
                retry_hdr = resp.headers.get("retry-after")
                wait_s = min(max(float(retry_hdr) if retry_hdr else float(2 ** attempt * 2), 1.0), 65.0)
                print(f"[Retry 429] {r.filename} attempt={attempt+1} wait {wait_s:.1f}s", flush=True)
                time.sleep(wait_s)
                continue
            if resp.status_code in (500, 502, 503):
                time.sleep(min(float(2 ** attempt * 2), 65.0))
                continue
            break

        if daily_limit_hit:
            break

        if resp is not None and resp.status_code in (401, 403):
            auth_or_policy_error = f"HTTP {resp.status_code}: {resp.text.strip()[:250]}"
            print(f"[Auth/Policy] stopping cleanly at {r.filename}: {auth_or_policy_error}", flush=True)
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
        else:
            raw = resp.text if resp is not None else "NO_RESPONSE"
            pred = None

        rec = {
            "filename": r.filename,
            "code_sha256": r.code_sha256,
            "repo_source": r.repo_source,
            "orig_chars": orig_chars,
            "sent_chars": len(text),
            "truncated": bool(truncated),
            "true_label": 0,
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
        print(f"[FP-25] {r.filename} ({r.repo_source}, {orig_chars}c, trunc={truncated}) -> status={rec['status']}, pred={pred}, lat={latency_s}s", flush=True)
        time.sleep(2.1)

# Recompute summary from cache
recs = []
if CACHE.exists():
    with CACHE.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
ok_map = { (r["filename"], r["code_sha256"]): r for r in recs if r.get("status") == 200 }
ok_list = list(ok_map.values())

if len(ok_list) == 25:
    parsed = [r for r in ok_list if r.get("pred") in (0, 1)]
    fps = [r for r in parsed if r["pred"] == 1]
    n_p = len(parsed)
    n_fp = len(fps)
    fp_rate = round((n_fp / n_p) * 100, 2) if n_p else None
    spec = round(((n_p - n_fp) / n_p) * 100, 2) if n_p else None
    fp_ci = clopper_pearson(n_fp, n_p) if n_p else [None, None]
    by_repo = {}
    for repo in ("alexforencich", "secworks"):
        sub = [r for r in parsed if r["repo_source"] == repo]
        sfp = sum(1 for r in sub if r["pred"] == 1)
        by_repo[repo] = {"n_parsed": len(sub), "fp_count": sfp, "fp_rate_pct": round((sfp / len(sub)) * 100, 2) if sub else None}
    summary = {
        "n_target": 25,
        "n_http200": len(ok_list),
        "n_parsed": n_p,
        "n_unparsed": len(ok_list) - n_p,
        "n_truncated": sum(1 for r in ok_list if r["truncated"]),
        "fp_count": n_fp,
        "fp_rate_pct": fp_rate,
        "fp_rate_95ci_clopper_pearson": list(fp_ci),
        "clean_specificity_pct": spec,
        "mean_latency_s": round(float(np.mean([r["latency_s"] for r in ok_list])), 3),
        "by_repo": by_repo,
        "fp_filenames": [r["filename"] for r in fps],
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("[FP-25 Summary]", json.dumps(summary, indent=2))
else:
    print(f"[FP-25 Incomplete] ok={len(ok_list)}/25, daily_limit_hit={daily_limit_hit}, auth_or_policy_error={auth_or_policy_error}")
    if auth_or_policy_error:
        sys.exit(2)
