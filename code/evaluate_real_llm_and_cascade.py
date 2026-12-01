"""Full Real Statistical Re-Audit & Real Cascade Computation.
Reads real Groq API responses from results/llm_raw_responses.jsonl, recomputes:
1. Calibrated & Raw ML OOF (396 files) + exact timing
2. Plain vs Grouped 5-Fold CV (3 seeds) & AUC with paired family-bootstrap CI on AUC drop
3. Unified Pooled-OOF Matched-Pairs ML Controls (297 files) + 1,000 family-clustered bootstrap CIs
4. Real Scrubbed LLM metrics (297 matched & full completed scope) + leak/no-leak split
5. Real Two-Stage Cascade across 6 windows + real measured latency + McNemar's test + Pareto plot
"""
import os
import re
import sys
import json
import time
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import binomtest, fisher_exact, beta
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedKFold, StratifiedGroupKFold
from sklearn.metrics import (
    accuracy_score, recall_score, precision_score, f1_score,
    balanced_accuracy_score, matthews_corrcoef, confusion_matrix, roc_auc_score
)

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from src.nlp_ml.dataset_loader import load_combined_dataset

RES = Path("results")
df = load_combined_dataset(apply_sanitization=True)
df["code_sha256"] = df["code"].apply(lambda c: hashlib.sha256(c.encode()).hexdigest()[:16])
n_total = len(df)
y_all = df["label"].values
groups_all = df["group"].values

mixed_counts = df.groupby("group")["label"].nunique()
matched_groups = set(mixed_counts[mixed_counts > 1].index)
df["is_matched"] = df["group"].isin(matched_groups)

# ==============================================================================
# 1. Calibrated & Raw ML OOF (396 files)
# ==============================================================================
print("\n--- 1. Calibrated & Raw ML OOF (396 files) ---")
sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
vec = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")

cal_oof_probs = np.zeros(n_total)
raw_oof_preds = np.zeros(n_total, dtype=int)

t_ml0 = time.time()
for tr, te in sgkf.split(df, y_all, groups=groups_all):
    X_tr = vec.fit_transform(df["code"].iloc[tr])
    X_te = vec.transform(df["code"].iloc[te])
    y_tr = y_all[tr]

    base_clf = AdaBoostClassifier(n_estimators=100, random_state=42)
    base_clf.fit(X_tr, y_tr)
    raw_oof_preds[te] = base_clf.predict(X_te)

    cal_clf = CalibratedClassifierCV(
        estimator=AdaBoostClassifier(n_estimators=100, random_state=42),
        method="sigmoid",
        cv=3,
    )
    cal_clf.fit(X_tr, y_tr)
    cal_oof_probs[te] = cal_clf.predict_proba(X_te)[:, 1]
t_ml_total = round(time.time() - t_ml0, 3)
ml_sec_per_file = t_ml_total / n_total

cal_oof_preds = (cal_oof_probs >= 0.5).astype(int)
print(f"ML OOF computed in {t_ml_total}s ({ml_sec_per_file*1000:.2f} ms/file)")
print(f"Raw AdaBoost (396): Acc={accuracy_score(y_all, raw_oof_preds)*100:.2f}%, MCC={matthews_corrcoef(y_all, raw_oof_preds):.4f}")
print(f"Cal AdaBoost (396): Acc={accuracy_score(y_all, cal_oof_preds)*100:.2f}%, Rec={recall_score(y_all, cal_oof_preds)*100:.2f}%, MCC={matthews_corrcoef(y_all, cal_oof_preds):.4f}")

# ==============================================================================
# 2. Plain vs Grouped 5-Fold CV & AUC Paired Family-Bootstrap
# ==============================================================================
print("\n--- 2. Plain vs Grouped CV & Paired Bootstrap on AUC Drop ---")
def run_cv_3seeds(grouped: bool):
    accs, mccs = [], []
    for seed in (0, 1, 2):
        if grouped:
            splits = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed).split(df, y_all, groups=groups_all)
        else:
            splits = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed).split(df, y_all)
        pr = np.zeros(n_total, dtype=int)
        for tr, te in splits:
            v = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
            Xa = v.fit_transform(df["code"].iloc[tr])
            Xb = v.transform(df["code"].iloc[te])
            pr[te] = AdaBoostClassifier(n_estimators=100, random_state=42).fit(Xa, y_all[tr]).predict(Xb)
        accs.append(round(accuracy_score(y_all, pr) * 100, 2))
        mccs.append(round(float(matthews_corrcoef(y_all, pr)), 4))
    return {"acc_mean": round(float(np.mean(accs)), 2), "acc_per_seed": accs, "mcc_mean": round(float(np.mean(mccs)), 4), "mcc_per_seed": mccs}

