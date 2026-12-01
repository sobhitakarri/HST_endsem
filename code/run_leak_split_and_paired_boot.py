"""Real-data-only analyses:
1. Leak / no-leak recall split for calibrated ML (real OOF probs).
2. Cascade FP attribution (Stage1 vs Stage2) from the vector.
3. Paired family-bootstrap on MCC difference: unmasked vs masked, same folds.
4. Re-run ML on a FIXED sanitizer (any identifier containing banned token / DEADBEEF masked).
"""
import os, sys, re, json
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import AdaBoostClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import matthews_corrcoef, recall_score

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT); sys.path.insert(0, str(ROOT))
from src.nlp_ml.dataset_loader import load_combined_dataset

df = load_combined_dataset(apply_sanitization=True)
vec_df = pd.read_csv("results/frozen_llm_oracle_vector.csv")
assert (vec_df.filename.values == df.filename.values).all()
y = df.label.values
out = {}

# 1. leak split
leak_re = re.compile(r"trojan|stealth|backdoor|maintenance|deadbeef|trigger|payload", re.I)
leak = df.code.apply(lambda c: bool(leak_re.search(c))).values
p = vec_df.calibrated_oof_ml_prob.values
pred = (p >= 0.5).astype(int)
tr = y == 1
out["ml_recall_leaked_trojans"] = [int((pred[tr & leak] == 1).sum()), int((tr & leak).sum())]
out["ml_recall_noleak_trojans"] = [int((pred[tr & ~leak] == 1).sum()), int((tr & ~leak).sum())]
out["ml_clean_specificity"] = [int((pred[y == 0] == 0).sum()), int((y == 0).sum())]
print("leak split", out)

# 2. FP attribution
llm = vec_df.frozen_llm_pred.values
casc = np.where(p < 0.3, 0, np.where(p >= 0.7, 1, llm))
s1_fp = int(((y == 0) & (p >= 0.7)).sum())
s2_fp = int(((y == 0) & (p >= 0.3) & (p < 0.7) & (llm == 1)).sum())
out["balanced_cascade_fp"] = {"total": int(((y == 0) & (casc == 1)).sum()), "stage1_confident": s1_fp, "stage2_llm": s2_fp}
print(out["balanced_cascade_fp"])

# 3/4. matched pairs, paired bootstrap + fixed sanitizer
mixed = df.groupby("group").label.nunique()
m = df[df.group.isin(mixed[mixed > 1].index)].reset_index(drop=True)
ym, gm = m.label.values, m.group.values
KW = {'module','endmodule','input','output','inout','wire','reg','assign','always','begin','end','if','else','case','endcase','default','parameter','localparam','posedge','negedge','or','and','not','timescale','include','define','ifdef','ifndef','endif','generate','endgenerate','genvar','integer','for','while','function','endfunction','task','endtask'}
def canon(code, nums=False):
    mp = {}
    if nums:
        code = re.sub(r"\b\d+'[bodhBODH][0-9a-fA-F_xXzZ]+\b", "NUM", code)
        code = re.sub(r"\b\d+\b", "NUM", code)
    def r(mt):
        w = mt.group(0)
        if w.lower() in KW or w == "NUM": return w
        return mp.setdefault(w, f"ID_{len(mp)}")
    return re.sub(r"\b[A-Za-z_]\w*\b", r, code)
bad = re.compile(r"\w*(trojan|stealth|backdoor|maintenance|trigger|payload|malicious|attack)\w*|\w*deadbeef\w*|\d+'[hH]DEADBEEF", re.I)
def fixed_san(code): return bad.sub("aux_sig", code)

def oof(texts):
    sg = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    pr = np.zeros(len(ym), int)
    for a, b in sg.split(texts, ym, groups=gm):
        v = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
        Xa = v.fit_transform([texts[i] for i in a]); Xb = v.transform([texts[i] for i in b])
        pr[b] = AdaBoostClassifier(n_estimators=100, random_state=42).fit(Xa, ym[a]).predict(Xb)
    return pr
variants = {
    "unmasked": oof(m.code.tolist()),
    "fixed_sanitizer": oof([fixed_san(c) for c in m.code]),
    "masked_ids": oof([canon(c) for c in m.code]),
    "masked_ids_nums": oof([canon(c, True) for c in m.code]),
}
fams = np.unique(gm); idx = {g: np.where(gm == g)[0] for g in fams}
rng = np.random.RandomState(0)
def mcc(a, i):
    return matthews_corrcoef(ym[i], variants[a][i]) if len(set(ym[i])) > 1 else np.nan
res = {}
for k, pr in variants.items():
    res[k] = {"mcc": round(float(matthews_corrcoef(ym, pr)), 4),
              "clean_recall": round(float(recall_score(ym, pr, pos_label=0)), 4),
              "trojan_recall": round(float(recall_score(ym, pr)), 4)}
diffs = {k: [] for k in variants if k != "unmasked"}
for _ in range(1000):
    i = np.concatenate([idx[g] for g in rng.choice(fams, len(fams))])
    base = mcc("unmasked", i)
    for k in diffs: diffs[k].append(base - mcc(k, i))
for k, d in diffs.items():
    d = np.array(d); d = d[~np.isnan(d)]
    res[k]["mcc_drop_vs_unmasked"] = [round(float(d.mean()), 4), round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)]
out["matched_paired"] = res
print(json.dumps(res, indent=1))
json.dump(out, open("results/leak_split_and_paired_bootstrap.json", "w"), indent=2)
