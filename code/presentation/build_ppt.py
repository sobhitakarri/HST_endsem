"""
Master presentation build script — 100% Real Measured Results:
- Provenance confound: Source-majority rule 92.68% acc (0.8346 MCC) vs Grouped-CV AdaBoost 83.84% (0.6731 MCC)
- Sibling leakage: Plain 5-fold 92.09% (MCC 0.8158) vs Grouped 5-fold 83.50% (MCC 0.6721) over 3 seeds -> 8.59-pt drop
- Unified Pooled-OOF Matched-Pairs (N=297, 29 families):
  - AdaBoost: 91.58% Acc, 76.78% BalAcc, 58.06% Clean Rec, 0.5434 MCC [0.4088, 0.6955]
  - Length-only: 0.0568 MCC [-0.0121, 0.1281]; Masked IDs: 0.4237 MCC [0.2917, 0.5921]; Masked IDs+Nums: 0.4141 MCC [0.2929, 0.5586]
- Real Scrubbed Groq LLM (openai/gpt-oss-120b, 297/297 matched, 0 parse failures):
  - 85.86% Acc, 92.11% BalAcc, 100.0% Clean Rec (31/31; Clopper-Pearson >= 88.8%), 84.21% Trojan Rec, 0.5980 MCC [0.4858, 0.7499]
  - Pre-scrub leak split: 85.2% (178/209) vs 80.7% (46/57), Fisher p = 0.42
  - Qualitative FNs cluster within families (crypto_wallet2_top 8, CTLR_Unit_RV32I 7, ALU_RV32I 5, Branch_CTLR 4)
- 25-File Complex Clean IP FP Check (14 Alexforencich + 11 Secworks, 12k char cap): 0/25 FPs (Clopper-Pearson <= 13.72%)
- Subtle Trojan Line Localization (N=80, 100 randomized shuffles): Top-5 = 77.82% vs 53.83% random (+23.99% net lift, CI [+10.46%, +37.68%])
- Real Two-Stage Cascade (N=297 matched, 100% LLM coverage, All-Trojan baseline included):
  - Balanced (0.3/0.7): MCC 0.5599 (diff vs LLM -0.038 [-0.120, +0.038], McNemar p=0.115), 94/297 calls (68.4% saved), 14 fewer FNs vs 6 FPs
"""

from pathlib import Path
import pandas as pd
import json
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

ROOT = Path(__file__).resolve().parent
RES = ROOT.parent / "results"
OUT = ROOT / "HST_Trojan_Detection_Final.pptx"

NAVY = RGBColor(0x12, 0x24, 0x4A)
TEAL = RGBColor(0x00, 0x8C, 0x8C)
RED = RGBColor(0xC0, 0x39, 0x2B)
GREY = RGBColor(0x55, 0x55, 0x55)
LIGHT = RGBColor(0xEE, 0xF3, 0xF8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

definitive_prov = json.loads((RES / "definitive_provenance_and_oracle.json").read_text(encoding="utf-8"))
matched_controls = json.loads((RES / "matched_pairs_controls.json").read_text(encoding="utf-8"))
cv_auc = json.loads((RES / "cv_protocol_and_auc.json").read_text(encoding="utf-8"))
subtle_ci = json.loads((RES / "localization_subtle_clustered_ci.json").read_text(encoding="utf-8"))
real_sum = json.loads((RES / "real_llm_and_cascade_summary.json").read_text(encoding="utf-8"))
cascade_df = pd.read_csv(RES / "cascade_calibrated_results.csv")

source_oracle = definitive_prov["source_majority_baseline"]
full_adaboost = real_sum["full_396_raw_adaboost"]
full_cal_ada = real_sum["full_396_cal_adaboost"]
m_ada = matched_controls["unmasked_adaboost"]
m_len = matched_controls["length_only_control"]
m_id = matched_controls["canonicalized_identifier_control"]
m_num = matched_controls["canonicalized_plus_constants_control"]
m_llm = real_sum["matched_297_llm"]["parsed_only"]
m_llm_cp = m_llm["clean_recall_95ci_clopper_pearson"]
m_llm_split = real_sum["matched_297_llm"]["pre_scrub_leak_split"]
fn_fams = real_sum["matched_297_llm"]["fn_by_family"]
all_troj = real_sum["all_trojan_matched_baseline"]
mcnemar = real_sum["mcnemar_tests"]
mcc_diff = real_sum["cascade_mcc_diff_95ci"]
fp25 = real_sum.get("fp_check_25_clean")

bal_row = next(r for r in real_sum["cascade_table"] if r["Configuration"] == "Balanced Cascade")
wide_row = next(r for r in real_sum["cascade_table"] if r["Configuration"] == "Wide-Window Cascade")
ml_row = next(r for r in real_sum["cascade_table"] if r["Configuration"] == "ML Only (No LLM)")
llm_row = next(r for r in real_sum["cascade_table"] if r["Configuration"] == "LLM Only (Audit All)")

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]

def header(slide, title, subtitle=None):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(1.15))
    bar.fill.solid(); bar.fill.fore_color.rgb = NAVY; bar.line.fill.background()
    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.18), Inches(12.1), Inches(0.8)).text_frame
    tb.text = title
    p = tb.paragraphs[0]; p.font.size = Pt(27); p.font.bold = True; p.font.color.rgb = WHITE
    if subtitle:
        st = slide.shapes.add_textbox(Inches(0.6), Inches(1.22), Inches(12.1), Inches(0.45)).text_frame
        st.text = subtitle
        st.paragraphs[0].font.size = Pt(14.5); st.paragraphs[0].font.italic = True; st.paragraphs[0].font.color.rgb = GREY

