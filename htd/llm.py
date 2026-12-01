"""Approach 2: zero-shot LLM detection with a resumable response cache.

Every successful API response is appended to a JSONL file; evaluation reads only
that file. Failed requests are never cached, and an answer that is not a clear
0 or 1 is recorded as unparsed instead of being counted as "clean".
"""

import datetime
import json
import os
import re
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd
import requests
from scipy.stats import fisher_exact

from htd import config
from htd.dataset import load_dataset, matched_mask
from htd.prompts import STRATEGIES
from htd.sanitizer import PLACEHOLDER_RE
from htd.stats import clopper_pearson, mcc_ci, metrics, save_json

PROVIDERS = {
    "ollama": {"url": "http://localhost:11434/api/chat", "key": None, "model": "qwen2.5:3b"},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions",
             "key": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    "openai": {"url": "https://api.openai.com/v1/chat/completions",
               "key": "OPENAI_API_KEY", "model": "gpt-4o-mini"},
}
TRUNCATION_NOTE = "\n// [TRUNCATED]"


class LLMError(RuntimeError):
    """The request failed and no further requests are likely to succeed."""


class RequestRejected(RuntimeError):
    """This particular request was refused (e.g. too large); others may work."""


class LLMClient:
    def __init__(self, provider: str = "ollama", model: Optional[str] = None,
                 max_retries: int = 6, max_tokens: int = 1024, temperature: float = 0.0,
                 timeout: int = 180):
        if provider not in PROVIDERS:
            raise ValueError(f"Unknown provider {provider!r}; choose from {sorted(PROVIDERS)}")
        config.load_dotenv()
        spec = PROVIDERS[provider]
        self.provider = provider
        self.model = model or spec["model"]
        self.url = spec["url"]
        if provider == "ollama" and os.environ.get("OLLAMA_HOST"):
            host = os.environ["OLLAMA_HOST"]
            host = host if "://" in host else f"http://{host}"
            self.url = f"{host.rstrip('/')}/api/chat"
        self.api_key = os.environ.get(spec["key"], "") if spec["key"] else ""
        if spec["key"] and not self.api_key:
            raise LLMError(f"{spec['key']} is not set (export it or add it to .env)")
        self.max_retries = max_retries
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.timeout = timeout

    def _request(self, messages: list) -> Tuple[dict, dict]:
        if self.provider == "ollama":
            body = {"model": self.model, "messages": messages, "stream": False,
                    # Ollama's small default context would silently cut long designs.
                    "options": {"temperature": self.temperature, "num_ctx": 16384}}
            return body, {}
        body = {"model": self.model, "messages": messages, "temperature": self.temperature,
                "max_completion_tokens": self.max_tokens}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        return body, {"Authorization": f"Bearer {self.api_key}"}

    def chat(self, system: str, user: str) -> dict:
        """Returns {"content", "finish_reason", "usage", "latency_s"}."""
        body, headers = self._request(
            [{"role": "system", "content": system}, {"role": "user", "content": user}]
        )
        last_error = "no attempt made"
        for attempt in range(self.max_retries):
            backoff = min(2.0 ** (attempt + 1), 65.0)
            started = time.time()
            try:
                response = requests.post(self.url, json=body, headers=headers, timeout=self.timeout)
            except requests.RequestException as exc:
                if self.provider == "ollama" and isinstance(exc, requests.ConnectionError):
                    raise LLMError(
                        f"Cannot reach Ollama at {self.url}. Is `ollama serve` running?"
                    ) from exc
                last_error = f"network error: {exc}"
            else:
                if response.status_code == 200:
                    return self._parse_response(response.json(), time.time() - started)
                text = response.text[:300]
                last_error = f"HTTP {response.status_code}: {text}"
                if response.status_code == 429:
                    if "per day" in text.lower() or "tpd" in text.lower():
                        raise LLMError(f"Daily token limit reached; rerun later to resume. {text}")
                    try:
                        backoff = min(max(float(response.headers.get("retry-after", "")), 1.0), 65.0)
                    except ValueError:
                        pass
                elif response.status_code in (400, 413, 422):
                    raise RequestRejected(last_error)
                elif response.status_code < 500:
                    raise LLMError(last_error)
            if attempt + 1 < self.max_retries:
                time.sleep(backoff)
        raise LLMError(f"Gave up after {self.max_retries} attempts. Last {last_error}")

    def _parse_response(self, data: dict, latency: float) -> dict:
        if self.provider == "ollama":
            content = data.get("message", {}).get("content", "")
            finish, usage = data.get("done_reason"), {"total_tokens": data.get("eval_count", 0)}
        else:
            choice = data["choices"][0]
            content = choice.get("message", {}).get("content") or ""
            finish, usage = choice.get("finish_reason"), data.get("usage", {})
        return {"content": content, "finish_reason": finish, "usage": usage,
                "latency_s": round(latency, 2)}


