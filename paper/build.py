"""Builds paper/HST_Trojan_Detection_IEEE.pdf from results/ and main.tex.

    python paper/build.py        (or: python main.py paper)

Needs a LaTeX installation with pdflatex and bibtex (MiKTeX or TeX Live).
IEEEtran.cls, IEEEtran.bst and cite.sty are bundled in this folder.
"""

import os
import re
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

PAPER_DIR = Path(__file__).resolve().parent
OUTPUT = PAPER_DIR / "HST_Trojan_Detection_IEEE.pdf"


def _environment() -> dict:
    env = dict(os.environ)
    # MiKTeX aborts if PATH lists a file where a folder is expected.
    env["PATH"] = os.pathsep.join(
        entry for entry in env.get("PATH", "").split(os.pathsep) if not Path(entry).is_file()
    )
    # A fixed timestamp keeps the PDF identical when its content is unchanged.
    env.setdefault("SOURCE_DATE_EPOCH", "1764547200")
    return env


def _run(command: list, env: dict, log: Path):
    done = subprocess.run(command, cwd=PAPER_DIR, env=env, capture_output=True)
    if done.returncode != 0:
        tail = log.read_text(errors="ignore")[-3000:] if log.exists() else done.stdout.decode(
            errors="ignore")[-3000:]
        raise RuntimeError(f"{command[0]} failed:\n{tail}")


def build() -> Path:
    runpy.run_path(str(PAPER_DIR / "make_assets.py"))["build"]()
    env = _environment()
    for tool in ("pdflatex", "bibtex"):
        if not shutil.which(tool, path=env["PATH"]):
            raise RuntimeError(f"{tool} not found; install MiKTeX or TeX Live")
    with tempfile.TemporaryDirectory(dir=PAPER_DIR, prefix="_build_") as tmp:
        name = Path(tmp).name
        latex = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                 f"-output-directory={name}", "main.tex"]
        log = Path(tmp) / "main.log"
        _run(latex, env, log)
        _run(["bibtex", f"{name}/main"], env, Path(tmp) / "main.blg")
        _run(latex, env, log)
        _run(latex, env, log)
        text = log.read_text(errors="ignore")
        # LaTeX wraps long log lines, so join them before searching.
        pages = re.search(r"Output written on .*?\((\d+) pages?", text.replace("\n", ""))
        if pages:
            print(f"[LaTeX] {pages.group(1)} pages")
        warnings = [line for line in text.splitlines()
                    if "undefined" in line.lower() or line.startswith("Overfull")]
        for line in warnings:
            print(f"[LaTeX] {line}")
        shutil.copyfile(Path(tmp) / "main.pdf", OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(f"Saved {build()}")