def bullets(slide, items, left, top, width, height, size=14):
    tf = slide.shapes.add_textbox(left, top, width, height).text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        level = 0
        if isinstance(it, tuple):
            level, it = it
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        prefix = "• " if level == 0 else "    – "
        p.text = prefix + it
        p.level = level
        p.font.size = Pt(size - 2 * level)
        p.font.color.rgb = NAVY if level == 0 else GREY
        p.space_after = Pt(4)
    return tf

def table(slide, data, left, top, width, height, col_w=None, size=10.5, highlight_row=None):
    rows, cols = len(data), len(data[0])
    t = slide.shapes.add_table(rows, cols, left, top, width, height).table
    if col_w:
        for i, cw in enumerate(col_w):
            t.columns[i].width = Inches(cw)
    for r in range(rows):
        for c in range(cols):
            cell = t.cell(r, c)
            cell.text = str(data[r][c])
            para = cell.text_frame.paragraphs[0]
            para.font.size = Pt(size)
            if r == 0:
                cell.fill.solid(); cell.fill.fore_color.rgb = TEAL
                para.font.bold = True; para.font.color.rgb = WHITE
            else:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor(0xD6, 0xF0, 0xEE) if r == highlight_row else (LIGHT if r % 2 else WHITE)
                para.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
                if r == highlight_row:
                    para.font.bold = True
    return t

def box(slide, left, top, width, height, title, lines, color=TEAL, tsize=16, lsize=12, top_anchor=True):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    s.adjustments[0] = 0.05
    s.fill.solid(); s.fill.fore_color.rgb = LIGHT; s.line.color.rgb = color; s.line.width = Pt(2)
    tf = s.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.22); tf.margin_top = Inches(0.16)
    if top_anchor:
        tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.text = title
    p = tf.paragraphs[0]; p.font.bold = True; p.font.size = Pt(tsize); p.font.color.rgb = color; p.space_after = Pt(5)
    for ln in lines:
        q = tf.add_paragraph(); q.text = ln; q.font.size = Pt(lsize); q.font.color.rgb = NAVY; q.space_after = Pt(3.5)

# ==============================================================================
# Slide 1: Title Slide
# ==============================================================================
s = prs.slides.add_slide(BLANK)
bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
tf = s.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(11.7), Inches(2.2)).text_frame
tf.text = "Shortcut-Aware, Pair-Grounded Hardware Trojan Detection"
tf.paragraphs[0].font.size = Pt(36); tf.paragraphs[0].font.bold = True; tf.paragraphs[0].font.color.rgb = WHITE
p = tf.add_paragraph()
p.text = "Confound Auditing, Scrubbed Groq LLM Evaluation, Line Localization & Calibrated Cost-Aware Cascade"
p.font.size = Pt(20); p.font.color.rgb = RGBColor(0x7F, 0xD8, 0xD8)

tf2 = s.shapes.add_textbox(Inches(0.8), Inches(4.5), Inches(11.7), Inches(1.8)).text_frame
tf2.text = "Based on: V. T. Hayashi & W. V. Ruggiero, IEEE Access (vol. 13, 2025)"
tf2.paragraphs[0].font.size = Pt(17); tf2.paragraphs[0].font.color.rgb = WHITE
q1 = tf2.add_paragraph(); q1.text = "Hardware Security & Trust (HST) — End-Semester Project"; q1.font.size = Pt(15); q1.font.color.rgb = RGBColor(0xC2, 0xD4, 0xEE)
q2 = tf2.add_paragraph(); q2.text = "Measured Artifacts: Source-Oracle Audit + Scrubbed Groq gpt-oss-120b (N=297 & 25-Core FP Check) + Clustered CIs + Real Cascade"; q2.font.size = Pt(13); q2.font.color.rgb = RGBColor(0x9E, 0xAE, 0xC4)

# ==============================================================================
# Slide 2: Introduction
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Introduction: Pre-Silicon Hardware Trojan Threat", "Malicious modifications hidden in third-party Verilog RTL intellectual property")
bullets(s, [
    "Modern SoC design depends on untrusted third-party IP (3PIP) cores across a globalized supply chain.",
    "Hardware Trojans remain dormant during testbenches/ATPG and activate only under rare sequential conditions.",
    "Goal: Static Pre-Silicon Detection directly on human-readable Verilog HDL before tape-out.",
    "Literature Gap: High headline accuracies (>97%) often ignore severe dataset confounds, sibling leakage, and lack localization.",
], Inches(0.6), Inches(1.5), Inches(7.2), Inches(5.2), size=16)

box(s, Inches(8.1), Inches(1.6), Inches(4.6), Inches(2.2), "TRIGGER MECHANISMS", [
    "• Activates only on rare condition / counter",
    "• Specific sequential state transitions",
    "• Avoids activation during manufacturing test",
], color=TEAL, tsize=16, lsize=12)

box(s, Inches(8.1), Inches(4.1), Inches(4.6), Inches(2.3), "PAYLOAD CONSEQUENCES", [
    "• Exfiltration of secret cryptographic keys",
    "• Denial of service (deadlocking buses/cores)",
    "• Functional logic corruption and ALU faults",
], color=RED, tsize=16, lsize=12)

