# Shortcut-Aware, Pair-Grounded Hardware Trojan Detection

**Critical Replication, Confound Auditing, Scrubbed LLM Evaluation, Line Localization & Calibrated Two-Stage Cascade**

Based on: V. T. Hayashi and W. V. Ruggiero, *"Hardware Trojan Detection in Open-Source Hardware Designs Using Machine Learning,"* *IEEE Access*, vol. 13, 2025 (reference PDF included at root).

> **Headline Finding:** On `297` matched RTL designs with giveaway names scrubbed, a real zero-shot `openai/gpt-oss-120b` run reaches **MCC `0.598` (`95% CI: 0.486–0.750`)** with **`100%` clean recall (`31/31`, exact 95% lower bound `>= 88.8%`)** and **`0/25` false positives** on large clean IP cores. A calibrated ML-then-LLM cascade shows no statistically significant MCC difference (**MCC `0.560`, McNemar `p = 0.115`**, underpowered with 31 clean files) while sending **`68.4%` fewer files** to the LLM (`94/297`), trading `14` fewer missed trojans for `6` Stage-1 false alarms.

---

## 1. Why This Project Exists (Contributions A + B + C)

Standard evaluations on mixed RTL Trojan benchmarks report `97%+` accuracy, but those headline numbers can hide severe dataset shortcuts. This repository audits those shortcuts and measures what survives when every leak is controlled:

### Contribution A — Confound Audit & Controlled Matched-Pairs Benchmark
1. **Source-Class Confound (`92.68%` Oracle):** Out of `396` unified RTL files (`127` Clean, `269` Trojan, `128` core families), `263/269` Trojans come from Zenodo (ChatGPT-4 variants), whereas Alexforencich (`44`) and Secworks (`32`) are 100% clean. A trivial **source-majority rule** (predicting purely from repository origin without reading Verilog) achieves **`92.68%` accuracy (`0.8346` MCC)**, outperforming grouped-CV AdaBoost (`83.84%`, `0.6731` MCC).
2. **Sibling Data Leakage (`8.59`-pt Drop):** Evaluating the exact same TF-IDF + AdaBoost pipeline across `3` seeds drops from **`92.09%` (`0.8158` MCC)** under plain 5-fold CV to **`83.50%` (`0.6721` MCC)** under family-grouped `StratifiedGroupKFold`.
3. **Sanitizer Regex Bug (`74.7%` Keyword Leak):** The baseline `VerilogSanitizer` used `\btrojan\b`, which fails to match compound underscore identifiers (`trojan_activation_counter`, `trojan_activated`). Grepping the sanitized corpus revealed giveaway tokens in **`74.7%` (`201/269`) of Trojan files vs. `0.8%` (`1/127`) of Clean files**.
4. **Matched-Pairs Controls (`N = 297`, `29` Mixed Families):**
   * **Length-Only Control:** Collapses to **`0.0568` MCC** (`95% CI: [-0.0121, 0.1281]`).
   * **Masking Identifiers (`ID_0, ID_1...`) & Constants (`NUM`):** AdaBoost detection survives masking at **`0.4237` MCC** (IDs masked) and **`0.4141` MCC** (IDs + numeric constants masked, `95% CI: [0.2929, 0.5586]`), compared to **`0.5434` MCC** unmasked.
5. **Real Scrubbed Groq LLM (`openai/gpt-oss-120b`, Temperature `0`):**
   * All `32'hDEADBEEF` literals were neutralized to `32'h0000A5A5` and compound `trojan_*`/`trigger_*` identifiers scrubbed to numbered `sig_N` tokens.
   * On `297/297` matched files (`0` parse failures): **`0.5980` MCC**, `92.11%` Balanced Accuracy, `84.21%` Trojan Recall (`224/266`), and `100.0%` Clean Recall (`31/31`, Clopper-Pearson `>= 88.78%`).
   * Pre-scrub leak split: `85.17%` (`178/209`) recall on originally-leaked Trojans vs. `80.70%` (`46/57`) on no-leak Trojans (Fisher `p = 0.4163`).
   * **25-Core Complex Clean IP Check (`12,000` char cap):** **`0/25` false positives** across `14` Alexforencich + `11` Secworks cores (Clopper-Pearson 95% FP upper bound `13.72%`, mean latency `1.77 s/file`).

