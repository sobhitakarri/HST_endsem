import re

import pytest

from htd.sanitizer import PLACEHOLDER_RE, sanitize, sanitize_lines, strip_comments

CODE = """// Trojan header
module m(input clk, output reg [7:0] q);
  /* multi
     line */
  reg trojan_counter;
  wire trigger;
  always @(posedge clk) q <= (q == 32'hDEADBEEF) ? 8'hFF : q + 1;
endmodule
"""


def test_comments_removed_and_line_numbers_kept():
    assert strip_comments(CODE).count("\n") == CODE.count("\n")
    lines = sanitize_lines(CODE, "comments")
    assert lines[0] == (2, "module m(input clk, output reg [7:0] q);")
    assert lines[1][0] == 5
    assert "Trojan header" not in sanitize(CODE, "comments")


def test_comment_markers_inside_strings_are_kept():
    code = 'initial $display("http://x /* y */"); wire a;'
    assert sanitize(code, "comments") == code


def test_block_opener_inside_line_comment_does_not_eat_code():
    code = "// see /* here\nwire keep;\n/* real */\nwire also;"
    assert sanitize(code, "comments") == "wire keep;\nwire also;"


def test_inline_block_comment_still_separates_tokens():
    assert sanitize("wire/* c */x;", "comments") == "wire x;"


def test_paper_level_replaces_only_standalone_words():
    out = sanitize(CODE, "paper")
    assert not re.search(r"\btrigger\b", out)
    assert "trojan_counter" in out


def test_scrubbed_level_removes_compound_names_and_constant():
    out = sanitize(CODE, "scrubbed").lower()
    assert "trojan" not in out
    assert "deadbeef" not in out


def test_placeholders_are_detectable():
    assert PLACEHOLDER_RE.search(sanitize("wire trojan_x;", "scrubbed"))
    assert PLACEHOLDER_RE.search(sanitize("assign y = 32'hDEADBEEF;", "scrubbed"))
    assert not PLACEHOLDER_RE.search(sanitize("wire plain;", "scrubbed"))


def test_masked_level_hides_names_and_numbers():
    out = sanitize(CODE, "masked")
    assert "module ID_0(input ID_1, output reg [NUM:NUM] ID_2);" in out
    assert "NUM" in out
    assert not re.search(r"trojan|clk|dead|\d'h", out, re.IGNORECASE)


def test_masking_is_consistent_for_renamed_designs():
    a = "module a(input x, output y); assign y = x & 1'b1; endmodule"
    b = "module zz(input in_sig, output out_sig); assign out_sig = in_sig & 1'b0; endmodule"
    assert sanitize(a, "masked") == sanitize(b, "masked")


def test_unknown_level_rejected():
    with pytest.raises(ValueError):
        sanitize(CODE, "strict")