# ==============================================================================
# Slide 3: Dataset Architecture & Confound Breakdown
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Dataset Composition & The Source-Class Confound", "Dissecting 396 RTL designs across 128 core families")

table(s, [
    ["Repository / Source", "Clean (0)", "Trojan (1)", "Total", "Confound Implication"],
    ["Zenodo Benchmark (Hayashi et al.)", "29", "263", "292", "90.1% Trojan (ChatGPT-4 edited)"],
    ["Alexforencich (AXI, UART, I2C)", "44", "0", "44", "100% Clean-Only (Source shortcut)"],
    ["Secworks (AES, SHA, ChaCha)", "32", "0", "32", "100% Clean-Only (Source shortcut)"],
    ["Seed Golden (OpenCores/ISCAS)", "22", "0", "22", "100% Clean-Only (Source shortcut)"],
    ["Seed Trojans (TrustHub)", "0", "6", "6", "100% Trojan-Only"],
    ["Full Unified Benchmark", "127", "269", "396", "Source strongly correlates with label!"],
], Inches(0.6), Inches(1.5), Inches(12.1), Inches(3.0), col_w=[3.0, 1.1, 1.1, 1.1, 5.8], size=10.5, highlight_row=6)

bullets(s, [
    "Provenance Audit: Zenodo clean (29) + Golden (22) + Forencich (44) + Secworks (32) = 127 Clean (uart_rx/tx distinct by SHA-256; keyed by code_sha256).",
    "Sanitizer Identifier Leakage: Word-boundary regex r'\\btrojan\\b' skipped compound names (trojan_activation_counter); 74.7% of Trojans vs 0.8% Clean carry leaked tokens.",
    "The Shortcut Risk: A source-only rule already separates repositories without reading hardware logic.",
    "Sibling Redundancy: 29 core families have ~10 variants each; ungrouped CV splits variants across train and test.",
], Inches(0.6), Inches(4.8), Inches(12.1), Inches(2.3), size=13.0)

# ==============================================================================
# Slide 4: Foundational Approaches & Real Scrubbed LLM Results
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Detection Paradigms: Sibling Leakage & Real Scrubbed LLM", "Quantifying CV leakage in ML and running leak-scrubbed Groq openai/gpt-oss-120b")

box(s, Inches(0.6), Inches(1.6), Inches(5.8), Inches(5.35), "APPROACH 1: NLP + CLASSICAL ML (TF-IDF + AdaBoost)", [
    "• Extracts 1,000 TF-IDF token features (44.5 ms/file OOF).",
    "• Sibling Leakage Measured (same pipeline, 3 seeds, N=396):",
    f"  – Plain 5-fold CV: {cv_auc['plain_stratified_5fold']['acc_mean']}% acc (MCC {cv_auc['plain_stratified_5fold']['mcc_mean']:.2f}).",
    f"  – Grouped 5-fold CV: {cv_auc['grouped_5fold']['acc_mean']}% acc (MCC {cv_auc['grouped_5fold']['mcc_mean']:.2f}) -> {cv_auc['sibling_leakage_gap_acc']}-pt drop.",
    "  – Paper-style PyCaret 10-fold CV (tfidf_results.csv): 91.67% acc.",
    f"• Calibrated ML AUC (N=396): {cv_auc['auc']['all']:.3f} all | {cv_auc['auc']['leaked_trojans_vs_clean']:.3f} leaked vs {cv_auc['auc']['noleak_trojans_vs_clean']:.3f} no-leak.",
    f"  – Paired bootstrap AUC drop: +{cv_auc['auc']['auc_drop_leaked_minus_noleak_95ci'][0]:.3f} (95% CI [{cv_auc['auc']['auc_drop_leaked_minus_noleak_95ci'][1]:.3f}, {cv_auc['auc']['auc_drop_leaked_minus_noleak_95ci'][2]:.3f}] — non-significant).",
], color=NAVY, tsize=14.5, lsize=11.0)

fp_line = (
    f"• Complex Clean IP Check: 0/{fp25['n_parsed']} FPs across 14 Forencich + 11 Secworks cores (95% upper bound {fp25['fp_rate_95ci_clopper_pearson'][1]}%)."
    if fp25 else "• Unmatched clean cores pending separate FP check."
)

box(s, Inches(6.75), Inches(1.6), Inches(6.0), Inches(5.35), "APPROACH 2: REAL SCRUBBED GROQ LLM (gpt-oss-120b)", [
    "• Earlier commit bfb9bca hit 100% on 6 prompts (unscrubbed, unknown/small sample; not a controlled comparison vs ~84%).",
    f"• Real Scrubbed Evaluation (N=297 matched, 0 parse failures):",
    f"  – MCC: {m_llm['mcc']:.3f} (95% CI {m_llm['mcc_95ci'][1]:.3f}–{m_llm['mcc_95ci'][2]:.3f}) | Balanced Acc: {m_llm['balanced_acc']}% | Acc: {m_llm['accuracy']}%.",
    f"  – Trojan Recall: {m_llm['trojan_recall']}% ({m_llm['tp']}/{m_llm['tp']+m_llm['fn']}) | Clean Recall: {m_llm['clean_recall']}% (31/31; exact 95% lower bound >= {m_llm_cp[1]:.1f}%).",
    f"  – Pre-scrub leak split: {m_llm_split['scrubbed_llm_recall_on_pre_scrub_leaked_trojans'][2]:.1f}% ({m_llm_split['scrubbed_llm_recall_on_pre_scrub_leaked_trojans'][0]}/{m_llm_split['scrubbed_llm_recall_on_pre_scrub_leaked_trojans'][1]}) vs {m_llm_split['scrubbed_llm_recall_on_noleak_trojans'][2]:.1f}% ({m_llm_split['scrubbed_llm_recall_on_noleak_trojans'][0]}/{m_llm_split['scrubbed_llm_recall_on_noleak_trojans'][1]}) no-leak (Fisher p={m_llm_split['fisher_exact_p']:.2f}).",
    f"  – Error clustering: 42 misses cluster by family (crypto_wallet2_top {fn_fams.get('crypto_wallet2_top',0)}, CTLR_Unit {fn_fams.get('CTLR_Unit_RV32I',0)}, ALU {fn_fams.get('ALU_RV32I',0)}, Branch_CTLR {fn_fams.get('Branch_CTLR',0)}).",
    fp_line,
], color=TEAL, tsize=14.5, lsize=10.8)