### Contribution B — Free Line-Level Trojan Localization *(Secondary Result)*
* Extracted exact modified lines across `266` matched clean/trojan pairs using `difflib.SequenceMatcher`, scored lines by Random Forest token importances, and averaged across **`100` randomized tie-breaking shuffles** against an exact **Hypergeometric random-chance baseline**.
* On the `80` subtle Trojans ($\le 30\%$ modified lines): **Top-5** achieves **`77.82%` hit rate vs. `53.83%` random chance** (`+23.99%` net lift, `95% CI: [+10.46%, +37.68%]`). *(Top-1 and Top-3 CIs cross zero; line scoring ran on un-masked text.)*

### Contribution C — Real Calibrated Two-Stage Cascade (`N = 297` Matched)
* Sigmoid-calibrated Stage-1 AdaBoost (`44.5 ms/file` OOF) routes uncertain designs ($T_{\text{low}} \le P < T_{\text{high}}$) to Stage-2 scrubbed `openai/gpt-oss-120b`.

![Real Calibrated Cascade Pareto Curve](code/results/cascade_pareto_curve.png)

| Configuration | Window | MCC | Bal. Acc | Trojan Rec | Clean Rec | FP (FN) | LLM Calls (% Saved) | Measured Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **All-Trojan Baseline** | — | `0.000` | `50.00%` | `100.0%` | `0.0%` | `29 (0)` | `0` (—) | — |
| **ML Only (Calibrated)** | `0.5 / 0.5` | `0.519` | `72.69%` | `96.99%` | `48.39%` | `16 (8)` | `0` (`100.0%`) | `13.2 s` |
| **Narrow Cascade** | `0.4 / 0.6` | `0.543` | `76.78%` | `95.49%` | `58.06%` | `13 (12)` | `37` (`87.5%`) | `60.8 s` |
| **Balanced Cascade** | `0.3 / 0.7` | `0.560` | `85.06%` | `89.47%` | `80.65%` | `6 (28)` | `94` (`68.4%`) | `133.0 s` |
| **Wide Cascade** | `0.2 / 0.8` | `0.592` | `90.01%` | `86.47%` | `93.55%` | `2 (36)` | `157` (`47.1%`) | `212.3 s` |
| **LLM Only (Audit All)** | `0.0 / 1.0` | `0.598` | `92.11%` | `84.21%` | `100.0%` | `0 (42)` | `297` (`0.0%`) | `396.7 s` |

* **McNemar Exact Test (`N = 297`):** Balanced vs. LLM-Only `p = 0.1153` (`14` vs. `6` discordant pairs); family-clustered bootstrap MCC difference `-0.0381` (`95% CI: [-0.1198, +0.0382]`).

---

## 2. Repository Structure