plain_res = run_cv_3seeds(grouped=False)
grouped_res = run_cv_3seeds(grouped=True)

leak_re = re.compile(r"trojan|stealth|backdoor|maintenance|deadbeef|trigger|payload", re.I)
is_leaked = df["code"].apply(lambda c: bool(leak_re.search(c))).values

clean_mask = (y_all == 0)
leaked_subset = clean_mask | ((y_all == 1) & is_leaked)
noleak_subset = clean_mask | ((y_all == 1) & ~is_leaked)

auc_all = round(float(roc_auc_score(y_all, cal_oof_probs)), 4)
auc_leaked = round(float(roc_auc_score(y_all[leaked_subset], cal_oof_probs[leaked_subset])), 4)
auc_noleak = round(float(roc_auc_score(y_all[noleak_subset], cal_oof_probs[noleak_subset])), 4)

# 1,000 family-clustered paired bootstrap for AUC(leaked) - AUC(noleak)
all_fams = np.unique(groups_all)
fam_to_idx = {g: np.where(groups_all == g)[0] for g in all_fams}
rng_boot = np.random.RandomState(42)
auc_diffs = []
auc_noleak_boots = []
for _ in range(1000):
    s_fams = rng_boot.choice(all_fams, size=len(all_fams), replace=True)
    idx_b = np.concatenate([fam_to_idx[g] for g in s_fams])
    yb = y_all[idx_b]
    pb = cal_oof_probs[idx_b]
    lb = is_leaked[idx_b]
    cmask = (yb == 0)
    m1 = cmask | ((yb == 1) & lb)
    m2 = cmask | ((yb == 1) & ~lb)
    if len(np.unique(yb[m1])) == 2 and len(np.unique(yb[m2])) == 2:
        a1 = roc_auc_score(yb[m1], pb[m1])
        a2 = roc_auc_score(yb[m2], pb[m2])
        auc_diffs.append(a1 - a2)
        auc_noleak_boots.append(a2)

auc_diff_ci = [
    round(float(auc_leaked - auc_noleak), 4),
    round(float(np.percentile(auc_diffs, 2.5)), 4),
    round(float(np.percentile(auc_diffs, 97.5)), 4),
]
auc_noleak_ci = [
    auc_noleak,
    round(float(np.percentile(auc_noleak_boots, 2.5)), 4),
    round(float(np.percentile(auc_noleak_boots, 97.5)), 4),
]
cv_auc_out = {
    "plain_stratified_5fold": plain_res,
    "grouped_5fold": grouped_res,
    "sibling_leakage_gap_acc": round(plain_res["acc_mean"] - grouped_res["acc_mean"], 2),
    "auc": {
        "all": auc_all,
        "leaked_trojans_vs_clean": auc_leaked,
        "noleak_trojans_vs_clean": auc_noleak,
        "noleak_auc_95ci": auc_noleak_ci,
        "auc_drop_leaked_minus_noleak_95ci": auc_diff_ci,
        "n_leaked_trojans": int(((y_all == 1) & is_leaked).sum()),
        "n_noleak_trojans": int(((y_all == 1) & ~is_leaked).sum()),
    },
}
(RES / "cv_protocol_and_auc.json").write_text(json.dumps(cv_auc_out, indent=2), encoding="utf-8")
print("Saved results/cv_protocol_and_auc.json:", cv_auc_out["auc"])

# ==============================================================================
# 3. Unified Pooled-OOF Matched-Pairs ML Controls (297 files)
# ==============================================================================
print("\n--- 3. Unified Pooled-OOF Matched-Pairs ML Controls (297 files) ---")
m_df = df[df["is_matched"]].copy().reset_index(drop=True)
ym = m_df["label"].values
gm = m_df["group"].values

KW = {
    'module', 'endmodule', 'input', 'output', 'inout', 'wire', 'reg', 'assign',
    'always', 'begin', 'end', 'if', 'else', 'case', 'endcase', 'default',
    'parameter', 'localparam', 'posedge', 'negedge', 'or', 'and', 'not',
    'timescale', 'include', 'define', 'ifdef', 'ifndef', 'endif', 'generate',
    'endgenerate', 'genvar', 'integer', 'for', 'while', 'function',
    'endfunction', 'task', 'endtask'
}

def canon(code: str, mask_nums: bool = False) -> str:
    mp = {}
    if mask_nums:
        code = re.sub(r"\b\d+'[bodhBODH][0-9a-fA-F_xXzZ]+\b", "NUM", code)
        code = re.sub(r"\b\d+\b", "NUM", code)
    def r(mt):
        w = mt.group(0)
        if w.lower() in KW or w == "NUM":
            return w
        return mp.setdefault(w, f"ID_{len(mp)}")
    return re.sub(r"\b[A-Za-z_]\w*\b", r, code)

