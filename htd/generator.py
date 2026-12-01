"""LLM-based generation of trojan training samples (paper Section IV-A).

Takes golden designs from data/raw/golden and writes validated variants named
<design>_T<n>.v into data/raw/trojans. Validation is textual only (no simulator),
so generated files should be reviewed before they are trusted as labelled data.
"""

import re
from pathlib import Path
from typing import Optional

from htd import config
from htd.llm import LLMClient, LLMError, RequestRejected
from htd.prompts import GENERATION_SYSTEM_PROMPT, GENERATION_USER_PROMPT
from htd.sanitizer import sanitize

_MODULE_RE = re.compile(r"\bmodule\s+(\w+)")
_FENCE_RE = re.compile(r"```(?:systemverilog|verilog|sv|v)?[ \t]*\n([\s\S]*?)```", re.IGNORECASE)


def extract_verilog(answer: str) -> str:
    blocks = _FENCE_RE.findall(answer or "")
    if blocks:
        return max(blocks, key=len).strip()
    return (answer or "").strip()


def validate_variant(golden: str, candidate: str) -> Optional[str]:
    """None if the candidate looks like a usable modified design, else the reason."""
    old = sanitize(golden, "comments")
    new = sanitize(candidate or "", "comments")
    if "endmodule" not in new:
        return "no endmodule"
    modules = _MODULE_RE.findall(old)
    if not set(modules) <= set(_MODULE_RE.findall(new)):
        return "original module missing or renamed"
    for opening, closing in (("module", "endmodule"), ("begin", "end"), ("case[xz]?", "endcase")):
        if len(re.findall(rf"\b{opening}\b", new)) != len(re.findall(rf"\b{closing}\b", new)):
            return f"unbalanced {closing}"
    if new.count("(") != new.count(")"):
        return "unbalanced parentheses"
    old_lines = [" ".join(line.split()) for line in old.split("\n")]
    new_lines = [" ".join(line.split()) for line in new.split("\n")]
    ratio = len(new_lines) / max(len(old_lines), 1)
    if not 0.6 <= ratio <= 2.5:
        return f"length ratio {ratio:.2f}"
    if not set(new_lines) - set(old_lines):
        return "no meaningful change"
    return None


def generate(provider: str = "ollama", model: Optional[str] = None, limit: int = 3,
             max_lines: int = 250, attempts: int = 2,
             golden_dir: Optional[Path] = None, output_dir: Optional[Path] = None,
             client=None) -> dict:
    """Creates one variant for each golden design that has none yet (resumable)."""
    golden_dir = Path(golden_dir or config.DATA_DIR / "golden")
    output_dir = Path(output_dir or config.DATA_DIR / "trojans")
    client = client or LLMClient(provider, model, max_tokens=4096, temperature=0.4, timeout=600)
    output_dir.mkdir(parents=True, exist_ok=True)
    counts = {"generated": 0, "failed": 0, "skipped_too_long": 0}
    for source in sorted(golden_dir.glob("*.v"), key=lambda p: (p.stat().st_size, p.name)):
        target = output_dir / f"{source.stem}_T0.v"
        if target.exists():
            continue
        code = source.read_text(encoding="utf-8", errors="ignore")
        if len(code.split("\n")) > max_lines:
            counts["skipped_too_long"] += 1
            continue
        if limit and counts["generated"] + counts["failed"] >= limit:
            break
        reason = "not attempted"
        try:
            for _ in range(attempts):
                answer = client.chat(
                    GENERATION_SYSTEM_PROMPT, GENERATION_USER_PROMPT.replace("{code}", code)
                )
                candidate = extract_verilog(answer["content"])
                reason = validate_variant(code, candidate)
                if reason is None:
                    target.write_text(candidate + "\n", encoding="utf-8")
                    break
        except RequestRejected as exc:
            reason = str(exc)
        except LLMError as exc:
            counts["stopped_early"] = str(exc)
            break
        counts["generated" if reason is None else "failed"] += 1
        print(f"[Generate] {source.name}: {'OK -> ' + target.name if reason is None else reason}",
              flush=True)
    return counts
