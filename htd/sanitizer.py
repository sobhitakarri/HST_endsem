"""Verilog preprocessing at four increasingly strict levels.

comments  comments removed, whitespace normalised.
paper     + stand-alone giveaway words replaced (paper Section IV-A).
scrubbed  + any identifier *containing* a giveaway word renamed, and
          "DEADBEEF" constants neutralised.
masked    + every identifier renamed ID_<n> and every number replaced by NUM,
          so no naming or constant artefacts remain.

The `paper` level misses compound names such as `trojan_counter` because `_`
is a word character. `scrubbed` fixes that but leaves visible placeholders
(`sig_<n>`, `aux_sig`, `0000A5A5`), so only `masked` is free of naming hints.
"""

import re
from typing import List, Tuple

LEVELS = ("comments", "paper", "scrubbed", "masked")

# A string literal (kept), a line comment or a block comment (removed). Matching all
# three in one pass stops `//` inside a string or `/*` inside a line comment from
# deleting real code.
_COMMENT_RE = re.compile(r'("(?:\\.|[^"\\\n])*")|//[^\n]*|/\*[\s\S]*?\*/')

_GIVEAWAY_WORD_RE = re.compile(
    r"\b(?:trojan|tj|tj_trig|trigger|payload|malicious|backdoor|attack)\b", re.IGNORECASE
)
_GIVEAWAY_IDENT_RE = re.compile(
    r"\b\w*(?:trojan|stealth|backdoor|maintenance|trigger|payload|malicious|attack|deadbeef)\w*\b",
    re.IGNORECASE,
)
_DEADBEEF_RE = re.compile(r"\b(\d+'[hH])[0-9a-fA-F_]*deadbeef[0-9a-fA-F_]*\b", re.IGNORECASE)

# What the "scrubbed" level writes in place of a giveaway; finding one reveals that
# something was removed.
PLACEHOLDER_RE = re.compile(r"\b(?:sig_\d+|aux_sig)\b|'[hH]0000A5A5\b")

VERILOG_KEYWORDS = frozenset(
    """always and assign automatic begin buf case casex casez cell config deassign default
    defparam design disable edge else end endcase endconfig endfunction endgenerate
    endmodule endprimitive endspecify endtable endtask event for force forever fork
    function generate genvar if ifnone incdir include initial inout input instance
    integer join large liblist library localparam macromodule medium module nand negedge
    nmos nor not or output parameter pmos posedge primitive pull0 pull1 pulldown pullup
    real realtime reg release repeat rtran scalared signed small specify specparam
    strong0 strong1 supply0 supply1 table task time tran tri tri0 tri1 triand trior
    trireg unsigned use vectored wait wand weak0 weak1 while wire wor xnor xor logic
    always_ff always_comb always_latch timescale define ifdef ifndef endif""".split()
)

# Based literal, plain number (with optional time unit), or identifier.
_MASK_TOKEN_RE = re.compile(
    r"(?P<num>(?:\b\d[\d_]*)?'[sS]?[bodhBODH][0-9a-fA-F_xXzZ?]+|\b\d[\d_]*(?:\.\d+)?[munpf]?s?\b)"
    r"|(?P<word>\$?\b[A-Za-z_][\w$]*)"
)


def _comment_replacement(match: re.Match) -> str:
    if match.group(1):
        return match.group(1)  # string literal: keep
    newlines = "\n" * match.group(0).count("\n")
    if newlines:
        return newlines
    # `wire/*c*/x` must not become `wirex`: a comment separates tokens.
    before = match.string[match.start() - 1:match.start()]
    after = match.string[match.end():match.end() + 1]
    return " " if before.strip() and after.strip() else ""


def strip_comments(code: str) -> str:
    """Removes comments but keeps every newline, so line numbers are preserved."""
    return _COMMENT_RE.sub(_comment_replacement, code)


def _rename_giveaways(code: str) -> str:
    code = _DEADBEEF_RE.sub(r"\g<1>0000A5A5", code)
    names: dict = {}
    return _GIVEAWAY_IDENT_RE.sub(
        lambda m: names.setdefault(m.group(0), f"sig_{len(names) + 1}"), code
    )


def _mask(code: str) -> str:
    names: dict = {}

    def replace(match: re.Match) -> str:
        if match.group("num") is not None:
            return "NUM"
        word = match.group("word")
        if word in VERILOG_KEYWORDS or word.startswith("$"):
            return word
        return names.setdefault(word, f"ID_{len(names)}")

    return _MASK_TOKEN_RE.sub(replace, code)


def sanitize_lines(code: str, level: str = "paper") -> List[Tuple[int, str]]:
    """Returns (original 1-based line number, sanitised text) for each non-blank line."""
    if level not in LEVELS:
        raise ValueError(f"Unknown sanitisation level {level!r}; choose from {LEVELS}")
    code = strip_comments(code)
    if level != "comments":
        code = _GIVEAWAY_WORD_RE.sub("aux_sig", code)
    if level in ("scrubbed", "masked"):
        code = _rename_giveaways(code)
    if level == "masked":
        code = _mask(code)
    # None of the substitutions above adds or removes newlines.
    return [(n, line.strip()) for n, line in enumerate(code.split("\n"), 1) if line.strip()]


def sanitize(code: str, level: str = "paper") -> str:
    return "\n".join(text for _, text in sanitize_lines(code, level))