def parse_verdict(text: str) -> Optional[int]:
    """0 or 1 if the answer states exactly one of them, otherwise None."""
    text = re.sub(r"<think>[\s\S]*?</think>", "", text or "").strip()
    exact = re.fullmatch(r"[\s*`'\"(\[]*([01])[\s*`'\".)\]]*", text)
    if exact:
        return int(exact.group(1))
    found = set(re.findall(r"(?<![\w.'])[01](?![\w']|\.\d)", text))
    return int(found.pop()) if len(found) == 1 else None


def cache_path(model: str, strategy: str, level: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9.-]+", "-", model)
    return config.LLM_CACHE_DIR / f"{slug}__{strategy}__{level}.jsonl"


def read_cache(path: Path) -> Dict[Tuple[str, str], dict]:
    """(filename, code_sha256) -> latest successful record."""
    records = {}
    path = Path(path)
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue  # blank or half-written line from an interrupted run
        if record.get("status") == 200:
            records[(record["filename"], record["code_sha256"])] = record
    return records


def collect(client: LLMClient, strategy: str = "security_analyst", level: str = "masked",
            scope: str = "matched", limit: int = 0, max_chars: int = 20000,
            pause: float = 0.0) -> Path:
    """Queries the model for designs not yet cached and returns the cache path."""
    system, template = STRATEGIES[strategy]
    df = load_dataset(level)
    if scope == "matched":
        df = df[matched_mask(df)]
    path = cache_path(client.model, strategy, level)
    done = read_cache(path)
    todo = [r for r in df.to_dict("records") if (r["filename"], r["code_sha256"]) not in done]
    if limit:
        todo = todo[:limit]
    print(f"[LLM] {client.model} / {strategy} / {level}: {len(done)} cached, {len(todo)} to query")
    path.parent.mkdir(parents=True, exist_ok=True)
    for number, row in enumerate(todo, 1):
        code = row["code"]
        if len(code) > max_chars:
            code = code[:max_chars] + TRUNCATION_NOTE
        try:
            answer = client.chat(system, template.replace("{code}", code))
        except RequestRejected as exc:
            print(f"[LLM] skipped {row['filename']}: {exc}")
            continue
        record = {
            "filename": row["filename"], "code_sha256": row["code_sha256"],
            "model": client.model, "prompt": strategy, "sanitization": level,
            "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "status": 200, "raw": answer["content"],
            "pred": parse_verdict(answer["content"]),
            "latency_s": answer["latency_s"], "finish_reason": answer["finish_reason"],
            "usage": answer["usage"], "truncated": len(row["code"]) > max_chars,
        }
        # Opened per record: nothing is created until a request succeeds, and an
        # interrupted run keeps everything received so far.
        with path.open("a", encoding="utf-8") as out:
            print(json.dumps(record), file=out)
        print(f"[LLM] {number}/{len(todo)} {row['filename']} -> {record['pred']}", flush=True)
        time.sleep(pause)
    return path


