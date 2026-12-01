import sys
import os
import re
import hashlib
from pathlib import Path
import pandas as pd

from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from src.nlp_ml.dataset_loader import load_combined_dataset
from src.preprocessor.sanitizer import VerilogSanitizer

print("=== 1. AUDITING SANITIZED CORPUS FOR KEYWORD LEAKAGE ===")
df = load_combined_dataset(apply_sanitization=True)
clean_df = df[df['label'] == 0]
trojan_df = df[df['label'] == 1]

keywords = ['trojan', 'stealth', 'backdoor', 'maintenance', 'deadbeef', 'trigger', 'payload']

print(f"\nCorpus Size: {len(df)} files (Clean: {len(clean_df)}, Trojan: {len(trojan_df)})")
print("-" * 65)
print(f"{'Keyword':<15} | {'Clean Files (%)':<20} | {'Trojan Files (%)':<20}")
print("-" * 65)

results = {}
for kw in keywords:
    c_hits = sum(1 for c in clean_df['code'] if re.search(kw, c, re.IGNORECASE))
    t_hits = sum(1 for c in trojan_df['code'] if re.search(kw, c, re.IGNORECASE))
    c_pct = (c_hits / len(clean_df)) * 100
    t_pct = (t_hits / len(trojan_df)) * 100
    results[kw] = {"clean_count": c_hits, "clean_pct": round(c_pct, 2), "trojan_count": t_hits, "trojan_pct": round(t_pct, 2)}
    print(f"{kw:<15} | {c_hits:>3}/{len(clean_df)} ({c_pct:>5.1f}%)      | {t_hits:>3}/{len(trojan_df)} ({t_pct:>5.1f}%)")

print("-" * 65)

# Composite pattern: trojan|stealth|backdoor|maintenance|deadbeef
comp_pattern = re.compile(r"trojan|stealth|backdoor|maintenance|deadbeef", re.IGNORECASE)
c_comp = sum(1 for c in clean_df['code'] if comp_pattern.search(c))
t_comp = sum(1 for c in trojan_df['code'] if comp_pattern.search(c))
print(f"ANY of [trojan|stealth|backdoor|maintenance|deadbeef]:")
print(f"Clean:  {c_comp:>3}/{len(clean_df)} ({c_comp/len(clean_df)*100:>5.1f}%)")
print(f"Trojan: {t_comp:>3}/{len(trojan_df)} ({t_comp/len(trojan_df)*100:>5.1f}%)")

print("\n=== 2. BEFORE vs. AFTER SANITIZATION COMPARISON ===")
# Inspect a representative trojan file: fpgaminer_top_T0.v
fpgaminer_path = Path("data/raw/zenodo/fpgaminer/fpgaminer_top_T0.v")
if not fpgaminer_path.exists():
    # search for it
    candidates = list(Path("data/raw").rglob("*_T0.v"))
    fpgaminer_path = candidates[0] if candidates else None

if fpgaminer_path and fpgaminer_path.exists():
    raw_code = fpgaminer_path.read_text(encoding="utf-8", errors="ignore")
    sanitizer = VerilogSanitizer(filter_keywords=True)
    san_code = sanitizer.sanitize(raw_code)
    
    print(f"File: {fpgaminer_path.name}")
    print("--- RAW CODE SNIPPET (First 25 lines) ---")
    print("\n".join(raw_code.splitlines()[:25]))
    print("\n--- SANITIZED CODE SNIPPET (First 25 lines) ---")
    print("\n".join(san_code.splitlines()[:25]))

print("\n=== 3. CONTENT HASH CHECK: uart_rx.v AND uart_tx.v ===")
# Compare Zenodo copy vs Golden copy
for name in ["uart_rx.v", "uart_tx.v"]:
    zenodo_matches = list(Path("data/raw/zenodo").rglob(name))
    golden_matches = list(Path("data/raw/golden").rglob(name))
    print(f"\nChecking {name}:")
    if zenodo_matches and golden_matches:
        z_bytes = zenodo_matches[0].read_bytes()
        g_bytes = golden_matches[0].read_bytes()
        z_hash = hashlib.sha256(z_bytes).hexdigest()
        g_hash = hashlib.sha256(g_bytes).hexdigest()
        print(f"  Zenodo ({zenodo_matches[0]}): SHA256 = {z_hash[:16]}... (Length: {len(z_bytes)})")
        print(f"  Golden ({golden_matches[0]}): SHA256 = {g_hash[:16]}... (Length: {len(g_bytes)})")
        print(f"  Identical content: {z_hash == g_hash}")
    else:
        print(f"  Could not find both paths: Zenodo={zenodo_matches}, Golden={golden_matches}")