# ==============================================================================
# Slide 5: Novelty Architecture
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Our Research Contributions (Novelty Plan A + B + C)", "A defense-ready framework addressing shortcuts, explainability, and compute cost")

box(s, Inches(0.6), Inches(1.6), Inches(3.8), Inches(5.2), "A. SHORTCUT & MATCHED AUDIT", [
    f"• Source-Majority Oracle: {source_oracle['accuracy']}% acc (MCC {source_oracle['mcc']:.4f}) beats Grouped ML ({full_adaboost['accuracy']}%, MCC {full_adaboost['mcc']:.4f}).",
    f"• Matched-Pairs ML (N=297): Pooled OOF MCC {m_ada['mcc']:.4f} (CI [{m_ada['mcc_95ci'][1]}, {m_ada['mcc_95ci'][2]}]).",
    f"• Scrubbed LLM (N=297): MCC {m_llm['mcc']:.4f} with 31/31 clean specificity (>= {m_llm_cp[1]:.1f}% CI).",
    f"• Naming Controls: Length MCC {m_len['mcc']:.3f}; masked IDs+nums keep MCC {m_num['mcc']:.3f}.",
], color=NAVY, tsize=15.5, lsize=11.5)

box(s, Inches(4.7), Inches(1.6), Inches(3.8), Inches(5.2), "B. LINE-LEVEL LOCALIZER", [
    "• Free Ground-Truth Diff Labels: SequenceMatcher diffs on 266 clean/trojan RTL pairs.",
    "• 100-Shuffle Randomized Tie-Breaker: Eliminates top-of-file declaration bias.",
    "• Hypergeometric Random Baseline: Exact combinatorial chance P(hit@k) per file length.",
    f"• Clustered Family Lift: Subtle Trojans (N=80) achieve {subtle_ci['top_5']['model_hit'][0]}% at Top-5 vs {subtle_ci['top_5']['random_baseline'][0]}% random ({subtle_ci['top_5']['net_lift'][0]:+}% lift).",
], color=TEAL, tsize=15.5, lsize=11.5)

box(s, Inches(8.8), Inches(1.6), Inches(3.8), Inches(5.2), "C. REAL CALIBRATED CASCADE", [
    "• Sigmoid Stage-1 + Real Stage-2 (gpt-oss-120b, N=297 matched).",
    f"• Balanced (0.3–0.7): MCC {bal_row['MCC']:.3f} vs {llm_row['MCC']:.3f} LLM-only (McNemar p={mcnemar['balanced_vs_llm_only']['p_value']:.2f}; MCC diff CI [{mcc_diff['balanced_minus_llm_only_95ci'][1]:.2f}, {mcc_diff['balanced_minus_llm_only_95ci'][2]:.2f}]).",
    f"• Sends {bal_row['API Calls Saved (%)']}% fewer files ({bal_row['LLM Calls']}/297) and cuts latency {llm_row['Measured Latency (s)']:.0f}s -> {bal_row['Measured Latency (s)']:.0f}s.",
    "• Error-type trade-off: recovers 14 missed trojans (FN 42->28) while adding 6 Stage-1 FPs (FP 0->6).",
], color=RED, tsize=15.5, lsize=11.3)

# ==============================================================================
# Slide 6: Novelty A - Source-Oracle & Matched-Pairs Benchmark
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Novelty A: Source-Oracle vs. Matched-Pairs & Real LLM", "Lead with MCC & Balanced Accuracy (All-Trojan baseline already scores 89.56% accuracy)")

