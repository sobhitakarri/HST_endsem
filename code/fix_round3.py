import re
from pathlib import Path
p = Path("code/presentation/build_ppt.py"); t = p.read_text(encoding="utf-8")
def rep(a, b):
    global t
    assert a in t, a[:70]; t = t.replace(a, b)

# slide 4
rep('"• Stage 2 in this deck is a SIMULATED oracle (95.20% acc, random errors), NOT a measured LLM run:",', '"• No valid LLM measurement exists yet. First Groq run (git bfb9bca): 100% on all 6 prompts,",')
rep('"  – Real per-file LLM predictions were not retained; re-run required.",', '"  – but on text with leaked trojan_* names, small sample, errors counted as clean.",')
rep('"  – Cascade results below show cost logic, not LLM quality.",', '"  – Clean re-run (masked text, 297 matched files) is pending.",')
rep('"  – Real leak-free LLM evaluation is future work.",', '"  – Cascade slides show LLM-call counts only (Stage 2 simulated).",')
# slide 5
rep("• Balanced Cascade (T=0.3, 0.7): Retains 98.51% recall while saving 53.8% of LLM calls.", "• Balanced window (T=0.3, 0.7) routes only 183/396 files to Stage 2 (53.8% fewer calls). Quality needs a real Stage 2.")
rep("Caveat: 17 FPs = 11 Stage-1 confident (p>=0.7) + 6 from Stage 2 (simulated); LLM-only has 8.", "Caveat: Stage 1 alone sends 11 clean files (p>=0.7) straight to 'trojan' with no LLM check.")
# slide 9 table + bullets
rep('c_disp = cascade_df[["Configuration", "T_low", "T_high", "Accuracy (%)", "Recall (%)", "MCC", "API Calls Saved (%)"]].copy()', 'c_disp = cascade_df[["Configuration", "T_low", "T_high", "LLM Calls", "API Calls Saved (%)"]].copy()')
rep("col_w=[2.0, 0.6, 0.6, 1.0, 0.9, 0.9, 1.2], size=10, highlight_row=3)", "col_w=[2.4, 0.8, 0.8, 1.0, 1.0], size=10, highlight_row=3)")
rep("Stage 2 'LLM-only' row: SIMULATED oracle (95.20% Acc, 0.8907 MCC), not measured.", "Stage 2 is SIMULATED, so accuracy/recall/MCC are omitted; only valid quantities (LLM calls, % saved) are shown.")
rep("Achieves 94.70% Accuracy, 98.51% Trojan Recall, and MCC 0.8775 under 5-fold StratifiedGroupKFold.", "Stage 1 = calibrated AdaBoost, OOF probabilities from 5-fold StratifiedGroupKFold.")
# slide 10
rep("Calibrated Two-Stage Cascade (Saves 53.8% of API calls; 98.51% Recall)", "Calibrated Two-Stage Cascade framework (53.8% fewer calls at 0.3/0.7; quality pending real LLM)")
# slide 12
rep("• Cascade (with simulated Stage 2) saves 53.8% of calls at 98.51% recall; 17 FPs (11 Stage 1 + 6 Stage 2) vs 8 LLM-only.", "• Cascade framework cuts Stage-2 calls by 53.8% (0.3/0.7 window); its accuracy depends on a real LLM run, still pending.")
rep("• Stage 2 LLM is simulated; real per-file LLM predictions/metadata were not logged.", "• No valid LLM result: first run 100% on leaked text (small sample); clean re-run pending; cascade Stage 2 simulated.")
rep("Commercial LLM (gpt-oss-120b) safety policies refused malicious HDL generation, preventing synthetic dataset expansion.", "gpt-oss-120b generation failed for 3 files (no endmodule); cause not diagnosed (e.g. token budget vs refusal).")
rep("98.51%", "98.5%") if "98.51%" in t else None
p.write_text(t, encoding="utf-8")

# LLM script fixes
s = Path("code/run_real_llm_eval.py"); u = s.read_text(encoding="utf-8")
u = u.replace('bad.sub("aux_sig", r.code)[:30000]', 'scrub(r.code)[:30000]')
u = u.replace('df = load_combined_dataset(apply_sanitization=True)',
 'def scrub(code):\n    m = {}\n    return bad.sub(lambda x: m.setdefault(x.group(0), f"sig_{len(m)+1}"), code)\n\ndf = load_combined_dataset(apply_sanitization=True)')
u = u.replace('        raw = resp.json()["choices"][0]["message"].get("content", "") if resp.ok else resp.text\n        m = re.search(r"[01]", raw or "")',
 '        ok = resp.status_code == 200\n        raw = resp.json()["choices"][0]["message"].get("content", "") if ok else resp.text\n        m = re.fullmatch(r"\\s*([01])\\s*", raw or "") if ok else None')
u = u.replace('"pred": int(m.group()) if m else None', '"status": resp.status_code, "pred": int(m.group(1)) if m else None')
u = u.replace('import pandas as pd', 'import pandas as pd\nLIMIT = int(os.environ.get("LIMIT", "0"))  # set LIMIT=10 first and read the JSONL')
u = u.replace('    for _, r in df.iterrows():\n        if r.filename in done: continue', '    n = 0\n    for _, r in df.iterrows():\n        if r.filename in done: continue\n        if LIMIT and n >= LIMIT: break\n        n += 1')
u = u.replace('Usage: set GROQ_API_KEY;', 'Usage: set GROQ_API_KEY (this script does not read .env); LIMIT=10 for a dry run;')
s.write_text(u, encoding="utf-8")
print("ok")
