"""The paper must quote only numbers that its asset script produces."""

import re
import runpy

from htd import config

PAPER = config.ROOT / "paper"


def test_assets_build_and_define_every_macro_used(tmp_path):
    runpy.run_path(str(PAPER / "make_assets.py"))["build"](tmp_path)
    defined = set(re.findall(r"\\newcommand\{\\(\w+)\}",
                             (tmp_path / "numbers.tex").read_text(encoding="utf-8")))
    source = (PAPER / "main.tex").read_text(encoding="utf-8")
    # Result macros are CamelCase; LaTeX's own commands are lower-case or listed here.
    latex = {"IEEEauthorblockN", "IEEEauthorblockA", "IEEEkeywords", "LaTeX"}
    used = set(re.findall(r"\\([A-Z][A-Za-z]+)", source)) - latex
    assert used - defined == set()

    for name in re.findall(r"\\(?:input|includegraphics)(?:\[[^\]]*\])?\{([^}]+)\}", source):
        assert (tmp_path / name.replace("generated/", "")).exists(), name


def test_every_citation_has_a_bibliography_entry():
    source = (PAPER / "main.tex").read_text(encoding="utf-8")
    source += (PAPER / "make_assets.py").read_text(encoding="utf-8").replace("\\\\", "\\")
    cited = {key.strip() for group in re.findall(r"\\cite\{([^}]+)\}", source)
             for key in group.split(",")}
    entries = set(re.findall(r"@\w+\{([^,]+),", (PAPER / "refs.bib").read_text(encoding="utf-8")))
    assert cited - entries == set()