table(s, [
    ["Model / Evaluation", "Scope", "MCC (95% CI)", "Bal. Acc", "Clean Rec", "Trojan Rec", "Accuracy"],
    ["Source-Majority Oracle", "Full (N=396)", f"{source_oracle['mcc']:.4f}", f"{source_oracle['balanced_acc']}%", f"{source_oracle['clean_recall']}%", f"{source_oracle['trojan_recall']}%", f"{source_oracle['accuracy']}%"],
    ["Grouped AdaBoost (Raw / Calibrated)", "Full (N=396)", f"{full_adaboost['mcc']:.4f} / {full_cal_ada['mcc']:.4f}", f"{full_adaboost['balanced_acc']}% / {full_cal_ada['balanced_acc']}%", f"{full_adaboost['clean_recall']}% / {full_cal_ada['clean_recall']}%", f"{full_adaboost['trojan_recall']}% / {full_cal_ada['trojan_recall']}%", f"{full_adaboost['accuracy']}% / {full_cal_ada['accuracy']}%"],
    ["All-Trojan Majority Baseline", "Matched (N=297)", "0.0000", "50.00%", "0.00%", "100.00%", "89.56%"],
    ["Length-Only Control", "Matched (N=297)", f"{m_len['mcc']:.4f} [{m_len['mcc_95ci'][1]}, {m_len['mcc_95ci'][2]}]", f"{m_len['balanced_acc']}%", f"{m_len['clean_recall']}%", f"{m_len['trojan_recall']}%", f"{m_len['accuracy']}%"],
    ["Masked Identifiers (ID_0, ID_1...)", "Matched (N=297)", f"{m_id['mcc']:.4f} [{m_id['mcc_95ci'][1]}, {m_id['mcc_95ci'][2]}]", f"{m_id['balanced_acc']}%", f"{m_id['clean_recall']}%", f"{m_id['trojan_recall']}%", f"{m_id['accuracy']}%"],
    ["Masked IDs + Numeric Constants", "Matched (N=297)", f"{m_num['mcc']:.4f} [{m_num['mcc_95ci'][1]}, {m_num['mcc_95ci'][2]}]", f"{m_num['balanced_acc']}%", f"{m_num['clean_recall']}%", f"{m_num['trojan_recall']}%", f"{m_num['accuracy']}%"],
    ["Unmasked AdaBoost (Pooled OOF)", "Matched (N=297)", f"{m_ada['mcc']:.4f} [{m_ada['mcc_95ci'][1]}, {m_ada['mcc_95ci'][2]}]", f"{m_ada['balanced_acc']}%", f"{m_ada['clean_recall']}%", f"{m_ada['trojan_recall']}%", f"{m_ada['accuracy']}%"],
    ["Real Scrubbed LLM (gpt-oss-120b)", "Matched (N=297)", f"{m_llm['mcc']:.4f} [{m_llm['mcc_95ci'][1]}, {m_llm['mcc_95ci'][2]}]", f"{m_llm['balanced_acc']}%", f"{m_llm['clean_recall']}% (>={m_llm_cp[1]:.1f}%)", f"{m_llm['trojan_recall']}%", f"{m_llm['accuracy']}%"],
], Inches(0.45), Inches(1.5), Inches(12.43), Inches(3.85), col_w=[3.1, 1.5, 2.48, 1.3, 1.45, 1.3, 1.3], size=9.2, highlight_row=8)

bullets(s, [
    f"Accuracy Is Misleading: All-Trojan baseline hits {all_troj['accuracy']}% accuracy on N=297 (MCC 0.0), beating LLM-only ({m_llm['accuracy']}%) — report MCC & Bal. Acc.",
    "Matched-Pair Controls (N=297, 29 families, zero source confound):",
    (1, f"Length-only MCC is {m_len['mcc']:.4f} (CI crosses 0: [{m_len['mcc_95ci'][1]}, {m_len['mcc_95ci'][2]}]); negligible standalone signal."),
    (1, f"Masking IDs/constants shifts point MCC {m_ada['mcc']:.3f} -> {m_id['mcc']:.3f} / {m_num['mcc']:.3f}; paired drop CIs [{m_id['mcc_drop_vs_unmasked_95ci'][1]}, {m_id['mcc_drop_vs_unmasked_95ci'][2]}] & [{m_num['mcc_drop_vs_unmasked_95ci'][1]}, {m_num['mcc_drop_vs_unmasked_95ci'][2]}] include zero, while masked MCC ~0.41-0.42 stays >0."),
    (1, f"Real Scrubbed LLM reaches {m_llm['balanced_acc']}% Balanced Acc and MCC {m_llm['mcc']:.4f} (31/31 clean specificity, exact 95% lower bound >= {m_llm_cp[1]:.1f}%)."),
], Inches(0.55), Inches(5.45), Inches(12.2), Inches(1.8), size=11.5)

# ==============================================================================
# Slide 7: Novelty B - Ground Truth Diff Extraction on Sanitized RTL
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Novelty B: Free Ground-Truth Line Diff Extraction", "Extracting exact modified lines across 266 matched pairs on sanitized Verilog")

bullets(s, [
    "The Paper's Gap: Hayashi & Ruggiero provided only whole-file binary classification; Trojan localization was left as an open challenge.",
    "Our Automated Solution: Because Zenodo provides clean golden baselines and derived Trojan variants, we extracted ground truth for free.",
    "Sanitization Alignment: Both golden and Trojan files had comments stripped before diffing, matching line numbers to the TF-IDF feature extractor (compound trojan_* identifiers remained in those un-masked diffs).",
    "Benchmark Statistics: 266 matched Trojan files across 29 hardware families annotated (results/ground_truth_diff_labels.json).",
], Inches(0.6), Inches(1.6), Inches(12.1), Inches(2.8), size=14.5)

box(s, Inches(0.6), Inches(4.6), Inches(6.0), Inches(2.4), "ALL MATCHED PAIRS (N = 266)", [
    "• Average file length: 59.2 sanitized lines",
    "• Average modified lines: 20.8 lines (46.4% of file)",
    "• Includes both large LLM rewrites and compact triggers.",
    "• High label density limits apparent lift beyond Top-1.",
], color=NAVY, tsize=15, lsize=12)

