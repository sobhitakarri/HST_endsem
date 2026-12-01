"""Builds figures and results/REPORT.md from the saved result files."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from htd import config  # noqa: E402
from htd.stats import load_json  # noqa: E402

NAVY, TEAL, RED, GREY = "#12244A", "#008C8C", "#C0392B", "#8A8F98"
CONTROL_LABELS = {
    "always_trojan": "Always say trojan",
    "length_only": "Code length only",
    "comments": "Comments removed",
    "paper": "Paper filter",
    "scrubbed": "Names scrubbed",
    "masked": "Names + numbers masked",
}
# Accuracy / recall / F1 reported by Hayashi & Ruggiero (their 3,808-sample set).
PAPER_REPORTED = [
    ("NLP embeddings + ML", 97.26, 94.60, 97.18),
    ("LLM, simple prompt", 71.11, 88.13, 75.31),
    ("LLM, TrustHub prompt", 84.30, 87.66, 84.81),
    ("LLM, checklist prompt", 70.14, 99.58, 76.93),
    ("LLM, role prompt", 80.67, 98.84, 83.64),
]


def markdown_table(headers, rows) -> str:
    def cell(value):
        return "-" if value is None else str(value)

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _save(figure, name: str) -> None:
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(config.FIGURES_DIR / name, dpi=200)
    plt.close(figure)


def plot_accuracy_recall(tables: pd.DataFrame) -> None:
    figure, axis = plt.subplots(figsize=(7.5, 5))
    for protocol, color, label in (("stratified", NAVY, "Stratified CV (paper protocol)"),
                                   ("grouped", RED, "Family-grouped CV")):
        sub = tables[tables["protocol"] == protocol]
        axis.scatter(sub["accuracy"], sub["trojan_recall"], c=color, s=40, alpha=0.75, label=label)
    axis.set_xlabel("Accuracy (%)")
    axis.set_ylabel("Trojan recall (%)")
    axis.set_title("NLP + ML: each point is one classifier / embedding")
    axis.grid(alpha=0.25)
    axis.legend(loc="lower right")
    _save(figure, "accuracy_vs_recall.png")


def plot_controls(audit: dict) -> None:
    controls = audit["matched_controls"]["controls"]
    names = [n for n in CONTROL_LABELS if n in controls]
    values = [controls[n]["mcc"] for n in names]
    errors = [[max(v - controls[n]["mcc_95ci"][0], 0) for n, v in zip(names, values)],
              [max(controls[n]["mcc_95ci"][1] - v, 0) for n, v in zip(names, values)]]
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.bar([CONTROL_LABELS[n] for n in names], values,
             color=[GREY, GREY, NAVY, NAVY, TEAL, TEAL], yerr=errors, capsize=4)
    axis.axhline(0, color="black", linewidth=0.8)
    axis.set_ylabel("MCC (95% family bootstrap)")
    axis.set_title(f"AdaBoost on matched families (n={audit['matched_controls']['n']})")
    plt.setp(axis.get_xticklabels(), rotation=18, ha="right")
    _save(figure, "matched_controls.png")


def plot_cascade(cascade: dict) -> None:
    rows = cascade["windows"]
    names = [r["window"] for r in rows]
    figure, axis = plt.subplots(figsize=(8, 4.5))
    for key, label, color, marker in (("trojan_recall", "Trojan recall", NAVY, "o"),
                                      ("clean_recall", "Clean recall", RED, "^"),
                                      ("llm_calls_saved_pct", "LLM calls saved", TEAL, "s")):
        axis.plot(names, [r[key] for r in rows], marker=marker, color=color, label=label)
    axis.set_ylabel("Percent")
    axis.set_ylim(-5, 105)
    axis.set_title(f"Cascade trade-off (n={cascade['designs_evaluated']})")
    axis.grid(alpha=0.25)
    axis.legend(loc="lower left")
    _save(figure, "cascade.png")


def _dataset_section(audit):
    d = audit["dataset"]
    rows = [(s, v["clean"], v["trojan"]) for s, v in d["by_source"].items()]
    return "\n".join([
        "## Dataset", "",
        f"{d['designs']} unique designs ({d['clean']} clean, {d['trojan']} trojan) in "
        f"{d['families']} design families. {d['matched_families']} families "
        f"({d['matched_designs']} designs) contain both clean and trojan versions.", "",
        markdown_table(["Source", "Clean", "Trojan"], rows),
    ])


def _ml_section(tables):
    out = ["## Approach 1: NLP + classical ML", "",
           f"{int(tables['n_splits'].iloc[0])}-fold cross-validation, "
           f"`{tables['sanitization'].iloc[0]}` sanitisation, oversampling inside training folds. "
           "Metrics are computed on pooled out-of-fold predictions."]
    for embedding, title in (("bow", "Bag of Words (paper Table 2)"),
                             ("tfidf", "TF-IDF (paper Table 3)")):
        sub = tables[tables["embedding"] == embedding]
        strat = sub[sub["protocol"] == "stratified"]
        grouped = sub[sub["protocol"] == "grouped"].set_index("model")
        rows = [
            (r.model, f"{r.accuracy:.2f}", f"{r.trojan_recall:.2f}", f"{r.f1:.2f}",
             f"{grouped.loc[r.model, 'accuracy']:.2f}",
             f"{grouped.loc[r.model, 'trojan_recall']:.2f}",
             f"{grouped.loc[r.model, 'clean_recall']:.2f}",
             f"{grouped.loc[r.model, 'mcc']:.3f}")
            for r in strat.itertuples()
        ]
        out += ["", f"### {title}", "", markdown_table(
            ["Model", "Strat. acc", "Strat. recall", "Strat. F1", "Grouped acc",
             "Grouped recall", "Grouped clean recall", "Grouped MCC"], rows)]
    return "\n".join(out)


def _audit_section(audit):
    p = audit["provenance_baseline"]
    full = audit["full_dataset_adaboost_grouped"]
    leak = audit["sibling_leakage"]
    mc = audit["matched_controls"]
    rows = [
        (CONTROL_LABELS[n], c["accuracy"], c["balanced_acc"], c["clean_recall"],
         c["trojan_recall"], c["mcc"], f"{c['mcc_seed_range'][0]} to {c['mcc_seed_range'][1]}",
         f"{c['mcc_95ci'][0]} to {c['mcc_95ci'][1]}")
        for n, c in mc["controls"].items()
    ]
    drop = mc["mcc_drop_paper_to_masked"]
    markers = audit["residual_tokens"]["placeholder_markers_after_scrubbing"]
    tokens = ", ".join(f"`{t['token']}` ({t['trojan_files']})"
                       for t in audit["residual_tokens"]["scrubbed"][:10])
    controls = mc["controls"]
    scrub_note = []
    if controls["scrubbed"]["mcc"] > controls["paper"]["mcc"]:
        scrub_note = [
            "", f"Scrubbing names raises MCC from {controls['paper']['mcc']} to "
            f"{controls['scrubbed']['mcc']}. Removing a clue should not help, so the renaming "
            "placeholder is most likely acting as a new clue (see below). The masked row is "
            "the estimate free of naming hints."]
    return "\n".join([
        "## Confound audit", "",
        "### Source repository alone",
        markdown_table(
            ["Predictor (all designs, grouped CV)", "Accuracy", "Clean recall", "Trojan recall", "MCC"],
            [("Source-majority rule (never reads code)", p["accuracy"], p["clean_recall"],
              p["trojan_recall"], p["mcc"])]
            + [(f"AdaBoost, {CONTROL_LABELS[k].lower()}", v["accuracy"], v["clean_recall"],
                v["trojan_recall"], v["mcc"]) for k, v in full.items()]),
        "",
        "Most clean files and almost all trojans come from different repositories, so a "
        "full-dataset score can reflect source style as much as trojan logic.", "",
        "### Sibling leakage (AdaBoost, mean of 3 seeds)",
        markdown_table(["Protocol", "Accuracy", "MCC"], [
            ("Stratified 5-fold", leak["stratified"]["accuracy"], leak["stratified"]["mcc"]),
            ("Family-grouped 5-fold", leak["grouped"]["accuracy"], leak["grouped"]["mcc"]),
        ]), "",
        f"Letting variants of one design cross folds adds {leak['accuracy_gap']} accuracy points.",
        "",
        f"### Matched families only ({mc['n']} designs, {mc['clean']} clean, "
        f"{mc['trojan']} trojan, {mc['families']} families)",
        f"AdaBoost, family-grouped 5-fold; each figure is the mean of {mc['seeds']} fold "
        "assignments.", "",
        markdown_table(["Input", "Accuracy", "Balanced acc", "Clean recall", "Trojan recall",
                        "MCC", "MCC range over seeds", "MCC 95% CI"], rows), "",
        f"MCC drop from the paper filter to full masking: {drop['estimate']} "
        f"(95% CI {drop['ci95'][0]} to {drop['ci95'][1]}).",
        *scrub_note, "",
        "![Matched-family controls](figures/matched_controls.png)", "",
        "### What still leaks after scrubbing",
        f"A renamed placeholder is present in {markers['trojan_files_with_marker']}/"
        f"{markers['trojan_files']} trojan files and {markers['clean_files_with_marker']}/"
        f"{markers['clean_files']} clean files. Constants and name fragments found only in trojan files "
        f"(file count): {tokens}.",
    ])


def _localization_section(loc):
    out = ["## Line localisation", "",
           "Random Forest token importances, trained with the target family held out. "
           "Hit rate = share of files with a changed line among the top k."]
    for key, title in (("all", "All paired trojans"),
                       ("subtle", "Subtle trojans (at most 30% of lines changed)")):
        data = loc[key]
        rows = [
            (k, e["model"], e["length"], e["random"],
             f"{e['lift_over_random_ci95'][0]} to {e['lift_over_random_ci95'][1]}",
             f"{e['lift_over_length_ci95'][0]} to {e['lift_over_length_ci95'][1]}")
            for k, e in data["top_k"].items()
        ]
        out += ["", f"### {title}: {data['files']} files, {data['families']} families", "",
                markdown_table(["k", "Model", "Longest lines", "Random",
                                "Lift vs random (95% CI)", "Lift vs longest (95% CI)"], rows)]
    return "\n".join(out)


def _llm_section(llm):
    rows = []
    for key, label in (("matched", "Matched families"), ("all_cached", "All cached designs")):
        s = llm[key]
        rows.append((label, s["n_cached"], s["n_unparsed"], s["accuracy"], s["clean_recall"],
                     s["trojan_recall"], s["precision"], s["mcc"],
                     f"{s['mcc_95ci'][0]} to {s['mcc_95ci'][1]}"))
    out = ["## Approach 2: LLM detection", "",
           f"Model `{llm['model']}`, prompt `{llm['prompt']}`, replayed from "
           f"`data/llm_cache/{llm['cache_file']}`. Cached answers cover "
           f"{llm['all_cached']['n_cached']} of {llm['dataset_designs']} designs. The model saw "
           "identifier-scrubbed code, which still contains the hints listed in the audit.", "",
           markdown_table(["Scope", "Files", "Unparsed", "Accuracy", "Clean recall",
                           "Trojan recall", "Precision", "MCC", "MCC 95% CI"], rows)]
    split = llm.get("trojan_recall_by_marker")
    if split:
        w, wo = split["with_marker"], split["without_marker"]
        out += ["", f"Trojan recall with a placeholder in the text: {w['recall']}% "
                    f"({w['detected']}/{w['n']}); without: {wo['recall']}% "
                    f"({wo['detected']}/{wo['n']}); Fisher p = {split['fisher_exact_p']}."]
    check = llm.get("clean_core_check")
    if check:
        low, high = check["false_positive_rate_95ci"]
        out += ["", f"Separate check on {check['n']} large clean cores (input capped at 12,000 "
                    f"characters): {check['false_positives']} false positives "
                    f"(95% CI {low}% to {high}%)."]
    return "\n".join(out)


def _cascade_section(cascade):
    rows = [
        (r["window"], r["accuracy"], r["balanced_acc"], r["clean_recall"], r["trojan_recall"],
         r["mcc"], r["llm_calls"], r["llm_calls_saved_pct"], r["seconds"])
        for r in cascade["windows"]
    ]
    base = cascade["always_trojan"]
    test = cascade["mcnemar_balanced_vs_llm_only"]
    return "\n".join([
        "## Cascade (ML screen, then LLM)", "",
        f"{cascade['designs_evaluated']} matched designs with real cached LLM answers. "
        f"{cascade['note']}", "",
        markdown_table(["Window", "Accuracy", "Balanced acc", "Clean recall", "Trojan recall",
                        "MCC", "LLM calls", "Calls saved %", "Seconds"], rows), "",
        f"Reference: always answering \"trojan\" gives {base['accuracy']}% accuracy and "
        f"MCC {base['mcc']}. McNemar, Balanced vs LLM only: p = {test['p_value']}.", "",
        "![Cascade trade-off](figures/cascade.png)",
    ])


def build() -> str:
    """Assembles the report from whichever result files exist."""
    results = config.RESULTS_DIR
    sections = [
        "# Hardware Trojan detection: results",
        "Generated by `python main.py report`. All numbers come from the files in `results/`.",
    ]

    def available(name):
        return (results / name).exists()

    audit = load_json(results / "audit.json") if available("audit.json") else None
    tables = pd.read_csv(results / "ml_tables.csv") if available("ml_tables.csv") else None
    if audit:
        sections.append(_dataset_section(audit))
    if tables is not None:
        plot_accuracy_recall(tables)
        sections.append(_ml_section(tables)
                        + "\n\n![Accuracy vs recall](figures/accuracy_vs_recall.png)")
    if audit:
        plot_controls(audit)
        sections.append(_audit_section(audit))
    if available("localization.json"):
        sections.append(_localization_section(load_json(results / "localization.json")))
    if available("llm.json"):
        sections.append(_llm_section(load_json(results / "llm.json")))
    if available("cascade.json"):
        cascade = load_json(results / "cascade.json")
        plot_cascade(cascade)
        sections.append(_cascade_section(cascade))
    sections.append("\n".join([
        "## Paper's reported numbers, for reference", "",
        "From Hayashi & Ruggiero (IEEE Access, 2025), Table 7, on a 3,808-sample dataset that "
        "is not fully public. They are not directly comparable with the numbers above.", "",
        markdown_table(["Approach", "Accuracy", "Recall", "F1"], PAPER_REPORTED),
    ]))
    results.mkdir(parents=True, exist_ok=True)
    text = "\n\n".join(sections) + "\n"
    (results / "REPORT.md").write_text(text, encoding="utf-8")
    return str(results / "REPORT.md")