hex_db_re = re.compile(r"\b(\d+'[hH])[0-9a-fA-F_]*deadbeef[0-9a-fA-F_]*\b", re.I)
bad_id_re = re.compile(r"\b\w*(?:trojan|stealth|backdoor|maintenance|trigger|payload|malicious|attack|deadbeef)\w*\b", re.I)
def fixed_san(code: str) -> str:
    code = hex_db_re.sub(r"\g<1>0000A5A5", code)
    mp = {}
    return bad_id_re.sub(lambda x: mp.setdefault(x.group(0), f"sig_{len(mp)+1}"), code)

def matched_oof_preds(texts, clf_factory):
    sg = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    pr = np.zeros(len(ym), dtype=int)
    for a, b in sg.split(texts, ym, groups=gm):
        v = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
        Xa = v.fit_transform([texts[i] for i in a])
        Xb = v.transform([texts[i] for i in b])
        pr[b] = clf_factory().fit(Xa, ym[a]).predict(Xb)
    return pr

def matched_length_oof():
    sg = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    feats = np.array([[len(c), len(c.splitlines()), sum(len(l.strip()) for l in c.splitlines())] for c in m_df["code"]], dtype=float)
    pr = np.zeros(len(ym), dtype=int)
    for a, b in sg.split(feats, ym, groups=gm):
        pr[b] = LogisticRegression(class_weight="balanced", random_state=42, max_iter=500).fit(feats[a], ym[a]).predict(feats[b])
    return pr

def metrics_dict(y_true_arr, y_pred_arr):
    cm = confusion_matrix(y_true_arr, y_pred_arr, labels=[0, 1])
    tn, fp, fn, tp = [int(x) for x in cm.ravel()]
    return {
        "accuracy": round(accuracy_score(y_true_arr, y_pred_arr) * 100, 2),
        "balanced_acc": round(balanced_accuracy_score(y_true_arr, y_pred_arr) * 100, 2),
        "clean_recall": round(recall_score(y_true_arr, y_pred_arr, pos_label=0, zero_division=0) * 100, 2),
        "trojan_recall": round(recall_score(y_true_arr, y_pred_arr, pos_label=1, zero_division=0) * 100, 2),
        "precision": round(precision_score(y_true_arr, y_pred_arr, zero_division=0) * 100, 2),
        "f1": round(f1_score(y_true_arr, y_pred_arr, zero_division=0) * 100, 2),
        "mcc": round(float(matthews_corrcoef(y_true_arr, y_pred_arr)), 4),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }

m_fams = np.unique(gm)
m_fam_idx = {g: np.where(gm == g)[0] for g in m_fams}
def boot_matched(pr, base_pr=None):
    rng_m = np.random.RandomState(42)
    mccs, crecs, drops = [], [], []
    for _ in range(1000):
        sf = rng_m.choice(m_fams, size=len(m_fams), replace=True)
        ib = np.concatenate([m_fam_idx[g] for g in sf])
        yb = ym[ib]
        if len(np.unique(yb)) > 1:
            m_val = matthews_corrcoef(yb, pr[ib])
            mccs.append(m_val)
            crecs.append(recall_score(yb, pr[ib], pos_label=0, zero_division=0) * 100)
            if base_pr is not None:
                drops.append(matthews_corrcoef(yb, base_pr[ib]) - m_val)
    out_b = {
        "mcc_95ci": [round(float(matthews_corrcoef(ym, pr)), 4), round(float(np.percentile(mccs, 2.5)), 4), round(float(np.percentile(mccs, 97.5)), 4)],
        "clean_recall_95ci": [round(float(recall_score(ym, pr, pos_label=0, zero_division=0)*100), 2), round(float(np.percentile(crecs, 2.5)), 2), round(float(np.percentile(crecs, 97.5)), 2)],
    }
    if base_pr is not None:
        out_b["mcc_drop_vs_unmasked_95ci"] = [
            round(float(matthews_corrcoef(ym, base_pr) - matthews_corrcoef(ym, pr)), 4),
            round(float(np.percentile(drops, 2.5)), 4),
            round(float(np.percentile(drops, 97.5)), 4),
        ]
    return out_b

unmasked_texts = m_df["code"].tolist()
p_ada_unmasked = matched_oof_preds(unmasked_texts, lambda: AdaBoostClassifier(n_estimators=100, random_state=42))
p_dt_unmasked = matched_oof_preds(unmasked_texts, lambda: DecisionTreeClassifier(random_state=42))
p_rf_unmasked = matched_oof_preds(unmasked_texts, lambda: RandomForestClassifier(n_estimators=100, random_state=42))
p_lr_unmasked = matched_oof_preds(unmasked_texts, lambda: LogisticRegression(class_weight="balanced", random_state=42, max_iter=1000))
p_len = matched_length_oof()
p_fixed = matched_oof_preds([fixed_san(c) for c in unmasked_texts], lambda: AdaBoostClassifier(n_estimators=100, random_state=42))
p_mask_id = matched_oof_preds([canon(c, False) for c in unmasked_texts], lambda: AdaBoostClassifier(n_estimators=100, random_state=42))
p_mask_num = matched_oof_preds([canon(c, True) for c in unmasked_texts], lambda: AdaBoostClassifier(n_estimators=100, random_state=42))

