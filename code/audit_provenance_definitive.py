"""
Rigorous Provenance Audit:
1. Examine raw folder paths for every file in the dataset:
   - data/raw/zenodo (and subfolders)
   - data/raw/golden
   - data/raw/trojans
   Print exact counts and resolve why 13 clean files appeared in golden vs zenodo.
2. Generate the definitive source x label crosstab directly from file system origin.
3. Compute the exact Source-Majority baseline and the full-dataset AdaBoost MCC under StratifiedGroupKFold.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (
    accuracy_score, recall_score, precision_score, f1_score,
    balanced_accuracy_score, matthews_corrcoef, confusion_matrix
)
from src.nlp_ml.dataset_loader import (
    load_combined_dataset, load_zenodo_dataset, load_and_preprocess_dataset
)

# 1. Inspect direct loader components
df_z = load_zenodo_dataset("data/raw/zenodo")
df_g = load_and_preprocess_dataset("data/raw/golden", "data/raw/trojans")
df_comb = load_combined_dataset()

print("=== RAW LOADER PROVENANCE COUNTS ===")
print(f"Zenodo loader total: {len(df_z)} (Clean: {(df_z['label']==0).sum()}, Trojan: {(df_z['label']==1).sum()})")
print(f"Golden/Trojans loader total: {len(df_g)} (Clean: {(df_g['label']==0).sum()}, Trojan: {(df_g['label']==1).sum()})")
print(f"Combined deduplicated: {len(df_comb)} (Clean: {(df_comb['label']==0).sum()}, Trojan: {(df_comb['label']==1).sum()})")

# Determine file system origin for each file in combined dataset
zenodo_paths = {f.name: str(f.relative_to(Path("data/raw"))) for f in Path("data/raw/zenodo").rglob("*.v")}
golden_paths = {f.name: str(f.relative_to(Path("data/raw"))) for f in Path("data/raw/golden").glob("*.v")}
trojan_paths = {f.name: str(f.relative_to(Path("data/raw"))) for f in Path("data/raw/trojans").glob("*.v")}

def determine_provenance(row):
    fn = row['filename']
    if fn in zenodo_paths:
        return 'zenodo'
    elif fn in golden_paths:
        if fn.startswith('os_axis') or fn.startswith('os_i2c') or fn.startswith('os_uart'):
            return 'alexforencich'
        elif any(fn.startswith(p) for p in ['os_aes', 'os_sha256', 'os_sha1', 'os_chacha', 'os_blake2s', 'os_siphash', 'os_trng']):
            return 'secworks'
        else:
            return 'seed_golden'
    elif fn in trojan_paths:
        return 'seed_trojan'
    else:
        return 'unknown'

df_comb['provenance'] = df_comb.apply(determine_provenance, axis=1)

print("\n=== DEFINITIVE PROVENANCE x LABEL CROSSTAB ===")
ct = pd.crosstab(df_comb['provenance'], df_comb['label'], margins=True)
print(ct)

# Check overlap: which clean files were in BOTH Zenodo and Golden?
overlap = set(df_z[df_z['label'] == 0]['filename']).intersection(set(df_g[df_g['label'] == 0]['filename']))
print(f"\nFiles present in BOTH Zenodo and Golden folders: {len(overlap)}")
print(sorted(list(overlap))[:10])

# Full Dataset Source-Majority Rule based strictly on provenance:
# zenodo -> Predict 1 (263 trojan vs 27 clean)
# alexforencich -> Predict 0 (44 clean vs 0 trojan)
# secworks -> Predict 0 (32 clean vs 0 trojan)
# seed_golden -> Predict 0 (24 clean vs 0 trojan)
# seed_trojan -> Predict 1 (6 trojan vs 0 clean)
def source_rule(p):
    if p in ('zenodo', 'seed_trojan'):
        return 1
    return 0

df_comb['source_rule_pred'] = df_comb['provenance'].apply(source_rule)
y_all = df_comb['label'].values
y_src = df_comb['source_rule_pred'].values

cm_src = confusion_matrix(y_all, y_src)
src_acc = accuracy_score(y_all, y_src) * 100
src_bal = balanced_accuracy_score(y_all, y_src) * 100
src_clean_rec = (cm_src[0, 0] / cm_src[0].sum()) * 100
src_troj_rec = (cm_src[1, 1] / cm_src[1].sum()) * 100
src_prec = precision_score(y_all, y_src) * 100
src_f1 = f1_score(y_all, y_src) * 100
src_mcc = matthews_corrcoef(y_all, y_src)

print("\n=== DEFINITIVE SOURCE-MAJORITY RULE ON FULL 396 BENCHMARK ===")
print(f"Correctly Classified: {cm_src[0,0] + cm_src[1,1]} / 396 ({src_acc:.2f}%)")
print(f"Accuracy:         {src_acc:.2f}%")
print(f"Balanced Acc:     {src_bal:.2f}%")
print(f"Clean Recall:     {src_clean_rec:.2f}% ({cm_src[0,0]}/{cm_src[0].sum()})")
print(f"Trojan Recall:    {src_troj_rec:.2f}% ({cm_src[1,1]}/{cm_src[1].sum()})")
print(f"Precision:        {src_prec:.2f}%")
print(f"F1-Score:         {src_f1:.2f}%")
print(f"MCC:              {src_mcc:.4f}")
print("Confusion Matrix:\n", cm_src)

# 2. Compute Full-Dataset AdaBoost MCC under 5-Fold StratifiedGroupKFold
sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
vec = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
oof_adaboost_preds = np.zeros(len(df_comb))

for tr, te in sgkf.split(df_comb, df_comb['label'], groups=df_comb['group']):
    Xtr = vec.fit_transform(df_comb['code'].iloc[tr])
    Xte = vec.transform(df_comb['code'].iloc[te])
    clf = AdaBoostClassifier(n_estimators=100, random_state=42)
    clf.fit(Xtr, df_comb['label'].iloc[tr])
    oof_adaboost_preds[te] = clf.predict(Xte)

ada_acc = accuracy_score(y_all, oof_adaboost_preds) * 100
ada_bal = balanced_accuracy_score(y_all, oof_adaboost_preds) * 100
ada_rec = recall_score(y_all, oof_adaboost_preds) * 100
cm_ada = confusion_matrix(y_all, oof_adaboost_preds)
ada_clean_rec = (cm_ada[0, 0] / cm_ada[0].sum()) * 100
ada_mcc = matthews_corrcoef(y_all, oof_adaboost_preds)

print("\n=== FULL-DATASET ADABOOST (Grouped-CV) PERFORMANCE ===")
print(f"Accuracy:         {ada_acc:.2f}% ({cm_ada[0,0]+cm_ada[1,1]}/396)")
print(f"Balanced Acc:     {ada_bal:.2f}%")
print(f"Clean Recall:     {ada_clean_rec:.2f}% ({cm_ada[0,0]}/{cm_ada[0].sum()})")
print(f"Trojan Recall:    {ada_rec:.2f}% ({cm_ada[1,1]}/{cm_ada[1].sum()})")
print(f"MCC:              {ada_mcc:.4f}")

# Export definitive provenance and source baseline summary
prov_summary = {
    "provenance_crosstab": ct.to_dict(),
    "overlap_files_count": len(overlap),
    "overlap_files_sample": sorted(list(overlap))[:10],
    "source_majority_baseline": {
        "accuracy": round(src_acc, 2),
        "balanced_acc": round(src_bal, 2),
        "clean_recall": round(src_clean_rec, 2),
        "trojan_recall": round(src_troj_rec, 2),
        "precision": round(src_prec, 2),
        "f1": round(src_f1, 2),
        "mcc": round(src_mcc, 4),
        "correct_count": int(cm_src[0,0] + cm_src[1,1]),
        "total_count": len(df_comb)
    },
    "full_dataset_adaboost_grouped_cv": {
        "accuracy": round(ada_acc, 2),
        "balanced_acc": round(ada_bal, 2),
        "clean_recall": round(ada_clean_rec, 2),
        "trojan_recall": round(ada_rec, 2),
        "mcc": round(ada_mcc, 4)
    }
}

Path("results").mkdir(exist_ok=True)
with open("results/definitive_provenance_and_oracle.json", "w") as f:
    json.dump(prov_summary, f, indent=2)

print("\n[Done] Exported results to results/definitive_provenance_and_oracle.json")
