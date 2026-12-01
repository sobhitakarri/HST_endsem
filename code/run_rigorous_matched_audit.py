"""
Rigorous Matched-Pairs Benchmark & Source-Oracle Control
1. Compute the exact Source-Oracle Baseline on the 396-design dataset:
   Predict 'trojan' for Zenodo + Seed, predict 'clean' for Forencich + Secworks.
   Calculate Accuracy, Balanced Accuracy, Precision, Recall, F1, MCC.
2. Controlled Matched-Pairs Benchmark (the 29 mixed families only, 297 designs):
   - All designs come from the same source (Zenodo)
   - Zero repo/source confound
   - Compare naive "All-Trojan" majority baseline vs. Random Forest, AdaBoost, Logistic Regression
   - Evaluate under 5-fold StratifiedGroupKFold (grouped by hardware core family)
   - Compute Balanced Accuracy, Matthews Correlation Coefficient (MCC), Clean Recall (Specificity), and Trojan Recall
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (
    accuracy_score, recall_score, precision_score, f1_score,
    balanced_accuracy_score, matthews_corrcoef, confusion_matrix
)
from src.nlp_ml.dataset_loader import load_combined_dataset

# 1. Load full unified dataset
df = load_combined_dataset()
n_total = len(df)
y_true = df['label'].values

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

# Source-Oracle Rule:
# If source in ('zenodo', 'seed_other') -> Predict 1 (Trojan)
# If source in ('alexforencich', 'secworks') -> Predict 0 (Clean)
source_oracle_preds = df['source'].apply(lambda s: 1 if s in ('zenodo', 'seed_other') else 0).values

so_acc = accuracy_score(y_true, source_oracle_preds) * 100
so_bal = balanced_accuracy_score(y_true, source_oracle_preds) * 100
so_rec = recall_score(y_true, source_oracle_preds) * 100
so_prec = precision_score(y_true, source_oracle_preds) * 100
so_f1 = f1_score(y_true, source_oracle_preds) * 100
so_mcc = matthews_corrcoef(y_true, source_oracle_preds)
cm_so = confusion_matrix(y_true, source_oracle_preds)
so_clean_rec = (cm_so[0, 0] / cm_so[0].sum()) * 100

print("=== 1. SOURCE-ORACLE BASELINE (Full 396 Designs) ===")
print(f"Accuracy:         {so_acc:.2f}%")
print(f"Balanced Acc:     {so_bal:.2f}%")
print(f"Clean Recall:     {so_clean_rec:.2f}% (Specificity)")
print(f"Trojan Recall:    {so_rec:.2f}%")
print(f"Precision:        {so_prec:.2f}%")
print(f"F1-Score:         {so_f1:.2f}%")
print(f"MCC:              {so_mcc:.4f}")
print("Confusion Matrix:\n", cm_so)

# 2. Filter to Matched-Pairs (29 families with both clean & trojan)
g = df.groupby('group')['label'].agg(clean=lambda x: (x == 0).sum(), trojan=lambda x: (x == 1).sum())
matched_groups = g[(g['clean'] > 0) & (g['trojan'] > 0)].index
df_matched = df[df['group'].isin(matched_groups)].copy().reset_index(drop=True)
y_matched = df_matched['label'].values

n_m_clean = int((df_matched['label'] == 0).sum())
n_m_trojan = int((df_matched['label'] == 1).sum())
n_m_total = len(df_matched)
print(f"\n=== 2. CONTROLLED MATCHED-PAIRS DATASET ({len(matched_groups)} families, {n_m_total} samples) ===")
print(f"Clean samples: {n_m_clean} ({n_m_clean/n_m_total*100:.1f}%)")
print(f"Trojan samples: {n_m_trojan} ({n_m_trojan/n_m_total*100:.1f}%)")

# Majority "All-Trojan" Baseline on matched set
all_troj_preds = np.ones(n_m_total)
maj_acc = accuracy_score(y_matched, all_troj_preds) * 100
maj_bal = balanced_accuracy_score(y_matched, all_troj_preds) * 100
maj_rec = recall_score(y_matched, all_troj_preds) * 100
maj_clean_rec = 0.0
maj_mcc = 0.0

print(f"\n[Baseline: Majority 'All-Trojan' Predictor on Matched Pairs]")
print(f"Accuracy: {maj_acc:.2f}% | Balanced Acc: {maj_bal:.2f}% | Clean Rec: {maj_clean_rec:.2f}% | MCC: {maj_mcc:.4f}")

# Evaluate Models on df_matched under 5-fold StratifiedGroupKFold
sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

def evaluate_matched_models(models_dict):
    results = []
    
    # Add majority baseline
    results.append({
        "Model": "All-Trojan Majority Baseline",
        "Accuracy (%)": round(maj_acc, 2),
        "Balanced Acc (%)": round(maj_bal, 2),
        "Clean Recall (%)": round(maj_clean_rec, 2),
        "Trojan Recall (%)": round(maj_rec, 2),
        "F1-Score (%)": round(f1_score(y_matched, all_troj_preds)*100, 2),
        "MCC": round(maj_mcc, 4)
    })
    
    for name, clf in models_dict.items():
        accs, bal_accs, recs, clean_recs, f1s, mccs = [], [], [], [], [], []
        
        for tr, te in sgkf.split(df_matched, df_matched['label'], groups=df_matched['group']):
            v = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
            Xtr = v.fit_transform(df_matched['code'].iloc[tr])
            Xte = v.transform(df_matched['code'].iloc[te])
            ytr, yte = df_matched['label'].iloc[tr], df_matched['label'].iloc[te]
            
            clf.fit(Xtr, ytr)
            ypred = clf.predict(Xte)
            
            accs.append(accuracy_score(yte, ypred))
            bal_accs.append(balanced_accuracy_score(yte, ypred))
            recs.append(recall_score(yte, ypred, zero_division=0))
            f1s.append(f1_score(yte, ypred, zero_division=0))
            mccs.append(matthews_corrcoef(yte, ypred))
            
            cm = confusion_matrix(yte, ypred, labels=[0, 1])
            c_rec = (cm[0, 0] / cm[0].sum()) if cm[0].sum() > 0 else 0
            clean_recs.append(c_rec)
            
        results.append({
            "Model": name,
            "Accuracy (%)": round(np.mean(accs) * 100, 2),
            "Balanced Acc (%)": round(np.mean(bal_accs) * 100, 2),
            "Clean Recall (%)": round(np.mean(clean_recs) * 100, 2),
            "Trojan Recall (%)": round(np.mean(recs) * 100, 2),
            "F1-Score (%)": round(np.mean(f1s) * 100, 2),
            "MCC": round(np.mean(mccs), 4)
        })
    return pd.DataFrame(results)

models = {
    "Logistic Regression (Class-Weighted)": LogisticRegression(class_weight='balanced', max_iter=500, random_state=42),
    "Decision Tree": DecisionTreeClassifier(class_weight='balanced', max_depth=6, random_state=42),
    "Random Forest": RandomForestClassifier(n_estimators=100, class_weight='balanced', random_state=42),
    "AdaBoost Classifier": AdaBoostClassifier(n_estimators=100, random_state=42)
}

matched_results_df = evaluate_matched_models(models)
print("\n=== MATCHED-PAIRS EXPERIMENTAL RESULTS (StratifiedGroupKFold) ===")
print(matched_results_df.to_string(index=False))

# Export summary results
Path("results").mkdir(exist_ok=True)
matched_results_df.to_csv("results/matched_pairs_results.csv", index=False)

oracle_data = {
    "source_oracle_accuracy": round(so_acc, 2),
    "source_oracle_balanced_acc": round(so_bal, 2),
    "source_oracle_clean_recall": round(so_clean_rec, 2),
    "source_oracle_trojan_recall": round(so_rec, 2),
    "source_oracle_f1": round(so_f1, 2),
    "source_oracle_mcc": round(so_mcc, 4),
    "matched_pairs_count": n_m_total,
    "matched_families_count": len(matched_groups),
    "matched_clean_count": n_m_clean,
    "matched_trojan_count": n_m_trojan
}
with open("results/source_oracle_summary.json", "w") as f:
    json.dump(oracle_data, f, indent=2)

print("\n[Done] Saved matched pairs results and source oracle summary to results/")