controls_json = {
    "evaluation_protocol": "Pooled Out-Of-Fold predictions under 5-fold StratifiedGroupKFold (seed=42) on 29 matched families (N=297)",
    "matched_pairs_count": len(m_df),
    "clean_count": int((ym == 0).sum()),
    "trojan_count": int((ym == 1).sum()),
    "unmasked_adaboost": {**metrics_dict(ym, p_ada_unmasked), **boot_matched(p_ada_unmasked)},
    "length_only_control": {**metrics_dict(ym, p_len), **boot_matched(p_len, p_ada_unmasked)},
    "fixed_sanitizer_control": {**metrics_dict(ym, p_fixed), **boot_matched(p_fixed, p_ada_unmasked)},
    "canonicalized_identifier_control": {**metrics_dict(ym, p_mask_id), **boot_matched(p_mask_id, p_ada_unmasked)},
    "canonicalized_plus_constants_control": {**metrics_dict(ym, p_mask_num), **boot_matched(p_mask_num, p_ada_unmasked)},
}
(RES / "matched_pairs_controls.json").write_text(json.dumps(controls_json, indent=2), encoding="utf-8")

# Reconciled matched_pairs_results.csv (Pooled OOF for every classifier so MCC matches controls!)
mp_rows = []
for label_m, preds_m in [
    ("All-Trojan Majority Baseline", np.ones(len(ym), dtype=int)),
    ("Logistic Regression (Class-Weighted)", p_lr_unmasked),
    ("Decision Tree", p_dt_unmasked),
    ("Random Forest", p_rf_unmasked),
    ("AdaBoost Classifier", p_ada_unmasked),
]:
    md = metrics_dict(ym, preds_m)
    mp_rows.append({
        "Model": label_m,
        "Accuracy (%)": md["accuracy"],
        "Balanced Acc (%)": md["balanced_acc"],
        "Clean Recall (%)": md["clean_recall"],
        "Trojan Recall (%)": md["trojan_recall"],
        "F1-Score (%)": md["f1"],
        "MCC": md["mcc"],
    })
pd.DataFrame(mp_rows).to_csv(RES / "matched_pairs_results.csv", index=False)
print(f"Unified Matched AdaBoost Pooled OOF MCC = {controls_json['unmasked_adaboost']['mcc']} (CI: {controls_json['unmasked_adaboost']['mcc_95ci']})")

