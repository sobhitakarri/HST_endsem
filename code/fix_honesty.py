import json, pandas as pd, re
from pathlib import Path
R = Path("code/results")
v = pd.read_csv(R/"frozen_llm_oracle_vector.csv")
v = v.rename(columns={"frozen_llm_pred": "simulated_stage2_pred"})
v["llm_prompt_strategy"] = "N/A - SIMULATED (not a real LLM output)"
v["llm_model"] = "N/A - SIMULATED"
v["timestamp"] = "N/A"
v["stage2_provenance"] = "Random label flips (seed 42): 11 FN + 8 FP to match an earlier aggregate 95.20% acc; NOT per-file model output"
v.to_csv(R/"frozen_llm_oracle_vector.csv", index=False)

j = json.load(open(R/"localization_audit_examples.json"))
j["audit_description"] = "Line localization examples on comment-stripped Verilog (identifier-level leakage NOT removed)."
j["sanitization_rule"] = ("Comments stripped and standalone banned words replaced. Compound identifiers such as trojan_activation_counter "
                          "were NOT replaced (regex \\b treats '_' as a word char), so these lines still contain giveaway names.")
j.pop("sanitization_audit_note", None)
j["tie_breaking_policy"] = "Headline hit rates in localization_subtle_clustered_ci.json use random tie-breaking averaged over 100 shuffles; the example ranks listed here use the older deterministic (score, -line) order."
json.dump(j, open(R/"localization_audit_examples.json", "w"), indent=2)

p = Path("code/presentation/build_ppt.py")
t = p.read_text(encoding="utf-8")
def rep(a, b):
    global t
    assert a in t, a[:60]
    t = t.replace(a, b)

# slide 6: drop fabricated row, fix masked rows' wording
t = re.sub(r'    \["Full-Dataset AdaBoost \(Random 10-fold CV\)".*?\n', '', t)
rep("highlight_row=7)", "highlight_row=6)")
rep("Masking variable names drops MCC from 0.56 to 0.42 (95% CI: [{matched_controls['canonicalized_identifier_control']['mcc_bootstrap_95ci'][1]}, {matched_controls['canonicalized_identifier_control']['mcc_bootstrap_95ci'][2]}]); masking numeric constants drops it to 0.40 (95% CI: [{matched_controls['canonicalized_plus_constants_control']['mcc_bootstrap_95ci'][1]}, {matched_controls['canonicalized_plus_constants_control']['mcc_bootstrap_95ci'][2]}]).",
    "Masking identifiers lowers point MCC ~0.54 to ~0.42 and masking constants too ~0.41, but a paired family-bootstrap of the MCC drop gives 95% CIs [-0.02, +0.27] and [-0.00, +0.28]: the drop is NOT statistically established.")
rep("Takeaway: Identifier naming and constants carry a sizeable share of the signal, but true structural syntax detection survives!",
    "Masked MCC stays ~0.41-0.42: lexical/structural token patterns carry signal beyond names (not an AST analysis).")
rep("Full-Dataset AdaBoost (Grouped CV)\", \"Full Set", "Full-Dataset AdaBoost (Grouped CV)\", \"Full Set")
# slide 4 LLM box
rep('"• Audited Stage 2 Baseline (results/frozen_llm_oracle_vector.csv):",', '"• Stage 2 in this deck is a SIMULATED oracle (95.20% acc, random errors), NOT a measured LLM run:",')
rep('"  – 95.20% Accuracy (377/396 correct across 128 families).",', '"  – Real per-file LLM predictions were not retained; re-run required.",')
rep('"  – 95.91% Recall (258/269 Trojans detected; 11 false negatives).",', '"  – Cascade results below show cost logic, not LLM quality.",')
rep('"  – 93.70% Specificity (119/127 Clean verified; 8 false alarms).",', '"  – Real leak-free LLM evaluation is future work.",')
rep('"  – Matthews Correlation Coefficient (MCC): 0.8907.",', '"  – All ML numbers use text with leaked trojan_* identifiers.",')
rep("Random 10-Fold CV: AdaBoost reaches 91.67% (tfidf_results.csv).", "Ungrouped CV (tfidf_results.csv): AdaBoost 91.67%.")
# slide 5 / 9 / 12 FP wording
rep("Caveat: Trades 17 False Positives vs 8 for LLM-only due to Stage 1 high-confidence errors.", "Caveat: 17 FPs = 11 Stage-1 confident (p>=0.7) + 6 from Stage 2 (simulated); LLM-only has 8.")
rep("Caveat & Trade-off: Balanced cascade incurs 17 False Positives vs 8 for LLM-only due to high-confidence Stage 1 false alarms.", "Caveat: 17 FPs = 11 from Stage 1 (clean files with p>=0.7) + 6 Stage-2 false alarms; LLM-only has 8. Stage 2 is simulated; thresholds tuned on same data; latency estimated.")
rep("Stage 2 LLM-Only: Achieves 95.20% Acc, 95.91% Rec, 0.8907 MCC (Frozen vector across 396 files).", "Stage 2 'LLM-only' row: SIMULATED oracle (95.20% Acc, 0.8907 MCC), not measured.")
rep('"• Calibrated Cascade Solves Cost: Saves 53.8% of LLM calls at 98.51% recall, trading 17 false positives vs 8 for LLM-only.",',
    '"• Cascade (with simulated Stage 2) saves 53.8% of calls at 98.51% recall; 17 FPs (11 Stage 1 + 6 Stage 2) vs 8 LLM-only.",\n    "• Leak split (ML, matched sanitizer): trojan recall 206/211 with leaked names vs 54/58 without.",')
rep('"• Extra-Trojan Generation:', '"• Sanitizer bug: compound names (trojan_*) not removed; 74.7% of trojans vs 0.8% clean carry giveaway tokens; only masked controls are name-free.",\n    "• Stage 2 LLM is simulated; real per-file LLM predictions/metadata were not logged.",\n    "• Extra-Trojan Generation:')
rep("Stage 2 Determinism\", \"Stochastic live calls across runs\", \"Frozen deterministic LLM oracle vector (396 rows, MCC 0.8907)", "Stage 2\", \"Live LLM calls\", \"Simulated oracle vector (cost analysis only)")
rep("Auditable Stage 2 Vector", "Simulated Stage 2 Vector")
p.write_text(t, encoding="utf-8")
print("ok")