```text
HST_endsem/
├── README.md                                        # Project guide & verified findings (this file)
├── Hardware_Trojan_Detection_in_Open-Source_...pdf  # Reference IEEE Access (2025) paper
└── code/
    ├── requirements.txt                             # Python dependencies
    ├── main.py                                      # Original baseline CLI entrypoint
    ├── data/
    │   ├── download_dataset.py                      # Fetches Zenodo benchmark (DOI 10.5281/zenodo.11035341)
    │   ├── populate_expanded_golden.py              # Adds Alexforencich & Secworks clean IP cores
    │   └── raw/                                     # Golden, Trojan, and Zenodo Verilog RTL files
    ├── src/
    │   ├── preprocessor/sanitizer.py                # Comment stripping & keyword filter
    │   ├── nlp_ml/                                  # Dataset loader & TF-IDF/BoW model training
    │   ├── llm_eval/                                # Prompt templates & baseline evaluator
    │   ├── synthetic_generator/generator.py         # Ollama / Groq Trojan generator
    │   └── visualizer/plot_results.py               # Plotting utilities
    ├── audit_provenance_definitive.py               # Provenance crosstab & source-majority oracle
    ├── audit_sanitization_leakage.py                # Regex leak grep & SHA-256 overlap check
    ├── audit_localization_and_bootstrap.py          # Diff alignment & subtle-trojan localization CIs
    ├── run_comprehensive_controls_and_localization.py # Length, ID/constant masking & 100-shuffle localization
    ├── run_real_llm_eval.py                         # Resumable scrubbed Groq LLM evaluation (matched / all)
    ├── run_fp_check_25_clean.py                     # 25-core complex clean IP false-positive check
    ├── diagnose_gen_failures.py                     # Diagnostic for failed synthetic Trojan generations
    ├── evaluate_real_llm_and_cascade.py             # Master stats, CIs, McNemar tests, cascade & Pareto plot
    ├── presentation/
    │   ├── build_ppt.py                             # Rebuilds the 12-slide presentation from JSON/CSV artifacts
    │   └── HST_Trojan_Detection_Final_v2.pptx       # Final audited 12-slide presentation deck
    └── results/
        ├── definitive_provenance_and_oracle.json    # Exact source x label crosstab & oracle baseline
        ├── cv_protocol_and_auc.json                 # Plain vs. grouped CV & paired bootstrap AUC CIs
        ├── matched_pairs_controls.json              # Pooled-OOF matched controls & 1,000-iter CIs
        ├── matched_pairs_results.csv                # Matched-pairs classifier comparison
        ├── localization_subtle_clustered_ci.json    # Subtle Trojan localization CIs (100 shuffles)
        ├── llm_raw_responses.jsonl                  # Raw Groq API responses (299 HTTP 200 entries)
        ├── fp_check_25_clean.jsonl                  # Raw Groq responses for 25 large clean IP cores
        ├── fp_check_25_clean_summary.json           # 0/25 FP summary & Clopper-Pearson CI
        ├── generation_failure_diagnosis.json        # HTTP 200 refusal diagnosis on 3 failed generations
        ├── real_llm_and_cascade_vector.csv          # Per-file OOF ML probs & real LLM predictions (396 rows)
        ├── real_llm_and_cascade_summary.json        # Complete reconciled metrics, CIs & McNemar tests
        ├── cascade_calibrated_results.csv           # Cascade table across all 6 threshold windows
        └── cascade_pareto_curve.png                 # Dual-panel Pareto & error trade-off plot
```

---

## 3. Reproducing the Pipeline

### 1. Environment Setup
Run commands from the `code/` directory:
```powershell
cd code
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Local Audits & Statistical Re-Evaluation (No API Key Required)
All local audits run directly against the cached raw Groq responses (`code/results/llm_raw_responses.jsonl` and `code/results/fp_check_25_clean.jsonl`):
```powershell
python audit_provenance_definitive.py
python audit_sanitization_leakage.py
python run_comprehensive_controls_and_localization.py
python evaluate_real_llm_and_cascade.py
```

### 3. Re-Running Live Groq API Evaluations *(Optional — Requires `GROQ_API_KEY`)*
Set `GROQ_API_KEY` in your shell environment (never commit `.env` or keys):
```powershell
$env:GROQ_API_KEY = "your_groq_api_key_here"

# Dry run on 10 matched files first
$env:LIMIT = "10"
python run_real_llm_eval.py matched

# Full 297 matched-pairs evaluation (resumable)
Remove-Item Env:LIMIT -ErrorAction SilentlyContinue
python run_real_llm_eval.py matched

# 25-core complex clean IP false-positive check (12,000 char cap)
python run_fp_check_25_clean.py
```

### 4. Rebuilding the Presentation Deck
```powershell
python presentation\build_ppt.py
```
This reads all JSON/CSV artifacts from `code/results/` and generates the 12-slide deck at `code/presentation/HST_Trojan_Detection_Final_v2.pptx`.

---

## 4. Honest Limitations & Future Work
* **Single Trojan Generator:** All `263` Zenodo Trojans originate from ChatGPT-4; non-LLM-written RTL Trojans (e.g., TrustHub) and benign LLM-refactor style controls on the `31` clean matched files remain important next checks.
* **Small Matched Clean Sample:** Only `31` clean designs exist across the `29` matched families, widening clean-recall CIs and leaving McNemar comparisons underpowered.
* **Remaining Unmatched Clean Cores:** `51` of the `76` large `os_*` clean IP cores were not evaluated by the LLM due to Groq's `200k` tokens-per-day cap.
* **Scoped Trojan Generation Refusals:** Testing the `3` failed synthetic Trojan generations (`iscas_c17.v`, `carry_lookahead_adder_32.v`, `iscas_c432.v`) with `diagnose_gen_failures.py` confirmed HTTP `200` `finish_reason="stop"` safety refusals (`"We must refuse."`) for that prompt.
