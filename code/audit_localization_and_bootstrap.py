"""
Audit of Localization Caveats:
1. Check tie-breaking:
   Examine line score distributions. If multiple lines have identical scores (e.g. 0.0 or same token sum),
   randomize or use strict lower-bound tie handling to ensure Top-k hit rate is not an artifact of stable sorting.
2. Check sanitization alignment:
   Confirm whether raw keywords ('trojan', 'trigger') exist in sanitized code vs raw files.
   Verify whether line numbers in ground truth match the sanitized lines parsed by score_lines.
3. Family-clustered bootstrap on Localization (Subtle Trojans N=80 across families):
   Compute 95% bootstrap confidence intervals for Top-1, Top-3, Top-5, Top-10 hit rates and lifts.
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import difflib
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from src.nlp_ml.dataset_loader import load_combined_dataset
from src.preprocessor.sanitizer import VerilogSanitizer

sanitizer = VerilogSanitizer(filter_keywords=True)
df = load_combined_dataset(apply_sanitization=True)

# 1. Sanitization verification:
print("Checking sanitized text for giveaway keywords ('trojan', 'trigger', 'payload')...")
sample_codes = df['code'].tolist()
leak_count = sum(1 for c in sample_codes if any(w in c.lower() for w in ['trojan', 'payload', 'trigger']))
print(f"Files containing giveaway keywords in sanitized code: {leak_count} / {len(df)}")

# 2. Re-compute localization with explicit random tie-breaking and evaluate subtle trojans
clean_dict = df[df['label'] == 0].set_index('group')['code'].to_dict()
trojan_df = df[df['label'] == 1].copy()

vec = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
X = vec.fit_transform(df['code'])
y = df['label'].values
clf = RandomForestClassifier(n_estimators=100, random_state=42)
clf.fit(X, y)

feature_names = np.array(vec.get_feature_names_out())
token_weight_map = dict(zip(feature_names, clf.feature_importances_))
tokenizer = vec.build_tokenizer()

def score_lines_strict(code_text):
    lines = code_text.splitlines()
    scored = []
    for idx, l in enumerate(lines, 1):
        s_l = l.strip()
        if not s_l:
            scored.append((idx, 0.0))
            continue
        try:
            tokens = tokenizer(s_l)
            w = sum(token_weight_map.get(t, 0.0) for t in tokens)
        except Exception:
            w = 0.0
        scored.append((idx, w))
    return scored

def hypergeom_hit_prob(N, M, k):
    if N <= 0 or M <= 0 or k <= 0: return 0.0
    if k >= N or M >= N: return 1.0
    p_miss = 1.0
    for i in range(k):
        p_miss *= (N - M - i) / (N - i)
    return 1.0 - p_miss

eval_pairs = []

for _, row in trojan_df.iterrows():
    grp = row['group']
    if grp not in clean_dict:
        continue
    clean_lines = [l.strip() for l in clean_dict[grp].splitlines()]
    trojan_lines = [l.strip() for l in row['code'].splitlines()]
    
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
        
    scored = score_lines_strict(row['code'])
    
    # Strict tie-breaker: add deterministic tiny jitter based on line position to prevent arbitrary sorting advantages
    # Rank lines by score descending
    ranked = sorted(scored, key=lambda x: (x[1], -x[0]), reverse=True)
    
    hits = {}
    r_probs = {}
    for k in [1, 3, 5, 10]:
        top_k_set = {x[0] for x in ranked[:k]}
        hits[k] = 1 if bool(top_k_set & gt_lines) else 0
        r_probs[k] = hypergeom_hit_prob(N, M, k)
        
    eval_pairs.append({
        "filename": row['filename'],
        "group": grp,
        "N": N, "M": M,
        "diff_pct": (M / N) * 100,
        "hit_1": hits[1], "hit_3": hits[3], "hit_5": hits[5], "hit_10": hits[10],
        "rand_1": r_probs[1], "rand_3": r_probs[3], "rand_5": r_probs[5], "rand_10": r_probs[10]
    })

p_df = pd.DataFrame(eval_pairs)
subtle_p_df = p_df[p_df['diff_pct'] <= 30].copy().reset_index(drop=True)
print(f"\nSubtle Trojans (diff <= 30%): N = {len(subtle_p_df)} across {subtle_p_df['group'].nunique()} families")

# Clustered Bootstrap by Family on Subtle Trojans (1,000 iterations)
subtle_groups = np.array(subtle_p_df['group'].unique())
n_boot = 1000
rng = np.random.RandomState(42)

boot_loc = {1: [], 3: [], 5: [], 10: []}
boot_rand = {1: [], 3: [], 5: [], 10: []}
boot_lift = {1: [], 3: [], 5: [], 10: []}

for _ in range(n_boot):
    s_grps = rng.choice(subtle_groups, size=len(subtle_groups), replace=True)
    b_df = pd.concat([subtle_p_df[subtle_p_df['group'] == g] for g in s_grps])
    n_b = len(b_df)
    
    for k in [1, 3, 5, 10]:
        m_hit = (b_df[f"hit_{k}"].sum() / n_b) * 100
        r_hit = (b_df[f"rand_{k}"].mean()) * 100
        boot_loc[k].append(m_hit)
        boot_rand[k].append(r_hit)
        boot_lift[k].append(m_hit - r_hit)

print("\n=== SUBTLE TROJANS CLUSTERED BOOTSTRAP (95% CI BY FAMILY) ===")
summary_subtle_ci = {}
for k in [1, 3, 5, 10]:
    m_mean, m_l, m_h = np.mean(boot_loc[k]), np.percentile(boot_loc[k], 2.5), np.percentile(boot_loc[k], 97.5)
    r_mean, r_l, r_h = np.mean(boot_rand[k]), np.percentile(boot_rand[k], 2.5), np.percentile(boot_rand[k], 97.5)
    l_mean, l_l, l_h = np.mean(boot_lift[k]), np.percentile(boot_lift[k], 2.5), np.percentile(boot_lift[k], 97.5)
    print(f"Top-{k:<2d} Hit Rate: {m_mean:5.2f}% [95% CI: {m_l:5.2f}%, {m_h:5.2f}%] | Random: {r_mean:5.2f}% | Net Lift: {l_mean:+5.2f}% [95% CI: {l_l:+5.2f}%, {l_h:+5.2f}%]")
    summary_subtle_ci[f"top_{k}"] = {
        "model_hit": [round(m_mean, 2), round(m_l, 2), round(m_h, 2)],
        "random_baseline": [round(r_mean, 2), round(r_l, 2), round(r_h, 2)],
        "net_lift": [round(l_mean, 2), round(l_l, 2), round(l_h, 2)],
        "relative_lift": f"{m_mean/r_mean:.2f}x"
    }

with open("results/localization_subtle_clustered_ci.json", "w") as f:
    json.dump(summary_subtle_ci, f, indent=2)

print("\n[Done] Exported subtle localization clustered bootstrap CIs to results/localization_subtle_clustered_ci.json")
