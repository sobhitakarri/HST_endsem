"""
Rigorous Localization Benchmark:
1. Ensure sanitization consistency:
   Both clean and trojan code must be sanitized using the exact same VerilogSanitizer(filter_keywords=True)
   before computing line diffs and token attribution, so line numbers strictly align.
2. Filter pairs to reasonable diff sizes:
   Compute diff percentage = (ground truth modified lines) / (total lines).
   Analyze all pairs and subtle trojan pairs (diff <= 30% of file).
3. Compute exact random guessing baseline:
   For a file with N lines and M ground-truth lines, the probability of hitting at least one
   ground truth line when randomly picking k distinct lines without replacement is:
   P(hit @ k) = 1 - C(N - M, k) / C(N, k)
4. Compute actual attribution hit rate and compute the exact statistical LIFT over random guessing.
"""

import json
from pathlib import Path
import math
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
import difflib
from src.nlp_ml.dataset_loader import load_combined_dataset
from src.preprocessor.sanitizer import VerilogSanitizer

sanitizer = VerilogSanitizer(filter_keywords=True)
df = load_combined_dataset(apply_sanitization=True)

# Map clean sanitized code by group
clean_dict = df[df['label'] == 0].set_index('group')['code'].to_dict()
trojan_df = df[df['label'] == 1].copy()

# Fit vectorizer and model on sanitized code
vec = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
X = vec.fit_transform(df['code'])
y = df['label'].values

clf = RandomForestClassifier(n_estimators=100, random_state=42)
clf.fit(X, y)

feature_names = np.array(vec.get_feature_names_out())
importances = clf.feature_importances_
token_weight_map = dict(zip(feature_names, importances))
tokenizer = vec.build_tokenizer()

def score_lines(code_text):
    lines = code_text.splitlines()
    scored = []
    for idx, l in enumerate(lines, 1):
        s_l = l.strip()
        if not s_l:
            scored.append((idx, 0.0, l))
            continue
        try:
            tokens = tokenizer(s_l)
            w = sum(token_weight_map.get(t, 0.0) for t in tokens)
        except Exception:
            w = 0.0
        scored.append((idx, w, l))
    return scored

def hypergeom_hit_prob(N, M, k):
    """Probability of hitting at least 1 of M items when drawing k from N without replacement."""
    if N <= 0 or M <= 0 or k <= 0:
        return 0.0
    if k >= N or M >= N:
        return 1.0
    # 1 - [ (N-M)! / (N-M-k)! ] / [ N! / (N-k)! ]
    # = 1 - prod_{i=0}^{k-1} (N - M - i) / (N - i)
    p_miss = 1.0
    for i in range(k):
        p_miss *= (N - M - i) / (N - i)
    return 1.0 - p_miss

eval_records = []

for _, row in trojan_df.iterrows():
    grp = row['group']
    if grp not in clean_dict:
        continue
    clean_code = clean_dict[grp]
    trojan_code = row['code']
    
    clean_lines = [l.strip() for l in clean_code.splitlines()]
    trojan_lines = [l.strip() for l in trojan_code.splitlines()]
    
    # Compute exact diff on sanitized lines
    matcher = difflib.SequenceMatcher(None, clean_lines, trojan_lines)
    gt_lines = set()
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ('insert', 'replace'):
            for idx in range(j1, j2):
                if trojan_lines[idx]:
                    gt_lines.add(idx + 1)
                    
    N = len(trojan_lines)
    M = len(gt_lines)
    if N == 0 or M == 0:
        continue
        
    diff_pct = (M / N) * 100
    
    # Rank lines by model attribution
    scored = score_lines(row['code'])
    ranked = sorted(scored, key=lambda x: x[1], reverse=True)
    
    hits = {}
    random_probs = {}
    for k in [1, 3, 5, 10]:
        top_k_set = {x[0] for x in ranked[:k]}
        hits[k] = 1 if bool(top_k_set & gt_lines) else 0
        random_probs[k] = hypergeom_hit_prob(N, M, k)
        
    eval_records.append({
        "filename": row['filename'],
        "group": grp,
        "total_lines": N,
        "modified_lines": M,
        "diff_pct": diff_pct,
        "hit_top1": hits[1],
        "hit_top3": hits[3],
        "hit_top5": hits[5],
        "hit_top10": hits[10],
        "rand_prob_1": random_probs[1],
        "rand_prob_3": random_probs[3],
        "rand_prob_5": random_probs[5],
        "rand_prob_10": random_probs[10],
    })

res_df = pd.DataFrame(eval_records)
n_eval = len(res_df)
print(f"Total matched pairs evaluated: {n_eval}")
print(f"Mean total lines: {res_df['total_lines'].mean():.1f}")
print(f"Mean modified lines: {res_df['modified_lines'].mean():.1f} ({res_df['diff_pct'].mean():.1f}%)")

def compute_metrics(subset_df, subset_name):
    n = len(subset_df)
    print(f"\n=== LOCALIZATION PERFORMANCE: {subset_name} (N = {n}) ===")
    summary_rows = []
    for k in [1, 3, 5, 10]:
        model_hit_rate = (subset_df[f"hit_top{k}"].sum() / n) * 100
        rand_hit_rate = (subset_df[f"rand_prob_{k}"].mean()) * 100
        lift = model_hit_rate - rand_hit_rate
        lift_ratio = model_hit_rate / rand_hit_rate if rand_hit_rate > 0 else 1.0
        print(f"Top-{k:<2d} | Model Hit: {model_hit_rate:5.2f}% | Random Chance: {rand_hit_rate:5.2f}% | Lift: {lift:+5.2f}% ({lift_ratio:.2f}x)")
        summary_rows.append({
            "Top-K": f"Top-{k}",
            "Model Hit Rate (%)": round(model_hit_rate, 2),
            "Random Baseline (%)": round(rand_hit_rate, 2),
            "Net Lift (% points)": round(lift, 2),
            "Relative Lift": f"{lift_ratio:.2f}x"
        })
    return pd.DataFrame(summary_rows)

loc_all = compute_metrics(res_df, "All Matched Trojan Pairs")

# Subset: Subtle Trojans (where modification <= 30% of total lines)
subtle_df = res_df[res_df['diff_pct'] <= 30].copy()
loc_subtle = compute_metrics(subtle_df, "Subtle Trojans Only (Diff <= 30% of file)")

# Save both summaries
Path("results").mkdir(exist_ok=True)
loc_all.to_csv("results/localization_rigorous_all.csv", index=False)
loc_subtle.to_csv("results/localization_rigorous_subtle.csv", index=False)

summary_dict = {
    "total_matched_pairs": n_eval,
    "subtle_trojans_count": len(subtle_df),
    "all_pairs": loc_all.to_dict(orient="records"),
    "subtle_pairs": loc_subtle.to_dict(orient="records")
}
with open("results/localization_rigorous_summary.json", "w") as f:
    json.dump(summary_dict, f, indent=2)

print("\n[Done] Saved rigorous localization evaluation to results/")