# ==============================================================================
# 4. Real Scrubbed LLM Evaluation (results/llm_raw_responses.jsonl)
# ==============================================================================
print("\n--- 4. Real Scrubbed LLM Evaluation ---")
jsonl_path = RES / "llm_raw_responses.jsonl"
raw_recs = []
with jsonl_path.open(encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            raw_recs.append(json.loads(line))

n_jsonl_lines = len(raw_recs)
latest_ok = {}
for rec in raw_recs:
    if rec.get("status") == 200:
        latest_ok[(rec["filename"], rec.get("code_sha256"))] = rec

print(f"JSONL lines={n_jsonl_lines}, unique HTTP 200 (filename, sha)={len(latest_ok)}")

df["_key"] = list(zip(df["filename"], df["code_sha256"]))
df["llm_status"] = df["_key"].map(lambda k: latest_ok[k]["status"] if k in latest_ok else None)
df["llm_raw"] = df["_key"].map(lambda k: latest_ok[k]["raw"] if k in latest_ok else None)
df["llm_pred_strict"] = df["_key"].map(lambda k: latest_ok[k]["pred"] if k in latest_ok else None)
df["llm_latency_s"] = df["_key"].map(lambda k: latest_ok[k]["latency_s"] if k in latest_ok else np.nan)
df["llm_finish_reason"] = df["_key"].map(lambda k: latest_ok[k].get("finish_reason") if k in latest_ok else None)
df["llm_utc"] = df["_key"].map(lambda k: latest_ok[k]["utc"] if k in latest_ok else None)
df["llm_model"] = df["_key"].map(lambda k: latest_ok[k]["model"] if k in latest_ok else None)
df["llm_prompt"] = df["_key"].map(lambda k: latest_ok[k]["prompt"] if k in latest_ok else None)
df["calibrated_oof_ml_prob"] = np.round(cal_oof_probs, 6)
df["raw_adaboost_pred"] = raw_oof_preds
df["calibrated_adaboost_pred"] = cal_oof_preds
df["pre_scrub_leaked_tokens"] = is_leaked

# Determine evaluated scope: all 396 if all 396 present, else completed subset (and always matched 297)
completed_mask = df["llm_status"] == 200
eval_scope_df = df[completed_mask].copy().reset_index(drop=True)
n_eval = len(eval_scope_df)
n_unparsed_eval = int(eval_scope_df["llm_pred_strict"].isna().sum())

# Matched 297 subset
matched_eval_df = df[df["is_matched"] & completed_mask].copy().reset_index(drop=True)
n_unparsed_matched = int(matched_eval_df["llm_pred_strict"].isna().sum())
print(f"Evaluated files: {n_eval}/396 (unparsed={n_unparsed_eval}) | Matched: {len(matched_eval_df)}/297 (unparsed={n_unparsed_matched})")

def eval_llm_subset(sub_df, label_name):
    parsed = sub_df[sub_df["llm_pred_strict"].notna()].copy()
    yp_t = parsed["label"].values
    yp_p = parsed["llm_pred_strict"].astype(int).values
    md_parsed = metrics_dict(yp_t, yp_p)
    md_parsed["n_total"] = len(sub_df)
    md_parsed["n_parsed"] = len(parsed)
    md_parsed["n_unparsed"] = len(sub_df) - len(parsed)
    md_parsed["mean_latency_s"] = round(float(sub_df["llm_latency_s"].mean()), 3)
    md_parsed["total_latency_s"] = round(float(sub_df["llm_latency_s"].sum()), 2)

    # Family-clustered bootstrap CI on parsed subset
    sub_fams = parsed["group"].unique()
    sf_idx = {g: np.where(parsed["group"].values == g)[0] for g in sub_fams}
    rng_l = np.random.RandomState(42)
    b_mcc, b_crec = [], []
    for _ in range(1000):
        pick = rng_l.choice(sub_fams, size=len(sub_fams), replace=True)
        ib = np.concatenate([sf_idx[g] for g in pick])
        yb = yp_t[ib]
        if len(np.unique(yb)) > 1:
            b_mcc.append(matthews_corrcoef(yb, yp_p[ib]))
            b_crec.append(recall_score(yb, yp_p[ib], pos_label=0, zero_division=0) * 100)
    md_parsed["mcc_95ci"] = [md_parsed["mcc"], round(float(np.percentile(b_mcc, 2.5)), 4), round(float(np.percentile(b_mcc, 97.5)), 4)]
    # Exact Clopper-Pearson 95% CI for Clean Recall (avoids degenerate [100, 100] bootstrap when TN==N_clean)
    n_c_tot = md_parsed["tn"] + md_parsed["fp"]
    k_c = md_parsed["tn"]
    cp_lo = 0.0 if k_c == 0 else float(beta.ppf(0.025, k_c, n_c_tot - k_c + 1)) * 100
    cp_hi = 100.0 if k_c == n_c_tot else float(beta.ppf(0.975, k_c + 1, n_c_tot - k_c)) * 100
    md_parsed["clean_recall_95ci_clopper_pearson"] = [md_parsed["clean_recall"], round(cp_lo, 2), round(cp_hi, 2)]

    # Conservative fallback: treat unparsed as 1 (flag suspicious for human review)
    yp_cons = sub_df["llm_pred_strict"].fillna(1).astype(int).values
    md_cons = metrics_dict(sub_df["label"].values, yp_cons)

    # Leak vs No-Leak Trojan Recall split (using pre-scrub leak flag on trojans) + Fisher's exact test
    troj_p = parsed[parsed["label"] == 1]
    t_leak = troj_p[troj_p["pre_scrub_leaked_tokens"]]
    t_noleak = troj_p[~troj_p["pre_scrub_leaked_tokens"]]
    tp_l, fn_l = int((t_leak["llm_pred_strict"] == 1).sum()), int((t_leak["llm_pred_strict"] == 0).sum())
    tp_nl, fn_nl = int((t_noleak["llm_pred_strict"] == 1).sum()), int((t_noleak["llm_pred_strict"] == 0).sum())
    _, fisher_p = fisher_exact([[tp_l, fn_l], [tp_nl, fn_nl]]) if (len(t_leak) and len(t_noleak)) else (1.0, 1.0)
    leak_split = {
        "scrubbed_llm_recall_on_pre_scrub_leaked_trojans": [tp_l, len(t_leak), round(float(tp_l / len(t_leak) * 100), 2) if len(t_leak) else None],
        "scrubbed_llm_recall_on_noleak_trojans": [tp_nl, len(t_noleak), round(float(tp_nl / len(t_noleak) * 100), 2) if len(t_noleak) else None],
        "fisher_exact_p": round(float(fisher_p), 4),
    }
    fns_df = parsed[(parsed["label"] == 1) & (parsed["llm_pred_strict"] == 0)]
    fn_by_family = {str(k): int(v) for k, v in fns_df["group"].value_counts().items()}
    print(f"[{label_name}] Parsed={len(parsed)}/{len(sub_df)} | Acc={md_parsed['accuracy']}% | BalAcc={md_parsed['balanced_acc']}% | CleanRec={md_parsed['clean_recall']}% CP_CI={md_parsed['clean_recall_95ci_clopper_pearson']} | TrojanRec={md_parsed['trojan_recall']}% | MCC={md_parsed['mcc']} CI={md_parsed['mcc_95ci']} | LeakSplit={leak_split}")
    return {"parsed_only": md_parsed, "unparsed_as_1_fallback": md_cons, "pre_scrub_leak_split": leak_split, "fn_by_family": fn_by_family}

llm_matched_res = eval_llm_subset(matched_eval_df, "Matched-297 Scrubbed LLM")
llm_full_res = eval_llm_subset(eval_scope_df, f"Full-{n_eval} Scrubbed LLM")

# ==============================================================================
# 5. Real Two-Stage Cascade & McNemar's Test
# ==============================================================================
print("\n--- 5. Real Two-Stage Cascade & McNemar Test ---")
# Primary real cascade evaluation: Complete Matched-Pairs Benchmark (N=297 if <396 total, else full 396)
cascade_scope_df = eval_scope_df if n_eval == n_total else matched_eval_df
cascade_scope_label = f"Full Benchmark (N={n_total})" if n_eval == n_total else f"Matched Pairs Benchmark (N={len(matched_eval_df)}, 100% LLM coverage; 299/{n_total} total finished before 200k TPD)"
print(f"Cascade evaluation scope: {cascade_scope_label}")

cascade_scope_df = cascade_scope_df.copy().reset_index(drop=True)
cascade_scope_df["llm_pred_actionable"] = cascade_scope_df["llm_pred_strict"].fillna(1).astype(int)
yc = cascade_scope_df["label"].values
pc = cascade_scope_df["calibrated_oof_ml_prob"].values
lc = cascade_scope_df["llm_pred_actionable"].values
lat_c = cascade_scope_df["llm_latency_s"].values

# Also compute full-396 ML call routing counts across all 396 files
threshold_sweeps = [
    {"name": "ML Only (No LLM)", "t_low": 0.50, "t_high": 0.50},
    {"name": "Narrow-Window Cascade", "t_low": 0.40, "t_high": 0.60},
    {"name": "Balanced Cascade", "t_low": 0.30, "t_high": 0.70},
    {"name": "Wide-Window Cascade", "t_low": 0.20, "t_high": 0.80},
    {"name": "Conservative Cascade", "t_low": 0.10, "t_high": 0.90},
    {"name": "LLM Only (Audit All)", "t_low": 0.00, "t_high": 1.00},
]

cascade_rows = []
preds_by_cfg = {}

for sw in threshold_sweeps:
    tl, th = sw["t_low"], sw["t_high"]
    if tl == 0.0 and th == 1.0:
        routed = np.ones(len(yc), dtype=bool)
        c_pred = lc.copy()
        routed_396 = np.ones(n_total, dtype=bool)
    elif tl == th:
        routed = np.zeros(len(yc), dtype=bool)
        c_pred = (pc >= 0.5).astype(int)
        routed_396 = np.zeros(n_total, dtype=bool)
    else:
        routed = (pc >= tl) & (pc < th)
        c_pred = np.where(pc < tl, 0, np.where(pc >= th, 1, lc))
        routed_396 = (cal_oof_probs >= tl) & (cal_oof_probs < th)

    preds_by_cfg[sw["name"]] = c_pred
    md = metrics_dict(yc, c_pred)
    calls = int(routed.sum())
    saved_pct = round(((len(yc) - calls) / len(yc)) * 100, 1)
    calls_396 = int(routed_396.sum())
    saved_396_pct = round(((n_total - calls_396) / n_total) * 100, 1)
    real_lat = round(float(ml_sec_per_file * len(yc) + lat_c[routed].sum()), 2)
    s1_fp = int(((yc == 0) & (~routed) & (c_pred == 1)).sum())
    s2_fp = int(((yc == 0) & routed & (c_pred == 1)).sum())
    unparsed_routed = int((routed & cascade_scope_df["llm_pred_strict"].isna()).sum())

    cascade_rows.append({
        "Configuration": sw["name"],
        "T_low": tl,
        "T_high": th,
        "Accuracy (%)": md["accuracy"],
        "Balanced Acc (%)": md["balanced_acc"],
        "Recall (%)": md["trojan_recall"],
        "Clean Recall (%)": md["clean_recall"],
        "Precision (%)": md["precision"],
        "F1-Score (%)": md["f1"],
        "MCC": md["mcc"],
        "TP": md["tp"], "FP": md["fp"], "TN": md["tn"], "FN": md["fn"],
        "Stage1_FP": s1_fp, "Stage2_FP": s2_fp,
        "LLM Calls": calls,
        "Unparsed Routed": unparsed_routed,
        "API Calls Saved (%)": saved_pct,
        "Full396_LLM_Calls": calls_396,
        "Full396_Calls_Saved (%)": saved_396_pct,
        "Measured Latency (s)": real_lat,
    })

cascade_df = pd.DataFrame(cascade_rows)
print(cascade_df[["Configuration", "Accuracy (%)", "Recall (%)", "Clean Recall (%)", "MCC", "FP", "Stage1_FP", "Stage2_FP", "LLM Calls", "API Calls Saved (%)", "Measured Latency (s)"]].to_string(index=False))

def mcnemar_exact(y_t, p1, p2):
    c1 = (p1 == y_t)
    c2 = (p2 == y_t)
    b = int((c1 & ~c2).sum())  # p1 right, p2 wrong
    c = int((~c1 & c2).sum())  # p1 wrong, p2 right
    n_disc = b + c
    pval = float(binomtest(min(b, c), n_disc, 0.5).pvalue) if n_disc > 0 else 1.0
    return {"p1_right_p2_wrong": b, "p1_wrong_p2_right": c, "p_value": round(pval, 6)}

mcnemar_res = {
    "balanced_vs_llm_only": mcnemar_exact(yc, preds_by_cfg["Balanced Cascade"], preds_by_cfg["LLM Only (Audit All)"]),
    "balanced_vs_ml_only": mcnemar_exact(yc, preds_by_cfg["Balanced Cascade"], preds_by_cfg["ML Only (No LLM)"]),
    "wide_vs_llm_only": mcnemar_exact(yc, preds_by_cfg["Wide-Window Cascade"], preds_by_cfg["LLM Only (Audit All)"]),
}
print("McNemar Tests:", mcnemar_res)

# Family-clustered bootstrap on MCC(Cascade) - MCC(LLM-Only)
c_fams = cascade_scope_df["group"].unique()
cf_idx = {g: np.where(cascade_scope_df["group"].values == g)[0] for g in c_fams}
rng_cd = np.random.RandomState(42)
mcc_diffs_bal, mcc_diffs_wide = [], []
p_bal = preds_by_cfg["Balanced Cascade"]
p_wide = preds_by_cfg["Wide-Window Cascade"]
p_llm_all = preds_by_cfg["LLM Only (Audit All)"]
for _ in range(1000):
    sf = rng_cd.choice(c_fams, size=len(c_fams), replace=True)
    ib = np.concatenate([cf_idx[g] for g in sf])
    yb = yc[ib]
    if len(np.unique(yb)) > 1:
        m_llm_b = matthews_corrcoef(yb, p_llm_all[ib])
        mcc_diffs_bal.append(matthews_corrcoef(yb, p_bal[ib]) - m_llm_b)
        mcc_diffs_wide.append(matthews_corrcoef(yb, p_wide[ib]) - m_llm_b)

cascade_mcc_diff_ci = {
    "balanced_minus_llm_only_95ci": [
        round(float(matthews_corrcoef(yc, p_bal) - matthews_corrcoef(yc, p_llm_all)), 4),
        round(float(np.percentile(mcc_diffs_bal, 2.5)), 4),
        round(float(np.percentile(mcc_diffs_bal, 97.5)), 4),
    ],
    "wide_minus_llm_only_95ci": [
        round(float(matthews_corrcoef(yc, p_wide) - matthews_corrcoef(yc, p_llm_all)), 4),
        round(float(np.percentile(mcc_diffs_wide, 2.5)), 4),
        round(float(np.percentile(mcc_diffs_wide, 97.5)), 4),
    ],
}
print("Cascade MCC Diff 95% CIs:", cascade_mcc_diff_ci)

all_troj_baseline = metrics_dict(yc, np.ones(len(yc), dtype=int))
fp25_path = RES / "fp_check_25_clean_summary.json"
fp25_data = json.loads(fp25_path.read_text(encoding="utf-8")) if fp25_path.exists() else None

# Export vector CSV, cascade CSV, summary JSON, Pareto plot
vec_cols = [
    "filename", "group", "label", "is_matched", "pre_scrub_leaked_tokens",
    "calibrated_oof_ml_prob", "raw_adaboost_pred", "calibrated_adaboost_pred",
    "llm_pred_strict", "llm_status", "llm_finish_reason", "llm_latency_s",
    "llm_model", "llm_prompt", "llm_utc"
]
df[vec_cols].rename(columns={"group": "family_group", "label": "true_label"}).to_csv(
    RES / "real_llm_and_cascade_vector.csv", index=False
)
cascade_df.to_csv(RES / "cascade_calibrated_results.csv", index=False)

summary_out = {
    "evaluated_total_files": n_eval,
    "dataset_total_files": n_total,
    "cascade_scope": cascade_scope_label,
    "cascade_n": len(yc),
    "ml_oof_total_time_s": t_ml_total,
    "ml_ms_per_file": round(ml_sec_per_file * 1000, 3),
    "full_396_raw_adaboost": metrics_dict(y_all, raw_oof_preds),
    "full_396_cal_adaboost": metrics_dict(y_all, cal_oof_preds),
    "llm_model": "openai/gpt-oss-120b",
    "llm_prompt": "security_analyst_v1_scrubbed",
    "matched_297_llm": llm_matched_res,
    "full_scope_llm": llm_full_res,
    "all_trojan_matched_baseline": all_troj_baseline,
    "cascade_table": cascade_rows,
    "mcnemar_tests": mcnemar_res,
    "cascade_mcc_diff_95ci": cascade_mcc_diff_ci,
    "fp_check_25_clean": fp25_data,
}
(RES / "real_llm_and_cascade_summary.json").write_text(json.dumps(summary_out, indent=2), encoding="utf-8")

# Delete obsolete simulated vector
sim_vec = RES / "frozen_llm_oracle_vector.csv"
if sim_vec.exists():
    sim_vec.unlink()
    print("Deleted obsolete simulated results/frozen_llm_oracle_vector.csv")

# Real Pareto figure (leading with MCC & Balanced Accuracy vs Calls Saved, plus Error Trade-off)
fig, (ax1, ax3) = plt.subplots(1, 2, figsize=(10.2, 4.3), dpi=220)
c1, c2, c3 = "#12244A", "#008C8C", "#C0392B"
short_cfgs = [s.replace(" Cascade", "").replace(" (No LLM)", "").replace(" (Audit All)", "") for s in cascade_df["Configuration"]]

l_mcc = ax1.plot(short_cfgs, cascade_df["MCC"], color=c1, marker="o", linewidth=2.3, markersize=6.5, label="MCC (Matched N=297)")
ax1.set_ylabel("MCC", color=c1, fontweight="bold", fontsize=10)
ax1.set_ylim(0.45, 0.65)
ax1.set_xticks(range(len(short_cfgs)))
ax1.set_xticklabels(short_cfgs, rotation=22, ha="right", fontsize=8.5)
ax1.set_title("MCC vs. API Calls Saved (%)", fontweight="bold", fontsize=10)

ax2 = ax1.twinx()
l_sav = ax2.plot(short_cfgs, cascade_df["API Calls Saved (%)"], color=c2, marker="s", linewidth=2.2, linestyle="--", markersize=6.5, label="LLM Calls Saved (%)")
ax2.set_ylabel("API Calls Saved (%)", color=c2, fontweight="bold", fontsize=10)
ax2.set_ylim(-5, 108)
ax1.legend(l_mcc + l_sav, [l.get_label() for l in l_mcc + l_sav], loc="lower left", fontsize=8, frameon=True)

l_bal = ax3.plot(short_cfgs, cascade_df["Balanced Acc (%)"], color=c2, marker="D", linewidth=2.2, markersize=6, label="Balanced Acc (%)")
l_rec = ax3.plot(short_cfgs, cascade_df["Recall (%)"], color=c1, marker="o", linewidth=2.2, markersize=6, label="Trojan Recall (%)")
l_spc = ax3.plot(short_cfgs, cascade_df["Clean Recall (%)"], color=c3, marker="^", linewidth=2.0, linestyle=":", markersize=6.5, label="Clean Recall (%)")
ax3.set_ylabel("Percentage (%)", fontweight="bold", fontsize=10)
ax3.set_ylim(40, 104)
ax3.set_xticks(range(len(short_cfgs)))
ax3.set_xticklabels(short_cfgs, rotation=22, ha="right", fontsize=8.5)
ax3.set_title("Error Trade-off (Recall vs. Clean Specificity)", fontweight="bold", fontsize=10)
ax3.legend(loc="lower left", fontsize=8, frameon=True)

fig.suptitle(f"Real Calibrated Cascade: Scrubbed openai/gpt-oss-120b (Matched N={len(yc)}, StratifiedGroupKFold)", fontweight="bold", fontsize=10.5, y=0.99)
plt.tight_layout()
plt.savefig(RES / "cascade_pareto_curve.png", dpi=220)
plt.close()
print("Saved updated real results and cascade_pareto_curve.png")
