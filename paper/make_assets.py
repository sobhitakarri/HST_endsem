"""Generates the paper's figures, tables and in-text numbers from results/.

Nothing quantitative is typed into main.tex by hand: re-running the experiments and
then this script updates the paper.

    python paper/make_assets.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

PAPER_DIR = Path(__file__).resolve().parent
ROOT = PAPER_DIR.parent
sys.path.insert(0, str(ROOT))

from htd import config  # noqa: E402
from htd.dataset import golden_pairs, load_dataset  # noqa: E402
from htd.llm import join_predictions, read_cache  # noqa: E402
from htd.report import CONTROL_LABELS  # noqa: E402
from htd.sanitizer import LEVELS, sanitize  # noqa: E402
from htd.stats import load_json  # noqa: E402

# Colour-vision-deficiency safe set; marker shape and line style repeat the identity
# so the figures also survive greyscale printing.
BLUE, ORANGE, AQUA, GREY, INK = "#257de0", "#f47230", "#00b894", "#9a9a9a", "#222222"
COLUMN, PAGE = 3.45, 7.1  # IEEE column and text widths in inches

SOURCE_NAMES = {
    "zenodo": ("Zenodo set~\\cite{dataset}", "RISC-V, miner, wallet"),
    "alexforencich": ("A. Forencich cores~\\cite{forencich}", "UART, I2C, AXI-Stream"),
    "secworks": ("Secworks cores~\\cite{secworks}", "AES, SHA, ChaCha, etc."),
    "local_golden": ("Local clean", "Small hand/AI-written"),
    "local_trojan": ("Local seed Trojans", "Hand-written"),
}
SHORT_MODELS = {
    "Ada Boost": "AdaBoost",
    "Linear Discriminant Analysis": "LDA",
    "Quadratic Discriminant Analysis": "QDA",
}

# Small illustrative snippet, run through the real sanitiser for the paper's listing.
SNIPPET = """// counter used by the payload
reg [31:0] trojan_counter;
wire trigger = (a == 32'hDEADBEEF);
assign y = trigger ? 8'h00 : d;
"""


def _style():
    plt.rcParams.update({
        "font.family": "serif", "font.serif": ["Times New Roman", "STIXGeneral"],
        "mathtext.fontset": "stix", "font.size": 7.5, "axes.labelsize": 7.5,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
        "axes.edgecolor": "#666666", "axes.linewidth": 0.6, "text.color": INK,
        "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
        "axes.spines.top": False, "axes.spines.right": False,
        "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    })


def _save(figure, out: Path, name: str):
    # A fixed metadata date keeps the PDFs identical between runs.
    figure.savefig(out / name, metadata={"CreationDate": None})
    plt.close(figure)


def fig_protocols(ml: pd.DataFrame, provenance: dict, out: Path):
    order = (ml[(ml.embedding == "bow") & (ml.protocol == "grouped")]
             .sort_values("accuracy")["model"].tolist())
    figure, axes = plt.subplots(1, 2, figsize=(PAGE, 2.15), sharey=True)
    y = np.arange(len(order))
    for axis, embedding, title in zip(axes, ("bow", "tfidf"), ("Bag of Words", "TF-IDF")):
        sub = ml[ml.embedding == embedding]
        strat = sub[sub.protocol == "stratified"].set_index("model").loc[order, "accuracy"]
        group = sub[sub.protocol == "grouped"].set_index("model").loc[order, "accuracy"]
        axis.hlines(y, group, strat, color="#cccccc", linewidth=1.6, zorder=1)
        axis.scatter(strat, y, s=20, marker="o", color=BLUE, zorder=3, label="Stratified CV")
        axis.scatter(group, y, s=20, marker="s", color=ORANGE, zorder=3,
                     label="Family-grouped CV")
        axis.axvline(provenance["accuracy"], color=INK, linestyle=(0, (4, 2)), linewidth=0.8,
                     label=f"Repository-only rule ({provenance['accuracy']:.1f}%)")
        axis.set_title(title, fontsize=8)
        axis.set_xlabel("Accuracy (%)")
        axis.set_xlim(55, 100)
        axis.grid(axis="x", color="#e6e6e6", linewidth=0.5)
        axis.set_axisbelow(True)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([SHORT_MODELS.get(m, m) for m in order])
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="lower center", ncol=3, frameon=False,
                  bbox_to_anchor=(0.55, -0.07))
    figure.tight_layout(w_pad=1.0)
    _save(figure, out, "protocols.pdf")


def fig_controls(audit: dict, out: Path):
    controls = audit["matched_controls"]["controls"]
    names = ["length_only", "comments", "paper", "scrubbed", "masked"]
    values = [controls[n]["mcc"] for n in names]
    low = [max(v - controls[n]["mcc_95ci"][0], 0) for n, v in zip(names, values)]
    high = [max(controls[n]["mcc_95ci"][1] - v, 0) for n, v in zip(names, values)]
    figure, axis = plt.subplots(figsize=(COLUMN, 1.6))
    y = np.arange(len(names))[::-1]
    colours = [GREY, BLUE, BLUE, BLUE, BLUE]
    bars = axis.barh(y, values, height=0.6, color=colours, xerr=[low, high],
                     error_kw={"elinewidth": 0.8, "capsize": 2.2, "ecolor": INK})
    bars[3].set_hatch("////")  # scrubbed: score inflated by its own placeholder
    bars[3].set_edgecolor("white")
    for position, name, value in zip(y, names, values):
        axis.text(controls[name]["mcc_95ci"][1] + 0.015, position, f"{value:.2f}",
                  va="center", fontsize=7)
    axis.set_yticks(y)
    axis.set_yticklabels([CONTROL_LABELS[n] for n in names])
    axis.axvline(0, color=INK, linewidth=0.7)
    axis.set_xlim(-0.05, 0.85)
    axis.set_xlabel("Matthews correlation coefficient (95% CI)")
    _save(figure, out, "controls.pdf")


def fig_cascade(cascade: dict, out: Path):
    rows = cascade["windows"]
    x = np.arange(len(rows))
    figure, axis = plt.subplots(figsize=(COLUMN, 1.5))
    series = (("trojan_recall", "Trojan recall", BLUE, "o", "-"),
              ("clean_recall", "Clean recall", ORANGE, "^", "--"),
              ("llm_calls_saved_pct", "LLM calls saved", AQUA, "s", "-."))
    for key, label, colour, marker, line in series:
        axis.plot(x, [r[key] for r in rows], color=colour, marker=marker, linestyle=line,
                  linewidth=1.4, markersize=4, label=label)
    axis.set_xticks(x)
    axis.set_xticklabels([r["window"].replace("Conservative", "Conserv.") for r in rows])
    axis.set_ylabel("Percent")
    axis.set_ylim(-4, 106)
    axis.grid(axis="y", color="#e6e6e6", linewidth=0.5)
    axis.set_axisbelow(True)
    axis.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False,
                columnspacing=0.9, handletextpad=0.4)
    _save(figure, out, "cascade.pdf")


def fig_localization(localization: dict, out: Path):
    figure, axes = plt.subplots(1, 2, figsize=(COLUMN, 1.6), sharey=True)
    series = (("model", "Model", BLUE, "o", "-"), ("length", "Longest lines", ORANGE, "^", "--"),
              ("random", "Random", GREY, "s", ":"))
    for axis, key, title in zip(axes, ("all", "subtle"), ("All paired", "Subtle")):
        data = localization[key]
        ks = [int(k) for k in data["top_k"]]
        for field, label, colour, marker, line in series:
            axis.plot(range(len(ks)), [data["top_k"][str(k)][field] for k in ks], color=colour,
                      marker=marker, linestyle=line, linewidth=1.3, markersize=3.8, label=label)
        axis.set_title(f"{title} ($n$={data['files']})", fontsize=7.5)
        axis.set_xticks(range(len(ks)))
        axis.set_xticklabels(ks)
        axis.set_xlabel("Top-$k$ lines")
        axis.set_ylim(0, 104)
        axis.grid(axis="y", color="#e6e6e6", linewidth=0.5)
        axis.set_axisbelow(True)
    axes[0].set_ylabel("Hit rate (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="lower center", ncol=3, frameon=False,
                  bbox_to_anchor=(0.55, 0.98))
    figure.tight_layout(w_pad=0.6)
    _save(figure, out, "localization.pdf")


def _table(path: Path, spec: str, header: list, rows: list):
    lines = [f"\\begin{{tabular}}{{{spec}}}", "\\toprule"]
    lines += header + ["\\midrule"]
    lines += [" & ".join(str(c) for c in row) + " \\\\" for row in rows]
    lines += ["\\bottomrule", "\\end{tabular}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _ci(pair, digits=2):
    # Math mode so negative bounds get a proper minus sign.
    return f"$[{pair[0]:.{digits}f},\\,{pair[1]:.{digits}f}]$"


def tables(audit, ml, cascade, df, out: Path):
    lengths = df.assign(n=df["code"].str.count("\n") + 1).groupby("source")["n"].median()
    by_source = audit["dataset"]["by_source"]
    rows = [(SOURCE_NAMES[s][0], SOURCE_NAMES[s][1], by_source[s]["clean"],
             by_source[s]["trojan"], f"{lengths[s]:.0f}")
            for s in SOURCE_NAMES if s in by_source]
    rows.append(("\\textbf{Total}", "", f"\\textbf{{{audit['dataset']['clean']}}}",
                 f"\\textbf{{{audit['dataset']['trojan']}}}", ""))
    _table(out / "tab_dataset.tex", "@{}llrrr@{}",
           ["Source & Content & Clean & Trojan & Lines$^{a}$ \\\\"], rows)

    indexed = ml.set_index(["embedding", "protocol", "model"])
    order = (ml[(ml.embedding == "bow") & (ml.protocol == "grouped")]
             .sort_values("accuracy", ascending=False)["model"])
    rows = []
    for model in order:
        row = [SHORT_MODELS["Ada Boost"] if model == "Ada Boost" else model]
        for embedding in ("bow", "tfidf"):
            s = indexed.loc[(embedding, "stratified", model)]
            g = indexed.loc[(embedding, "grouped", model)]
            row += [f"{s.accuracy:.1f}", f"{g.accuracy:.1f}", f"{g.trojan_recall:.1f}",
                    f"{g.clean_recall:.1f}", f"{g.mcc:.2f}"]
        rows.append(row)
    _table(out / "tab_classifiers.tex", "@{}l ccccc ccccc@{}", [
        " & \\multicolumn{5}{c}{Bag of Words} & \\multicolumn{5}{c}{TF-IDF} \\\\",
        "\\cmidrule(lr){2-6}\\cmidrule(l){7-11}",
        " & Strat. & \\multicolumn{4}{c}{Family-grouped} & Strat. & "
        "\\multicolumn{4}{c}{Family-grouped} \\\\",
        "\\cmidrule(lr){3-6}\\cmidrule(l){8-11}",
        "Classifier & Acc. & Acc. & TR & CR & MCC & Acc. & Acc. & TR & CR & MCC \\\\",
    ], rows)

    controls = audit["matched_controls"]["controls"]
    rows = [(CONTROL_LABELS[n].replace("+", "\\&"), f"{c['balanced_acc']:.1f}",
             f"{c['clean_recall']:.1f}", f"{c['trojan_recall']:.1f}",
             f"{c['mcc']:.2f} {_ci(c['mcc_95ci'])}") for n, c in controls.items()]
    _table(out / "tab_controls.tex", "@{}lrrrl@{}",
           ["Input to AdaBoost & BA & CR & TR & MCC [95\\% CI] \\\\"], rows)

    rows = [(w["window"], _window_rule(w), f"{w['clean_recall']:.1f}",
             f"{w['trojan_recall']:.1f}", f"{w['mcc']:.2f}", w["llm_calls"],
             f"{w['llm_calls_saved_pct']:.1f}") for w in cascade["windows"]]
    _table(out / "tab_cascade.tex", "@{}lcrrrrr@{}",
           ["Window & $[\\tau_l,\\tau_h)$ & CR & TR & MCC & Calls & Saved \\\\"], rows)


def _window_rule(window: dict) -> str:
    if window["window"] == "ML only":
        return "--"
    if window["window"] == "LLM only":
        return "all"
    return f"$[{window['low']:.1f},{window['high']:.1f})$"


def numbers(audit, ml, llm, cascade, localization, df, out: Path):
    """LaTeX macros for every number quoted in the running text."""
    values = {}

    def put(name, value, digits=None):
        values[name] = value if digits is None else f"{value:.{digits}f}"

    d = audit["dataset"]
    for macro, key in (("Designs", "designs"), ("Clean", "clean"), ("Trojan", "trojan"),
                       ("Families", "families"), ("MatchedFamilies", "matched_families"),
                       ("MatchedDesigns", "matched_designs")):
        put(macro, d[key])
    put("Pairs", len(golden_pairs(df)))
    put("RawFiles", sum(1 for _ in config.DATA_DIR.rglob("*.v")))
    lengths = df.assign(n=df["code"].str.count("\n") + 1).groupby("label")["n"].median()
    put("LinesClean", lengths[0], 0)
    put("LinesTrojan", lengths[1], 0)

    p = audit["provenance_baseline"]
    put("ProvAcc", p["accuracy"], 1)
    put("ProvMCC", p["mcc"], 2)
    put("ProvCR", p["clean_recall"], 1)
    full = audit["full_dataset_adaboost_grouped"]
    put("FullPaperMCC", full["paper"]["mcc"], 2)
    put("FullPaperAcc", full["paper"]["accuracy"], 1)
    put("FullMaskedMCC", full["masked"]["mcc"], 2)
    put("FullMaskedAcc", full["masked"]["accuracy"], 1)

    leak = audit["sibling_leakage"]
    put("LeakStrat", leak["stratified"]["accuracy"], 1)
    put("LeakGroup", leak["grouped"]["accuracy"], 1)
    put("LeakGap", leak["accuracy_gap"], 1)
    put("LeakStratMCC", leak["stratified"]["mcc"], 2)
    put("LeakGroupMCC", leak["grouped"]["mcc"], 2)

    for protocol, tag in (("stratified", "Strat"), ("grouped", "Group")):
        best = ml[ml.protocol == protocol].sort_values("accuracy", ascending=False).iloc[0]
        put(f"Best{tag}Acc", best.accuracy, 1)
        put(f"Best{tag}Model", best.model.replace("Ada Boost", "AdaBoost"))
        put(f"Best{tag}Embedding", {"bow": "Bag of Words", "tfidf": "TF-IDF"}[best.embedding])
    pivot = ml.pivot_table(index=["embedding", "model"], columns="protocol", values="accuracy")
    gaps = pivot["stratified"] - pivot["grouped"]
    put("MedianGap", float(gaps.median()), 1)
    put("PositiveGaps", int((gaps > 0).sum()))
    put("Configurations", int(len(gaps)))
    put("AboveProvStrat", int((pivot["stratified"] > p["accuracy"]).sum()))
    put("AboveProvGroup", int((pivot["grouped"] > p["accuracy"]).sum()))

    mc = audit["matched_controls"]
    put("MatchedClean", mc["clean"])
    put("MatchedTrojan", mc["trojan"])
    put("Seeds", mc["seeds"])
    put("MajorityAcc", mc["controls"]["always_trojan"]["accuracy"], 1)
    for level, tag in (("length_only", "Length"), ("comments", "Comments"), ("paper", "Paper"),
                       ("scrubbed", "Scrub"), ("masked", "Masked")):
        c = mc["controls"][level]
        put(f"M{tag}MCC", c["mcc"], 2)
        put(f"M{tag}CI", _ci(c["mcc_95ci"]))
        put(f"M{tag}CR", c["clean_recall"], 1)
        put(f"M{tag}Range", "$%.2f$ to $%.2f$" % tuple(c["mcc_seed_range"]))
    drop = mc["mcc_drop_paper_to_masked"]
    put("Drop", drop["estimate"], 2)
    put("DropCI", _ci(drop["ci95"]))

    markers = audit["residual_tokens"]["placeholder_markers_after_scrubbing"]
    put("MarkTrojan", markers["trojan_files_with_marker"])
    put("MarkClean", markers["clean_files_with_marker"])
    tokens = audit["residual_tokens"]["scrubbed"][:7]
    put("LeakTokens", ", ".join(
        "\\texttt{%s} (%d)" % (t["token"].replace("_", "\\_"), t["trojan_files"])
        for t in tokens))
    paper_tokens = {t["token"]: t["trojan_files"] for t in audit["residual_tokens"]["paper"]}
    put("PaperTrojanWord", paper_tokens.get("trojan", 0))

    m, a = llm["matched"], llm["all_cached"]
    put("LLMCovered", a["n_cached"])
    put("LLMMatched", m["n_cached"])
    put("LLMAcc", m["accuracy"], 1)
    put("LLMMCC", m["mcc"], 2)
    put("LLMCI", _ci(m["mcc_95ci"]))
    put("LLMCR", m["clean_recall"], 1)
    put("LLMCRCI", _ci(m["clean_recall_95ci"], 1))
    put("LLMTR", m["trojan_recall"], 1)
    put("LLMBA", m["balanced_acc"], 1)
    put("LLMTP", m["tp"])
    put("LLMFN", m["fn"])
    put("LLMFP", m["fp"])
    put("LLMTN", m["tn"])
    put("LLMUnparsed", m["n_unparsed"])
    put("LLMLatency", m["mean_latency_s"], 2)
    cache = read_cache(config.DEFAULT_LLM_CACHE).values()
    put("LLMTokens", f"{sum(r.get('usage', {}).get('total_tokens', 0) for r in cache):,}")
    sent = join_predictions(load_dataset("scrubbed"), config.DEFAULT_LLM_CACHE)
    put("LLMTruncated", int((sent["code"].str.len() > 20000).sum()))
    split = llm["trojan_recall_by_marker"]
    for key, tag in (("with_marker", "With"), ("without_marker", "Without")):
        put(f"Marker{tag}Recall", split[key]["recall"], 1)
        put(f"Marker{tag}N", split[key]["n"])
        put(f"Marker{tag}Hit", split[key]["detected"])
    put("MarkerP", split["fisher_exact_p"], 2)
    misses = list(llm["missed_trojans_by_family"].values())
    put("TopMissShare", sum(misses[:4]))
    check = llm["clean_core_check"]
    put("CoreN", check["n"])
    put("CoreFP", check["false_positives"])
    put("CoreUpper", check["false_positive_rate_95ci"][1], 1)

    windows = {w["window"]: w for w in cascade["windows"]}
    put("CascadeN", cascade["designs_evaluated"])
    for name, tag in (("ML only", "ML"), ("Balanced", "Bal"), ("Wide", "Wide")):
        put(f"C{tag}MCC", windows[name]["mcc"], 2)
        put(f"C{tag}CR", windows[name]["clean_recall"], 1)
        put(f"C{tag}Saved", windows[name]["llm_calls_saved_pct"], 1)
    put("McNemarBalLLM", cascade["mcnemar_balanced_vs_llm_only"]["p_value"], 2)
    put("McNemarBalML", cascade["mcnemar_balanced_vs_ml_only"]["p_value"], 2)

    for key, tag in (("all", "All"), ("subtle", "Subtle")):
        data = localization[key]
        put(f"Loc{tag}Files", data["files"])
        put(f"Loc{tag}Families", data["families"])
        for k, word in (("1", "One"), ("5", "Five")):
            entry = data["top_k"][k]
            put(f"Loc{tag}{word}Model", entry["model"], 1)
            put(f"Loc{tag}{word}Length", entry["length"], 1)
            put(f"Loc{tag}{word}Random", entry["random"], 1)
            put(f"Loc{tag}{word}VsRandom", _ci(entry["lift_over_random_ci95"], 1))
            put(f"Loc{tag}{word}VsLength", _ci(entry["lift_over_length_ci95"], 1))

    body = "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in values.items())
    (out / "numbers.tex").write_text(body, encoding="utf-8")


def listing(out: Path):
    parts = []
    for level in LEVELS[1:]:
        parts.append(f"// --- {level} ---")
        parts.append(sanitize(SNIPPET, level))
    (out / "listing.v").write_text("\n".join(parts) + "\n", encoding="utf-8")


def build(output_dir: Path = PAPER_DIR / "generated") -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results = config.RESULTS_DIR
    audit = load_json(results / "audit.json")
    llm = load_json(results / "llm.json")
    cascade = load_json(results / "cascade.json")
    localization = load_json(results / "localization.json")
    ml = pd.read_csv(results / "ml_tables.csv")
    df = load_dataset("paper")

    _style()
    fig_protocols(ml, audit["provenance_baseline"], output_dir)
    fig_controls(audit, output_dir)
    fig_cascade(cascade, output_dir)
    fig_localization(localization, output_dir)
    tables(audit, ml, cascade, df, output_dir)
    numbers(audit, ml, llm, cascade, localization, df, output_dir)
    listing(output_dir)
    return output_dir


if __name__ == "__main__":
    print(f"Wrote paper assets to {build()}")
