import os, sys, re, json
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import AdaBoostClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedKFold, StratifiedGroupKFold
from sklearn.metrics import accuracy_score, matthews_corrcoef, roc_auc_score
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT); sys.path.insert(0, str(ROOT))
from src.nlp_ml.dataset_loader import load_combined_dataset
df = load_combined_dataset(apply_sanitization=True)
y = df.label.values
out = {}

# 1. plain vs grouped, same pipeline, 3 seeds
def cv(splitter_fn, seed):
    pr = np.zeros(len(y), int)
    for a, b in splitter_fn(seed):
        v = TfidfVectorizer(max_features=1000, token_pattern=r"[A-Za-z_]\w*|\S")
        Xa = v.fit_transform(df.code.iloc[a]); Xb = v.transform(df.code.iloc[b])
        pr[b] = AdaBoostClassifier(n_estimators=100, random_state=42).fit(Xa, y[a]).predict(Xb)
    return accuracy_score(y, pr), matthews_corrcoef(y, pr)
plain = lambda s: StratifiedKFold(5, shuffle=True, random_state=s).split(df, y)
grouped = lambda s: StratifiedGroupKFold(5, shuffle=True, random_state=s).split(df, y, groups=df.group)
res = {}
for name, fn in [("plain_stratified_5fold", plain), ("grouped_5fold", grouped)]:
    r = [cv(fn, s) for s in (0, 1, 2)]
    res[name] = {"acc_mean": round(float(np.mean([a for a, _ in r])) * 100, 2), "acc_per_seed": [round(a * 100, 2) for a, _ in r],
                 "mcc_mean": round(float(np.mean([m for _, m in r])), 4)}
out["plain_vs_grouped"] = res; print(res)

# 2. AUC with / without leaked names (calibrated OOF prob from vector)
vec = pd.read_csv("results/frozen_llm_oracle_vector.csv")
p = vec.calibrated_oof_ml_prob.values
leak = df.code.apply(lambda c: bool(re.search(r"trojan|stealth|backdoor|maintenance|deadbeef|trigger|payload", c, re.I))).values
def auc(mask):
    return round(float(roc_auc_score(y[mask], p[mask])), 4)
clean = y == 0
out["auc"] = {"all": auc(np.ones(len(y), bool)), "leaked_trojans_vs_clean": auc(clean | ((y == 1) & leak)),
              "noleak_trojans_vs_clean": auc(clean | ((y == 1) & ~leak))}
print(out["auc"])
json.dump(out, open("results/cv_protocol_and_auc.json", "w"), indent=2)

# 3. relabel cascade csv + replot
c = pd.read_csv("results/cascade_calibrated_results.csv")
c = c.rename(columns={"Est. Latency (s)": "Modeled Latency (s) = calls x 2.5 + const"})
c.to_csv("results/cascade_calibrated_results.csv", index=False)
fig, ax1 = plt.subplots(figsize=(8, 4.8), dpi=200)
ax1.plot(c.Configuration, c["API Calls Saved (%)"], "s--", color="#008C8C", label="LLM calls saved (%) - valid")
ax1.set_ylabel("LLM calls saved (%)")
ax1.set_xticks(range(len(c))); ax1.set_xticklabels(c.Configuration, rotation=22, ha="right", fontsize=9)
ax2 = ax1.twinx(); ax2.plot(c.Configuration, c["Recall (%)"], "o-", color="#12244A", label="Recall (%) - SIMULATED Stage 2")
ax2.set_ylabel("Recall (%) [Stage 2 simulated]")
plt.title("Cascade cost-logic only: Stage 2 is SIMULATED (not a real LLM)\nCall counts valid; accuracy/recall/MCC not", fontsize=10)
h = ax1.get_legend_handles_labels(); h2 = ax2.get_legend_handles_labels()
ax1.legend(h[0] + h2[0], h[1] + h2[1], loc="lower left", fontsize=8)
plt.tight_layout(); plt.savefig("results/cascade_pareto_curve.png"); plt.close()

# 4. scan deck
from pptx import Presentation
prs = Presentation("presentation/HST_Trojan_Detection_Final.pptx")
txt = []
for i, s in enumerate(prs.slides, 1):
    for sh in s.shapes:
        if sh.has_text_frame: txt.append((i, sh.text_frame.text))
        if getattr(sh, "has_table", False) and sh.has_table:
            for r in sh.table.rows:
                for cell in r.cells: txt.append((i, cell.text))
for pat in ["AST", "97.85", "frozen", "Frozen", "deterministic LLM", "Proves", "decisively", "Audited", "0.8907", "Honest Scientific"]:
    hits = sorted({i for i, t in txt if pat in t})
    print(pat, "-> slides", hits)
