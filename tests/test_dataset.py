import pytest

from htd.dataset import family_of, golden_pairs, load_dataset, matched_mask


def test_shape_and_labels(dataset):
    # The committed data gives 396 designs, 269 of them trojans; `generate` adds more.
    assert len(dataset) >= 396
    assert dataset["label"].sum() >= 269
    assert set(dataset["label"]) == {0, 1}
    assert not dataset["code"].duplicated().any()


def test_same_rows_at_every_level(dataset):
    masked = load_dataset("masked")
    assert list(masked["path"]) == list(dataset["path"])
    assert list(masked["code_sha256"]) == list(dataset["code_sha256"])


@pytest.mark.parametrize("stem,family", [
    ("uart_rx_T7", "uart_rx"),
    ("riscv_alu_infected", "riscv_alu"),
    ("aes_sbox_trojan", "aes_sbox"),
    ("register_file_leak", "register_file_32x32"),
    ("iscas_c17", "iscas_c17"),
])
def test_family_names(stem, family):
    assert family_of(stem) == family


def test_trojans_pair_with_golden_from_same_origin(dataset):
    pairs = golden_pairs(dataset)
    assert pairs
    for trojan, golden in pairs.items():
        t, g = dataset.loc[trojan], dataset.loc[golden]
        assert (t["label"], g["label"]) == (1, 0)
        assert t["group"] == g["group"]
        assert (t["origin"] == "zenodo") == (g["origin"] == "zenodo")


def test_matched_families_have_both_classes(dataset):
    matched = dataset[matched_mask(dataset)]
    assert (matched.groupby("group")["label"].nunique() == 2).all()


def test_conflicting_labels_raise(tmp_path):
    code = "module m; endmodule\n"
    for folder, name in (("golden", "m.v"), ("trojans", "m_T0.v")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text("// differs only in comments\n" + code)
    with pytest.raises(ValueError, match="conflicting labels"):
        load_dataset("paper", tmp_path)
