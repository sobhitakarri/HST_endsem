"""
Matched-Pairs Controls:
1. Length-only baseline on Matched Pairs (29 families, 297 designs):
   - Train a decision tree using strictly character length and line count under 5-fold StratifiedGroupKFold.
   - Measures whether file size alone separates clean originals from ChatGPT trojan variants.
2. Canonicalized / Structure-only control on Matched Pairs:
   - Replaces user identifiers and variable names with generic tokens (ID_0, ID_1...) or analyzes operator/keyword distributions.
   - Evaluates whether AdaBoost MCC survives when variable naming style is stripped.
"""

import json
from pathlib import Path
import re
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import AdaBoostClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import (
    accuracy_score, recall_score, precision_score, f1_score,
    balanced_accuracy_score, matthews_corrcoef, confusion_matrix
)
from src.nlp_ml.dataset_loader import load_combined_dataset

df = load_combined_dataset()

# Filter to matched pairs
g = df.groupby('group')['label'].agg(clean=lambda x: (x == 0).sum(), trojan=lambda x: (x == 1).sum())
matched_groups = np.array(g[(g['clean'] > 0) & (g['trojan'] > 0)].index)
df_matched = df[df['group'].isin(matched_groups)].copy().reset_index(drop=True)
y_m = df_matched['label'].values
n_m = len(df_matched)

sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

# 1. Length-only baseline on matched pairs
df_matched['char_len'] = df_matched['code'].str.len()
df_matched['line_cnt'] = df_matched['code'].str.count('\n')

len_oof_preds = np.zeros(n_m)
for tr, te in sgkf.split(df_matched, y_m, groups=df_matched['group']):
    dt = DecisionTreeClassifier(max_depth=3, class_weight='balanced', random_state=42)
    dt.fit(df_matched[['char_len', 'line_cnt']].iloc[tr], y_m[tr])
    len_oof_preds[te] = dt.predict(df_matched[['char_len', 'line_cnt']].iloc[te])

len_acc = accuracy_score(y_m, len_oof_preds) * 100
len_bal = balanced_accuracy_score(y_m, len_oof_preds) * 100
len_rec = recall_score(y_m, len_oof_preds) * 100
cm_l = confusion_matrix(y_m, len_oof_preds)
len_clean_rec = (cm_l[0, 0] / cm_l[0].sum()) * 100
len_mcc = matthews_corrcoef(y_m, len_oof_preds)

print("=== 1. LENGTH-ONLY CONTROL ON MATCHED PAIRS (29 Families, 297 Designs) ===")
print(f"Accuracy:     {len_acc:.2f}% ({cm_l[0,0]+cm_l[1,1]}/{n_m})")
print(f"Balanced Acc: {len_bal:.2f}%")
print(f"Clean Recall: {len_clean_rec:.2f}% ({cm_l[0,0]}/{cm_l[0].sum()})")
print(f"Trojan Recall:{len_rec:.2f}% ({cm_l[1,1]}/{cm_l[1].sum()})")
print(f"MCC:          {len_mcc:.4f}")
print("Confusion Matrix:\n", cm_l)

# 2. Identifier Canonicalization Control:
# Strip custom variable/signal names to test whether lexical models survive style normalization.
# Reserved Verilog keywords preserved:
RESERVED_VERILOG = {
    'always', 'and', 'assign', 'begin', 'buf', 'case', 'casex', 'casez',
    'default', 'defparam', 'else', 'end', 'endcase', 'endmodule', 'endfunction',
    'endtask', 'for', 'function', 'if', 'initial', 'inout', 'input', 'module',
    'nand', 'negedge', 'nor', 'not', 'or', 'output', 'parameter', 'posedge',
    'reg', 'repeat', 'task', 'wait', 'while', 'wire', 'xnor', 'xor'
}

def canonicalize_verilog(code):
    tokens = re.findall(r"[A-Za-z_]\w*|\S", code)
    canonical_tokens = []
    id_map = {}
    id_counter = 0
    for tok in tokens:
        if tok.isidentifier():
            if tok.lower() in RESERVED_VERILOG:
                canonical_tokens.append(tok.lower())
            else:
                if tok not in id_map:
                    id_map[tok] = f"ID_{id_counter}"
                    id_counter += 1
                canonical_tokens.append(id_map[tok])
        else:
            canonical_tokens.append(tok)
    return " ".join(canonical_tokens)

df_matched['canon_code'] = df_matched['code'].apply(canonicalize_verilog)

# Evaluate AdaBoost on canonicalized code under StratifiedGroupKFold
vec_c = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
canon_oof_preds = np.zeros(n_m)

for tr, te in sgkf.split(df_matched, y_m, groups=df_matched['group']):
    Xtr = vec_c.fit_transform(df_matched['canon_code'].iloc[tr])
    Xte = vec_c.transform(df_matched['canon_code'].iloc[te])
    clf = AdaBoostClassifier(n_estimators=100, random_state=42)
    clf.fit(Xtr, y_m[tr])
    canon_oof_preds[te] = clf.predict(Xte)

canon_acc = accuracy_score(y_m, canon_oof_preds) * 100
canon_bal = balanced_accuracy_score(y_m, canon_oof_preds) * 100
canon_rec = recall_score(y_m, canon_oof_preds) * 100
cm_c = confusion_matrix(y_m, canon_oof_preds)
canon_clean_rec = (cm_c[0, 0] / cm_c[0].sum()) * 100
canon_mcc = matthews_corrcoef(y_m, canon_oof_preds)

print("\n=== 2. CANONICALIZED / NORMALIZED IDENTIFIER CONTROL ON MATCHED PAIRS ===")
print(f"Accuracy:     {canon_acc:.2f}% ({cm_c[0,0]+cm_c[1,1]}/{n_m})")
print(f"Balanced Acc: {canon_bal:.2f}%")
print(f"Clean Recall: {canon_clean_rec:.2f}% ({cm_c[0,0]}/{cm_c[0].sum()})")
print(f"Trojan Recall:{canon_rec:.2f}% ({cm_c[1,1]}/{cm_c[1].sum()})")
print(f"MCC:          {canon_mcc:.4f}")
print("Confusion Matrix:\n", cm_c)

# Export results
ctrl_summary = {
    "matched_pairs_count": n_m,
    "clean_count": int(cm_l[0].sum()),
    "trojan_count": int(cm_l[1].sum()),
    "length_only_control": {
        "accuracy": round(len_acc, 2),
        "balanced_acc": round(len_bal, 2),
        "clean_recall": round(len_clean_rec, 2),
        "trojan_recall": round(len_rec, 2),
        "mcc": round(len_mcc, 4)
    },
    "canonicalized_identifier_control": {
        "accuracy": round(canon_acc, 2),
        "balanced_acc": round(canon_bal, 2),
        "clean_recall": round(canon_clean_rec, 2),
        "trojan_recall": round(canon_rec, 2),
        "mcc": round(canon_mcc, 4)
    }
}

Path("results").mkdir(exist_ok=True)
with open("results/matched_pairs_controls.json", "w") as f:
    json.dump(ctrl_summary, f, indent=2)

print("\n[Done] Exported matched controls to results/matched_pairs_controls.json")