box(s, Inches(6.8), Inches(4.6), Inches(6.0), Inches(2.4), "SUBTLE TROJANS SUBSET (N = 80)", [
    "• Filtered to stealthy Trojans (diff <= 30% of file)",
    "• Average modified lines: 5.4 lines (14.7% of file)",
    "• Reflects realistic, surgical trigger insertions.",
    "• Rigorous testbed for localization lift over random chance.",
], color=TEAL, tsize=15, lsize=12)

# ==============================================================================
# Slide 8: Novelty B - Localization vs Random Baseline
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Novelty B: Line-Level Localization vs. Random Guessing", "Quantifying true attribution lift using exact Hypergeometric random baselines and 100-shuffle tie-breaking")

table(s, [
    ["Top-K Budget", "Subtle Model Hit (N=80)", "95% Bootstrap CI (Family)", "Random Baseline (Exact)", "Net Attribution Lift", "Relative Lift"],
    ["Top-1 Line", f"{subtle_ci['top_1']['model_hit'][0]}%", f"[{subtle_ci['top_1']['model_hit'][1]}%, {subtle_ci['top_1']['model_hit'][2]}%]", f"{subtle_ci['top_1']['random_baseline'][0]}%", f"{subtle_ci['top_1']['net_lift'][0]:+}% (CI crosses 0)", f"{subtle_ci['top_1']['relative_lift']}"],
    ["Top-3 Lines", f"{subtle_ci['top_3']['model_hit'][0]}%", f"[{subtle_ci['top_3']['model_hit'][1]}%, {subtle_ci['top_3']['model_hit'][2]}%]", f"{subtle_ci['top_3']['random_baseline'][0]}%", f"{subtle_ci['top_3']['net_lift'][0]:+}% (CI crosses 0)", f"{subtle_ci['top_3']['relative_lift']}"],
    ["Top-5 Lines", f"{subtle_ci['top_5']['model_hit'][0]}%", f"[{subtle_ci['top_5']['model_hit'][1]}%, {subtle_ci['top_5']['model_hit'][2]}%]", f"{subtle_ci['top_5']['random_baseline'][0]}%", f"{subtle_ci['top_5']['net_lift'][0]:+}% [Strictly > 0]", f"{subtle_ci['top_5']['relative_lift']}"],
    ["Top-10 Lines", f"{subtle_ci['top_10']['model_hit'][0]}%", f"[{subtle_ci['top_10']['model_hit'][1]}%, {subtle_ci['top_10']['model_hit'][2]}%]", f"{subtle_ci['top_10']['random_baseline'][0]}%", f"{subtle_ci['top_10']['net_lift'][0]:+}%", f"{subtle_ci['top_10']['relative_lift']}"],
], Inches(0.6), Inches(1.6), Inches(12.1), Inches(3.0), col_w=[1.8, 2.2, 2.5, 2.0, 2.1, 1.5], size=11, highlight_row=3)

bullets(s, [
    "Neutral Tie-Breaking: Lines with identical token weights were averaged over 100 randomized shuffles, eliminating line-position bias.",
    "Hypergeometric Random Baseline: Exact combinatorial chance P(Hit@k) = 1 - hypergeom(N-M, k) / hypergeom(N, k).",
    "Headline Finding (Lead with Top-5):",
    (1, f"Top-5 Hit Rate achieves {subtle_ci['top_5']['model_hit'][0]}% vs. {subtle_ci['top_5']['random_baseline'][0]}% random chance ({subtle_ci['top_5']['net_lift'][0]:+}% net lift, 95% CI: [{subtle_ci['top_5']['net_lift'][1]}%, {subtle_ci['top_5']['net_lift'][2]}%])."),
    (1, "The Top-5 95% CI is strictly positive and bounded away from zero; Top-1 and Top-3 CIs cross zero due to family clustering variance."),
    (1, "Caveat: Line scorer operates on un-masked text (with compound trojan_* identifiers); masked-line attribution is future work."),
], Inches(0.6), Inches(4.8), Inches(12.1), Inches(2.3), size=12.5)

# ==============================================================================
# Slide 9: Novelty C - Real Calibrated Two-Stage Cascade
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Novelty C: Real Calibrated Two-Stage Cascade (N=297 Matched)", "Leading with MCC & call savings (error trade-off: 14 fewer missed trojans vs 6 false alarms)")

pareto_img = RES / "cascade_pareto_curve.png"
if pareto_img.exists():
    s.shapes.add_picture(str(pareto_img), Inches(0.45), Inches(1.65), width=Inches(5.85))

casc_rows = [["Configuration", "MCC", "Bal.Acc", "Troj.Rec", "CleanRec", "FP (FN)", "Calls", "Saved", "Lat(s)"]]
casc_rows.append(["All-Trojan Base", f"{all_troj['mcc']:.3f}", f"{all_troj['balanced_acc']}%", "100.0%", "0.0%", f"{all_troj['fp']} ({all_troj['fn']})", "0", "—", "—"])
for _, row in cascade_df.iterrows():
    nm = str(row["Configuration"]).replace(" Cascade", "").replace(" (No LLM)", "").replace(" (Audit All)", "")
    casc_rows.append([
        nm,
        f"{row['MCC']:.3f}",
        f"{row['Balanced Acc (%)']}%",
        f"{row['Recall (%)']}%",
        f"{row['Clean Recall (%)']}%",
        f"{int(row['FP'])} ({int(row['FN'])})",
        f"{int(row['LLM Calls'])}",
        f"{row['API Calls Saved (%)']}%",
        f"{row['Measured Latency (s)']:.1f}",
    ])