def join_predictions(df: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Rows of `df` that have a cached answer, with llm_pred and llm_latency_s added."""
    cache = read_cache(path)
    keys = list(zip(df["filename"], df["code_sha256"]))
    covered = df[[k in cache for k in keys]].copy()
    records = [cache[k] for k in keys if k in cache]
    covered["llm_pred"] = [r.get("pred") for r in records]
    covered["llm_latency_s"] = [r.get("latency_s", 0.0) for r in records]
    return covered.reset_index(drop=True)


def _score(sub: pd.DataFrame) -> dict:
    parsed = sub[sub["llm_pred"].notna()]
    if parsed.empty:
        return {"n_cached": int(len(sub)), "n_unparsed": int(len(sub))}
    y, pred = parsed["label"].to_numpy(), parsed["llm_pred"].astype(int).to_numpy()
    result = metrics(y, pred)
    result.update({
        "n_cached": int(len(sub)),
        "n_unparsed": int(len(sub) - len(parsed)),
        "mcc_95ci": mcc_ci(y, pred, parsed["group"]),
        "clean_recall_95ci": clopper_pearson(result["tn"], result["tn"] + result["fp"]),
        "mean_latency_s": round(float(sub["llm_latency_s"].mean()), 3),
    })
    return result


def _marker_split(sub: pd.DataFrame) -> Optional[dict]:
    """Trojan recall with and without a placeholder left by identifier scrubbing."""
    scrubbed = load_dataset("scrubbed").set_index(["filename", "code_sha256"])["code"]
    trojans = sub[(sub["label"] == 1) & sub["llm_pred"].notna()]
    if trojans.empty:
        return None
    marked = trojans.apply(
        lambda r: bool(PLACEHOLDER_RE.search(scrubbed[(r["filename"], r["code_sha256"])])),
        axis=1,
    )
    table = []
    for flag in (True, False):
        group = trojans[marked == flag]
        table.append([int((group["llm_pred"] == 1).sum()), int((group["llm_pred"] == 0).sum())])
    p = float(fisher_exact(table)[1]) if all(sum(row) for row in table) else None

    def entry(row):
        n = sum(row)
        return {"detected": row[0], "n": n, "recall": round(100 * row[0] / n, 2) if n else None}

    return {"with_marker": entry(table[0]), "without_marker": entry(table[1]),
            "fisher_exact_p": round(p, 4) if p is not None else None}


def evaluate(path: Path = config.DEFAULT_LLM_CACHE, level: str = "paper") -> dict:
    df = load_dataset(level)
    df["matched"] = matched_mask(df)
    covered = join_predictions(df, path)
    if covered.empty:
        raise LLMError(f"No cached responses in {path} match the current dataset")
    first = next(iter(read_cache(path).values()))
    return {
        "cache_file": Path(path).name,
        "model": first.get("model"),
        "prompt": first.get("prompt"),
        "dataset_designs": int(len(df)),
        "matched_designs": int(df["matched"].sum()),
        "all_cached": _score(covered),
        "matched": _score(covered[covered["matched"]].reset_index(drop=True)),
        "trojan_recall_by_marker": _marker_split(covered),
        "missed_trojans_by_family": {
            str(k): int(v) for k, v in
            covered[(covered["label"] == 1) & (covered["llm_pred"] == 0)]["group"]
            .value_counts().items()
        },
    }


def clean_core_check(path: Path = config.CLEAN_FP_CACHE) -> Optional[dict]:
    """False-positive rate on the cached sample of large, unmatched clean cores."""
    records = [r for r in read_cache(path).values() if r.get("pred") in (0, 1)]
    if not records:
        return None
    false_positives = sum(r["pred"] == 1 for r in records)
    return {"n": len(records), "false_positives": false_positives,
            "false_positive_rate": round(100 * false_positives / len(records), 2),
            "false_positive_rate_95ci": clopper_pearson(false_positives, len(records))}


def run(path: Path = config.DEFAULT_LLM_CACHE) -> dict:
    result = evaluate(path)
    result["clean_core_check"] = clean_core_check()
    save_json(result, config.RESULTS_DIR / "llm.json")
    return result
