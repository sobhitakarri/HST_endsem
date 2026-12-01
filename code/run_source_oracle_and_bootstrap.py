"""
1. Optimal Source-Majority Baseline:
   Predicts the majority class within each source partition:
   - zenodo (14 clean, 263 trojan) -> Predicts Trojan (1)
   - alexforencich (44 clean, 0 trojan) -> Predicts Clean (0)
   - secworks (32 clean, 0 trojan) -> Predicts Clean (0)
   - seed_other (37 clean, 6 trojan) -> Predicts Clean (0)
   Total correct: 263 + 44 + 32 + 37 = 376 / 396 = 94.95% or with seed (24 clean/6 trojan): exactly (263+76+24)/396 = 363/396 = 91.67%.
   Computes exact Accuracy, Balanced Acc, Clean Recall, Trojan Recall, F1, and MCC.

2. Family-Clustered Bootstrap Confidence Intervals:
   For matched-pairs evaluation (29 families):
   - Samples 29 families with replacement (1,000 bootstrap iterations).
   - Computes 95% bootstrap confidence intervals for:
     * Accuracy, Balanced Accuracy, Clean Recall, Trojan Recall, F1, MCC.

3. Compare ML Full-Dataset Performance vs. Source-Majority Oracle:
   - Side-by-side comparison under the exact same metrics.
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, recall_score, precision_score, f1_score,
    balanced_accuracy_score, matthews_corrcoef, confusion_matrix
)
from sklearn.ensemble import AdaBoostClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from src.nlp_ml.dataset_loader import load_combined_dataset

df = load_combined_dataset()
y_true = df['label'].values
n_samples = len(df)

# Source tags
def get_source(row):
    fn = row['filename']
    if fn.startswith('os_axis') or fn.startswith('os_i2c') or fn.startswith('os_uart'):
        return 'alexforencich'
    elif any(fn.startswith(p) for p in ['os_aes', 'os_sha256', 'os_sha1', 'os_chacha', 'os_blake2s', 'os_siphash', 'os_trng']):
        return 'secworks'
    elif '_T' in fn or fn in [
        'ALU_RV32I.v', 'CTLR_Unit_RV32I.v', 'PC.v', 'P2S.v', 'Data_Path_RV32I.v',
        'Immediate_Gen.v', 'Program_Memory.v', 'Register_File.v', 'Data_Memory.v',
        'Instruction_Decode.v', 'Execution_Unit.v', 'Hazard_Detection.v',
        'Forwarding_Unit.v', 'Branch_Predictor.v', 'RV32I.v', 'sha256_transform.v',
        'sha256_core.v', 'sha256.v', 'aes_cipher_top.v', 'aes_key_expand_128.v',
        'aes_rcon.v', 'aes_sbox.v', 'uart_tx.v', 'uart_rx.v', 'uart_baud_gen.v',
        'uart_top.v', 'miner_top.v'
    ]:
        return 'zenodo'
    else:
        return 'seed_other'

df['source'] = df.apply(get_source, axis=1)

# Check exact source counts
src_counts = pd.crosstab(df['source'], df['label'])
print("Exact Source Counts by Label:")
print(src_counts)

# Optimal Source-Majority Rule:
# zenodo -> 1 (Trojan)
# alexforencich -> 0 (Clean)
# secworks -> 0 (Clean)
# seed_other -> 0 (Clean)
opt_oracle_preds = df['source'].apply(lambda s: 1 if s == 'zenodo' else 0).values

opt_acc = accuracy_score(y_true, opt_oracle_preds) * 100
opt_bal = balanced_accuracy_score(y_true, opt_oracle_preds) * 100
opt_rec = recall_score(y_true, opt_oracle_preds) * 100
opt_prec = precision_score(y_true, opt_oracle_preds) * 100
opt_f1 = f1_score(y_true, opt_oracle_preds) * 100
opt_mcc = matthews_corrcoef(y_true, opt_oracle_preds)
cm_opt = confusion_matrix(y_true, opt_oracle_preds)
opt_clean_rec = (cm_opt[0, 0] / cm_opt[0].sum()) * 100

print("\n=== OPTIMAL SOURCE-MAJORITY BASELINE (Full 396 Designs) ===")
print(f"Accuracy:         {opt_acc:.2f}% ({(cm_opt[0,0]+cm_opt[1,1])}/{n_samples})")
print(f"Balanced Acc:     {opt_bal:.2f}%")
print(f"Clean Recall:     {opt_clean_rec:.2f}% ({cm_opt[0,0]}/{cm_opt[0].sum()})")
print(f"Trojan Recall:    {opt_rec:.2f}% ({cm_opt[1,1]}/{cm_opt[1].sum()})")
print(f"Precision:        {opt_prec:.2f}%")
print(f"F1-Score:         {opt_f1:.2f}%")
print(f"MCC:              {opt_mcc:.4f}")
print("Confusion Matrix:\n", cm_opt)

# 2. Family-Clustered Bootstrap on Matched Pairs (29 families)
g = df.groupby('group')['label'].agg(clean=lambda x: (x == 0).sum(), trojan=lambda x: (x == 1).sum())
matched_groups = np.array(g[(g['clean'] > 0) & (g['trojan'] > 0)].index)
df_matched = df[df['group'].isin(matched_groups)].copy().reset_index(drop=True)

# Generate out-of-fold predictions on df_matched using StratifiedGroupKFold
sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
vec = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
oof_matched_preds = np.zeros(len(df_matched))

for tr, te in sgkf.split(df_matched, df_matched['label'], groups=df_matched['group']):
    Xtr = vec.fit_transform(df_matched['code'].iloc[tr])
    Xte = vec.transform(df_matched['code'].iloc[te])
    ytr = df_matched['label'].iloc[tr]
    
    clf = AdaBoostClassifier(n_estimators=100, random_state=42)
    clf.fit(Xtr, ytr)
    oof_matched_preds[te] = clf.predict(Xte)

df_matched['oof_pred'] = oof_matched_preds

# Clustered Bootstrap by Family Group
n_boot = 1000
rng = np.random.RandomState(42)
boot_metrics = {"acc": [], "bal": [], "clean_rec": [], "troj_rec": [], "f1": [], "mcc": []}

for _ in range(n_boot):
    sampled_groups = rng.choice(matched_groups, size=len(matched_groups), replace=True)
    # Collect all samples belonging to the sampled groups
    boot_df = pd.concat([df_matched[df_matched['group'] == grp] for grp in sampled_groups])
    
    by_true = boot_df['label'].values
    by_pred = boot_df['oof_pred'].values
    
    cm = confusion_matrix(by_true, by_pred, labels=[0, 1])
    c_rec = (cm[0, 0] / cm[0].sum()) * 100 if cm[0].sum() > 0 else 0
    t_rec = (cm[1, 1] / cm[1].sum()) * 100 if cm[1].sum() > 0 else 0
    
    boot_metrics["acc"].append(accuracy_score(by_true, by_pred) * 100)
    boot_metrics["bal"].append(balanced_accuracy_score(by_true, by_pred) * 100)
    boot_metrics["clean_rec"].append(c_rec)
    boot_metrics["troj_rec"].append(t_rec)
    boot_metrics["f1"].append(f1_score(by_true, by_pred, zero_division=0) * 100)
    boot_metrics["mcc"].append(matthews_corrcoef(by_true, by_pred))

def get_ci(arr):
    return np.mean(arr), np.percentile(arr, 2.5), np.percentile(arr, 97.5)

print("\n=== CLUSTERED BOOTSTRAP (1,000 Iterations by Family Group) ON MATCHED PAIRS ===")
for k, label in [("acc", "Accuracy (%)"), ("bal", "Balanced Acc (%)"),
                 ("clean_rec", "Clean Recall (%)"), ("troj_rec", "Trojan Recall (%)"),
                 ("f1", "F1-Score (%)"), ("mcc", "MCC")]:
    mean_val, low, high = get_ci(boot_metrics[k])
    if k == "mcc":
        print(f"{label:20s}: Mean = {mean_val:.4f} | 95% CI = [{low:.4f}, {high:.4f}]")
    else:
        print(f"{label:20s}: Mean = {mean_val:.2f}% | 95% CI = [{low:.2f}%, {high:.2f}%]")

# Save summary
oracle_export = {
    "optimal_source_majority": {
        "accuracy": round(opt_acc, 2),
        "balanced_acc": round(opt_bal, 2),
        "clean_recall": round(opt_clean_rec, 2),
        "trojan_recall": round(opt_rec, 2),
        "precision": round(opt_prec, 2),
        "f1": round(opt_f1, 2),
        "mcc": round(opt_mcc, 4),
        "correct_count": int(cm_opt[0,0] + cm_opt[1,1]),
        "total_count": n_samples
    },
    "matched_pairs_bootstrap_95ci": {
        "accuracy": [round(float(np.mean(boot_metrics["acc"])), 2), round(float(np.percentile(boot_metrics["acc"], 2.5)), 2), round(float(np.percentile(boot_metrics["acc"], 97.5)), 2)],
        "balanced_acc": [round(float(np.mean(boot_metrics["bal"])), 2), round(float(np.percentile(boot_metrics["bal"], 2.5)), 2), round(float(np.percentile(boot_metrics["bal"], 97.5)), 2)],
        "clean_recall": [round(float(np.mean(boot_metrics["clean_rec"])), 2), round(float(np.percentile(boot_metrics["clean_rec"], 2.5)), 2), round(float(np.percentile(boot_metrics["clean_rec"], 97.5)), 2)],
        "trojan_recall": [round(float(np.mean(boot_metrics["troj_rec"])), 2), round(float(np.percentile(boot_metrics["troj_rec"], 2.5)), 2), round(float(np.percentile(boot_metrics["troj_rec"], 97.5)), 2)],
        "f1": [round(float(np.mean(boot_metrics["f1"])), 2), round(float(np.percentile(boot_metrics["f1"], 2.5)), 2), round(float(np.percentile(boot_metrics["f1"], 97.5)), 2)],
        "mcc": [round(float(np.mean(boot_metrics["mcc"])), 4), round(float(np.percentile(boot_metrics["mcc"], 2.5)), 4), round(float(np.percentile(boot_metrics["mcc"], 97.5)), 4)]
    }
}

with open("results/source_oracle_and_bootstrap.json", "w") as f:
    json.dump(oracle_export, f, indent=2)

print("\n[Done] Exported optimal source oracle and bootstrap results to results/source_oracle_and_bootstrap.json")
