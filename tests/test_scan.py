"""End to end: train a detector, then scan a file with it."""

from htd import config, predict
from main import main

DESIGN = """// a comment line

module blinker(input clk, output reg led);
  /* another
     comment */
  reg [31:0] count;
  always @(posedge clk) begin
    count <= count + 1;
    if (count == 32'hCAFEBABE) led <= ~led;
  end
endmodule
"""


def test_train_and_scan(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path / "models")
    design = tmp_path / "blinker.v"
    design.write_text(DESIGN)

    result = predict.scan_paths([design])
    item = result["files"][0]
    assert 0.0 <= item["trojan_probability"] <= 1.0
    assert item["suspicious_lines"]
    assert not item["in_training_data"]
    known = predict.scan_paths([config.DATA_DIR / "golden" / "riscv_alu.v"])["files"][0]
    assert known["in_training_data"]
    source = DESIGN.split("\n")
    for line in item["suspicious_lines"]:
        # Reported line numbers refer to the original file.
        assert source[line["line"] - 1].strip() == line["text"]

    assert main(["scan", str(design)]) == 0
    assert "trojan probability" in capsys.readouterr().out


def test_scan_missing_path_reports_error(capsys):
    assert main(["scan", "does_not_exist.v"]) == 1
    assert "No such file" in capsys.readouterr().err