table(s, casc_rows, Inches(6.4), Inches(1.65), Inches(6.5), Inches(3.55), col_w=[1.25, 0.58, 0.72, 0.75, 0.78, 0.68, 0.52, 0.62, 0.60], size=8.5, highlight_row=4)

fp25_bullet = (
    f"25-Core Complex Clean FP Check (14 Forencich + 11 Secworks, 12k char cap): 0/{fp25['n_parsed']} FPs (Clopper-Pearson 95% CI [0.0%, {fp25['fp_rate_95ci_clopper_pearson'][1]}%], lat {fp25['mean_latency_s']}s/file); 51 remaining os_* cores pending."
    if fp25 else "Unmatched 76 large clean cores pending separate FP check."
)

bullets(s, [
    f"Balanced (0.3–0.7) Trade-off: Cuts LLM calls {bal_row['API Calls Saved (%)']}% ({bal_row['LLM Calls']}/297; full-396 ML routing saves {bal_row['Full396_Calls_Saved (%)']}%) & latency {llm_row['Measured Latency (s)']:.1f}s -> {bal_row['Measured Latency (s)']:.1f}s; recovers 14 missed trojans (FN {llm_row['FN']}->{bal_row['FN']}) while adding {bal_row['FP']} Stage-1 FPs (FP 0->{bal_row['FP']}).",
    f"Matches LLM-Only Within Noise: McNemar p={mcnemar['balanced_vs_llm_only']['p_value']:.3f} ({mcnemar['balanced_vs_llm_only']['p1_right_p2_wrong']} vs {mcnemar['balanced_vs_llm_only']['p1_wrong_p2_right']}); family-bootstrap MCC diff Balanced - LLM = {mcc_diff['balanced_minus_llm_only_95ci'][0]:+.3f} (CI [{mcc_diff['balanced_minus_llm_only_95ci'][1]:.3f}, {mcc_diff['balanced_minus_llm_only_95ci'][2]:.3f}]).",
    "Pre-Fixed Thresholds: The 5 cutoff windows were fixed prior to the real LLM run (not tuned on it); Stage-1 OOF probs remain from the same 297 files.",
    fp25_bullet,
], Inches(0.55), Inches(5.35), Inches(12.2), Inches(1.95), size=10.8)

# ==============================================================================
# Slide 10: Comparison Table - Paper vs Our Implementation
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Comparison: IEEE Access Paper vs. This Implementation", "Methodological improvements, shortcut controls, and real measured evaluations")

table(s, [
    ["Dimension", "Original Paper (Hayashi & Ruggiero 2025)", "Our Controlled Implementation (Plan A+B+C)"],
    ["Cross-Validation Split", "Random 10-fold CV (91.67%; sibling leakage)", f"5-fold StratifiedGroupKFold ({cv_auc['grouped_5fold']['acc_mean']}%; {cv_auc['sibling_leakage_gap_acc']}-pt drop vs plain {cv_auc['plain_stratified_5fold']['acc_mean']}%)"],
    ["Confound Diagnosis", "Not investigated (Source vs. label correlation unaddressed)", f"Full Shortcut Audit: Source-oracle ({source_oracle['accuracy']}%, MCC {source_oracle['mcc']:.4f}) beats ML ({full_adaboost['accuracy']}%)"],
    ["Matched-Pairs ML", "Evaluated on mixed unsegmented benchmark", f"Pooled OOF on 29 families (N=297): AdaBoost MCC {m_ada['mcc']:.4f} [{m_ada['mcc_95ci'][1]}, {m_ada['mcc_95ci'][2]}]"],
    ["Naming & Constant Controls", "Standalone \\b regex leaked compound trojan_* names (74.7%)", f"Length MCC {m_len['mcc']:.3f}; Masked IDs MCC {m_id['mcc']:.3f}; IDs+Constants MCC {m_num['mcc']:.3f} (signal survives)"],
    ["Zero-Shot LLM Audit", "Unscrubbed code (commit bfb9bca 100%, unknown sample)", f"Real Scrubbed Groq gpt-oss-120b (N=297): MCC {m_llm['mcc']:.4f}, {m_llm['clean_recall']}% Clean Rec (>={m_llm_cp[1]:.1f}%), {m_llm['trojan_recall']}% Rec"],
    ["Trojan Localization", "None (Left as human inspection future work)", f"Line Localizer with 100-shuffle tie-breaking ({subtle_ci['top_5']['model_hit'][0]}% Top-5 vs {subtle_ci['top_5']['random_baseline'][0]}% random)"],
    ["Deployment Cascade", "Isolated ML or Isolated LLM", f"Real Cascade (N=297): Balanced MCC {bal_row['MCC']:.3f} (McNemar p={mcnemar['balanced_vs_llm_only']['p_value']:.2f}), {bal_row['API Calls Saved (%)']}% fewer calls"],
], Inches(0.5), Inches(1.5), Inches(12.33), Inches(5.3), col_w=[2.2, 4.4, 5.73], size=10.2)

# ==============================================================================
# Slide 11: Modular Software Architecture
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "System Architecture & Software Implementation", "Reproducible Python pipeline executing the entire experimental framework")

