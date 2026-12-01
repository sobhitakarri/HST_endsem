"""
Module A: Shortcut & Confound Audit
1. Source attribution probe: Can TF-IDF predict the source repository (Zenodo vs Alexforencich vs Secworks vs Seed)?
2. Length & style baseline: Does character length / line count predict labels under StratifiedGroupKFold?
3. Pair-grounded matched evaluation: Evaluate models ONLY on the matched Clean-vs-Trojan pairs (the 29 mixed families) under StratifiedGroupKFold.
4. Check the 3 trojan-only families to resolve the 29 mixed + 96 clean + 3 = 128 total.
"""

from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold, cross_val_score
from sklearn.metrics import accuracy_score, recall_score, precision_score, f1_score, balanced_accuracy_score, roc_auc_score
from src.nlp_ml.dataset_loader import load_combined_dataset

# 1. Load dataset
df = load_combined_dataset()
print("Total dataset rows:", len(df))

# Check the 3 trojan-only groups
g = df.groupby('group')['label'].agg(total='count', trojan=lambda x: (x == 1).sum(), clean=lambda x: (x == 0).sum())
print("Trojan-only groups:\n", g[g['clean'] == 0])

# Attribute source tag to each file
def get_source(row):
    fn = row['filename']
    if fn.startswith('os_axis') or fn.startswith('os_i2c') or fn.startswith('os_uart'):
        return 'alexforencich'
    elif any(fn.startswith(p) for p in ['os_aes', 'os_sha256', 'os_sha1', 'os_chacha', 'os_blake2s', 'os_siphash', 'os_trng']):
        return 'secworks'
    elif '_T' in fn or fn in ['ALU_RV32I.v', 'CTLR_Unit_RV32I.v', 'PC.v', 'P2S.v', 'Data_Path_RV32I.v', 'Immediate_Gen.v', 'Program_Memory.v', 'Register_File.v', 'Data_Memory.v', 'Instruction_Decode.v', 'Execution_Unit.v', 'Hazard_Detection.v', 'Forwarding_Unit.v', 'Branch_Predictor.v', 'RV32I.v', 'sha256_transform.v', 'sha256_core.v', 'sha256.v', 'aes_cipher_top.v', 'aes_key_expand_128.v', 'aes_rcon.v', 'aes_sbox.v', 'uart_tx.v', 'uart_rx.v', 'uart_baud_gen.v', 'uart_top.v', 'miner_top.v']:
        return 'zenodo'
    else:
        return 'seed_other'

df['source'] = df.apply(get_source, axis=1)
print("\nSource breakdown by label:")
print(pd.crosstab(df['source'], df['label'], margins=True))

# 2. Source-prediction probe: Can TF-IDF easily classify which repository a file came from?
vec_src = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
X_src = vec_src.fit_transform(df['code'])
clf_src = RandomForestClassifier(n_estimators=100, random_state=42)
scores_src = cross_val_score(clf_src, X_src, df['source'], cv=5)
print(f"\n--- PROBE 1: Source Prediction Accuracy ---")
print(f"Random Forest predicting file source repo (Zenodo vs Alexforencich vs Secworks vs Seed): {scores_src.mean()*100:.2f}% (+/- {scores_src.std()*100:.2f}%)")

# 3. Length baseline: Decision tree using only char_len and line_count
df['char_len'] = df['code'].str.len()
df['lines'] = df['code'].str.count('\n')
dt_len = DecisionTreeClassifier(max_depth=3, random_state=42)
sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
scores_len = cross_val_score(dt_len, df[['char_len', 'lines']], df['label'], groups=df['group'], cv=sgkf)
print(f"\n--- PROBE 2: Length & Line Count Shortcut ---")
print(f"Decision Tree predicting Trojan using ONLY (char_len, lines) under Grouped-CV: {scores_len.mean()*100:.2f}% (+/- {scores_len.std()*100:.2f}%)")

# 4. Pair-grounded matched evaluation:
# Filter dataset strictly to families that contain BOTH clean and trojan variants (the 29 mixed families)
matched_groups = g[(g['clean'] > 0) & (g['trojan'] > 0)].index
df_matched = df[df['group'].isin(matched_groups)].copy().reset_index(drop=True)
print(f"\n--- PROBE 3: Matched-Pair Only Evaluation (29 families, no source confound) ---")
print(f"Matched dataset total samples: {len(df_matched)} (Clean: {(df_matched['label']==0).sum()}, Trojan: {(df_matched['label']==1).sum()})")

# Evaluate AdaBoost and Random Forest on df_matched under StratifiedGroupKFold
def eval_matched(clf, name):
    accs, bal_accs, recs, precs, f1s = [], [], [], [], []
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
        precs.append(precision_score(yte, ypred, zero_division=0))
        f1s.append(f1_score(yte, ypred, zero_division=0))
        
    print(f"[{name}]")
    print(f"  Accuracy:     {np.mean(accs)*100:.2f}% (+/- {np.std(accs)*100:.2f}%)")
    print(f"  Balanced Acc: {np.mean(bal_accs)*100:.2f}% (+/- {np.std(bal_accs)*100:.2f}%)")
    print(f"  Recall:       {np.mean(recs)*100:.2f}% (+/- {np.std(recs)*100:.2f}%)")
    print(f"  Precision:    {np.mean(precs)*100:.2f}% (+/- {np.std(precs)*100:.2f}%)")
    print(f"  F1-Score:     {np.mean(f1s)*100:.2f}% (+/- {np.std(f1s)*100:.2f}%)")

eval_matched(AdaBoostClassifier(n_estimators=100, random_state=42), "AdaBoost on Matched Pairs (Grouped CV)")
eval_matched(RandomForestClassifier(n_estimators=100, random_state=42), "Random Forest on Matched Pairs (Grouped CV)")

# Save matched dataset metrics summary
res_summary = {
    "source_probe_acc": float(scores_src.mean() * 100),
    "length_probe_acc": float(scores_len.mean() * 100),
    "matched_samples": len(df_matched),
    "clean_samples": int((df_matched['label'] == 0).sum()),
    "trojan_samples": int((df_matched['label'] == 1).sum()),
    "matched_groups": len(matched_groups)
}
Path("results").mkdir(exist_ok=True)
pd.Series(res_summary).to_json("results/shortcut_audit_summary.json")
print("\n[Done] Shortcut audit summary saved to results/shortcut_audit_summary.json")
