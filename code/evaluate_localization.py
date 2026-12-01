"""
Module B2: Line-Level Trojan Localizer & Top-k Attribution Evaluator
Uses TF-IDF + Tree feature importances / token scores to score individual code lines.
For each file predicted as Trojan:
- Breaks code into lines
- Scores each line by aggregating token importance weights
- Ranks lines from most suspicious to least
- Evaluates against the ground truth diff labels (Top-1, Top-3, Top-5, Top-10 Hit Rates)
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from src.nlp_ml.dataset_loader import load_combined_dataset

# Load ground-truth diff annotations
with open("results/ground_truth_diff_labels.json", "r") as f:
    gt_diffs = json.load(f)

gt_lookup = {r["trojan_filename"]: set(r["ground_truth_line_numbers"]) for r in gt_diffs}

df = load_combined_dataset()
# Filter to trojan files that have ground truth labels
eval_trojans = df[(df['label'] == 1) & (df['filename'].isin(gt_lookup))].copy().reset_index(drop=True)

# Train TF-IDF + RandomForest model to get token importance coefficients
vectorizer = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
X = vectorizer.fit_transform(df['code'])
y = df['label'].values

clf = RandomForestClassifier(n_estimators=100, random_state=42)
clf.fit(X, y)

feature_names = np.array(vectorizer.get_feature_names_out())
importances = clf.feature_importances_
token_weight_map = dict(zip(feature_names, importances))

tokenizer = vectorizer.build_tokenizer()

# Line scoring function
def score_lines(code):
    lines = code.splitlines()
    line_scores = []
    for idx, line in enumerate(lines, 1):
        clean_l = line.strip()
        if not clean_l or clean_l.startswith("//"):
            line_scores.append((idx, 0.0, line))
            continue
        try:
            tokens = tokenizer(clean_l)
            # Sum importance of tokens present in this line
            score = sum(token_weight_map.get(tok, 0.0) for tok in tokens)
        except Exception:
            score = 0.0
        line_scores.append((idx, score, line))
    return line_scores

# Evaluate Top-K Line Hit Rate
top1_hits = 0
top3_hits = 0
top5_hits = 0
top10_hits = 0
total_evaluated = 0

sample_attributions = []

for _, row in eval_trojans.iterrows():
    fname = row['filename']
    gt_lines = gt_lookup[fname]
    if not gt_lines:
        continue
        
    line_scores = score_lines(row['code'])
    # Rank lines by score descending
    ranked_lines = sorted(line_scores, key=lambda x: x[1], reverse=True)
    
    top1_set = {ranked_lines[0][0]} if len(ranked_lines) >= 1 else set()
    top3_set = {x[0] for x in ranked_lines[:3]}
    top5_set = {x[0] for x in ranked_lines[:5]}
    top10_set = {x[0] for x in ranked_lines[:10]}
    
    # Check if at least one ground-truth modified line is in the top-k predicted lines
    if bool(top1_set & gt_lines):
        top1_hits += 1
    if bool(top3_set & gt_lines):
        top3_hits += 1
    if bool(top5_set & gt_lines):
        top5_hits += 1
    if bool(top10_set & gt_lines):
        top10_hits += 1
        
    total_evaluated += 1
    
    if len(sample_attributions) < 5:
        sample_attributions.append({
            "filename": fname,
            "group": row['group'],
            "total_lines": len(line_scores),
            "ground_truth_lines": sorted(list(gt_lines))[:6],
            "top_3_flagged_lines": [
                {"line_num": x[0], "score": round(float(x[1]), 5), "code": x[2].strip()}
                for x in ranked_lines[:3]
            ],
            "hit_in_top5": bool(top5_set & gt_lines)
        })

top1_rate = (top1_hits / total_evaluated) * 100
top3_rate = (top3_hits / total_evaluated) * 100
top5_rate = (top5_hits / total_evaluated) * 100
top10_rate = (top10_hits / total_evaluated) * 100

print(f"=== LINE-LEVEL LOCALIZATION RESULTS ({total_evaluated} Trojan Files Evaluated) ===")
print(f"Top-1 Line Hit Rate:  {top1_rate:.2f}% ({top1_hits}/{total_evaluated})")
print(f"Top-3 Line Hit Rate:  {top3_rate:.2f}% ({top3_hits}/{total_evaluated})")
print(f"Top-5 Line Hit Rate:  {top5_rate:.2f}% ({top5_hits}/{total_evaluated})")
print(f"Top-10 Line Hit Rate: {top10_rate:.2f}% ({top10_hits}/{total_evaluated})")

loc_results = {
    "total_evaluated": total_evaluated,
    "top_1_hit_rate": round(top1_rate, 2),
    "top_3_hit_rate": round(top3_rate, 2),
    "top_5_hit_rate": round(top5_rate, 2),
    "top_10_hit_rate": round(top10_rate, 2),
    "sample_explanations": sample_attributions
}

with open("results/localization_results.json", "w") as f:
    json.dump(loc_results, f, indent=2)

print("\n[Done] Localization results saved to results/localization_results.json")