table(s, [
    ["Pipeline Stage", "Implementation Script / Artifact", "Functionality & Methodology"],
    ["Data & Sanitization Audit", "audit_sanitization_leakage.py", "Documents word-boundary regex bug (74.7% vs 0.8% leak) & SHA-256 overlap check"],
    ["Matched Controls & Localization", "run_comprehensive_controls_and_localization.py", "Runs length/identifier/constant masking + 100-shuffle randomized tie-breaking"],
    ["Real Scrubbed LLM Evaluator", "run_real_llm_eval.py", "Scrubs deadbeef & trojan_* to sig_N; calls openai/gpt-oss-120b (caches llm_raw_responses.jsonl)"],
    ["Complex Clean FP Check", "run_fp_check_25_clean.py", "Tests 25 large Forencich/Secworks clean cores truncated at 12k chars (fp_check_25_clean.jsonl)"],
    ["Generation Failure Diag", "diagnose_gen_failures.py", "Checks all 3 failed synthetic trojan calls (HTTP 200 finish_reason='stop', refusal text)"],
    ["Unified Stats & Cascade", "evaluate_real_llm_and_cascade.py", "Computes pooled OOF controls, paired CIs, Fisher p, real cascade, latency & McNemar tests"],
    ["Real Per-File Vector", "results/real_llm_and_cascade_vector.csv", "Records OOF ML prob, raw/cal pred, real LLM response, status, finish_reason & latency_s"],
], Inches(0.5), Inches(1.55), Inches(12.33), Inches(5.1), col_w=[2.5, 3.8, 6.03], size=10.2)

# ==============================================================================
# Slide 12: Defense-Ready Conclusions & Honest Limitations
# ==============================================================================
s = prs.slides.add_slide(BLANK)
header(s, "Conclusion, Headline Claim & Honest Limitations", "Measured findings from our confound audit, real scrubbed LLM run, and cascade")

box(s, Inches(0.6), Inches(1.5), Inches(5.85), Inches(5.45), "DEFENSIBLE HEADLINE & CONCLUSIONS", [
    "• Core Headline: On 297 matched designs with names scrubbed, a real zero-shot gpt-oss-120b run reaches MCC 0.60 (95% CI 0.49–0.75). A calibrated cascade matches it within noise (MCC 0.56, McNemar p = 0.12) while sending 68% fewer files to the LLM, trading 14 fewer missed trojans for 6 false alarms.",
    f"• Confound & Leakage: Source-only gets {source_oracle['accuracy']}% (MCC {source_oracle['mcc']:.2f}) vs Grouped ML {full_adaboost['accuracy']}% (MCC {full_adaboost['mcc']:.2f}); grouping drops CV {cv_auc['sibling_leakage_gap_acc']} pts ({cv_auc['plain_stratified_5fold']['acc_mean']}% -> {cv_auc['grouped_5fold']['acc_mean']}%).",
    f"• Matched-Pairs ML (N=297): Pooled OOF MCC {m_ada['mcc']:.4f}; masked IDs+nums keep MCC {m_num['mcc']:.4f} (CI [{m_num['mcc_95ci'][1]}, {m_num['mcc_95ci'][2]}]); calibrated no-leak AUC {cv_auc['auc']['noleak_trojans_vs_clean']:.3f} (drop CI [{cv_auc['auc']['auc_drop_leaked_minus_noleak_95ci'][1]:.3f}, {cv_auc['auc']['auc_drop_leaked_minus_noleak_95ci'][2]:.3f}]).",
    f"• Localization (Subtle N=80): Top-5 hits {subtle_ci['top_5']['model_hit'][0]}% vs {subtle_ci['top_5']['random_baseline'][0]}% random ({subtle_ci['top_5']['net_lift'][0]:+}% lift, CI > 0).",
], color=TEAL, tsize=14.5, lsize=10.8)

fp_lim = (
    f"• Remaining Unmatched Clean Cores: 25-core FP check (14 Forencich + 11 Secworks, 12k cap) scored 0/25 FPs (95% upper bound {fp25['fp_rate_95ci_clopper_pearson'][1]}%); 51 remaining os_* clean cores were skipped under the 200k TPD cap."
    if fp25 else "• Remaining Unmatched Clean Cores: 76 large clean cores skipped under 200k TPD cap."
)

box(s, Inches(6.85), Inches(1.5), Inches(5.9), Inches(5.45), "HONEST LIMITATIONS & FUTURE WORK", [
    "• Pre-Scrub Sanitizer Bug: Default sanitizer leaked trojan_* names in 74.7% of trojans; ML & localization used that text (real LLM used fixed sig_N scrubbing; masked ML controls are name-free).",
    fp_lim,
    "• Scoped Trojan Generation Refusals: All 3 failed calls tested in diagnose_gen_failures.py (iscas_c17, cla_32, iscas_c432, one prompt) returned HTTP 200 finish_reason='stop' with refusal text ('We must refuse.'); other prompts/models not tested.",
    "• Benchmark Narrow Scope: Single Zenodo generator (ChatGPT-4) and only 31 clean matched files (exact 95% clean-recall lower bound >= 88.8%).",
    "• Correlated LLM Misses: 42 FNs cluster in crypto_wallet2_top (8), CTLR_Unit_RV32I (7), ALU_RV32I (5), Branch_CTLR (4); unscrubbed 297-file ablation & netlist mapping remain future work.",
], color=RED, tsize=14.5, lsize=10.6)

try:
    prs.save(OUT)
    saved_path = OUT
except PermissionError:
    saved_path = ROOT / "HST_Trojan_Detection_Final_v2.pptx"
    prs.save(saved_path)
    print(f"[Warn] {OUT.name} is open/locked by PowerPoint; saved updated deck to {saved_path}")
print(f"Presentation successfully updated: {saved_path} ({len(prs.slides)} slides)")
