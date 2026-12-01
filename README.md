# Hardware Trojan Detection in Open-Source Hardware Designs

Detects hardware Trojans in Verilog source code with NLP + classical machine learning and
with LLMs, and audits how much of each score really comes from Trojan logic.

Based on V. T. Hayashi and W. V. Ruggiero, *Hardware Trojan Detection in Open-Source Hardware
Designs Using Machine Learning*, IEEE Access, vol. 13, 2025
([PDF](docs/Hardware_Trojan_Detection_in_Open-Source_Hardware_Designs_Using_Machine_Learning.pdf)).
This is a partial replication on a smaller dataset, not a reproduction of the paper's numbers.

## Quick start

Needs Python 3.10 or newer (tested with 3.11 on Windows).

```powershell
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

python main.py scan path\to\design.v     # screen your own Verilog
python main.py run-all                   # rebuild results, report and slides (about 10 min)
python -m pytest                         # tests
```

`run-all` works offline: the LLM results are replayed from recorded API responses.

## Results

The write-up is the six-page IEEE-format
[paper](paper/HST_Trojan_Detection_IEEE.pdf). Full tables are in
[results/REPORT.md](results/REPORT.md) and the slides are in
[presentation/](presentation/). Headline numbers (MCC is the Matthews correlation
coefficient: 1 is perfect, 0 is no better than guessing):

| Question | Result |
|---|---|
| Best classifier, paper's cross-validation protocol (all 396 designs) | 94.2% accuracy (AdaBoost, Bag of Words) |
| Best classifier when design families are kept together | 86.4% accuracy (AdaBoost, Bag of Words) |
| A rule that only knows which repository a file came from | 93.2% accuracy, MCC 0.85 |
| Matched families, paper's word filter (AdaBoost, mean of 10 splits) | MCC 0.40 |
| Matched families, all names and numbers masked | MCC 0.24 |
| Matched families, code length only | MCC 0.03 |
| LLM `gpt-oss-120b` on matched families (recorded run, scrubbed code) | MCC 0.60, no false positives, 84.2% Trojan recall |

### What this means

- **Full-dataset accuracy is misleading.** Most clean files and almost all Trojans come from
  different repositories. Knowing only the repository (93.2%) beats every model that reads
  the code when design families are kept together (86.4% at best).
- **Testing on sibling variants inflates scores.** Splitting variants of one design across
  training and test folds adds about 9 accuracy points.
- **Naming hints matter.** MCC falls from 0.40 to 0.24 when names and numbers are masked.
  Some signal remains, well above the length-only control, but it is weak.
- **Removing giveaway words can add new hints.** The `scrubbed` level writes placeholders
  (`sig_1`, `aux_sig`, `32'h0000A5A5`) that appear in 213 of 269 Trojan files and 2 of 127
  clean files. It scores higher (MCC 0.57) than the paper's filter for that reason. The
  recorded LLM run saw this version, so its score may benefit too.
- **The matched comparison is small.** It has only 32 clean designs, so scores move a lot
  with the data split. This is why the audit averages 10 splits and reports intervals.

## Commands

| Command | What it does |
|---|---|
| `python main.py data` | Dataset statistics |
| `python main.py train` | All 14 classifiers, BoW and TF-IDF, both CV protocols (paper Tables 2 and 3) |
| `python main.py audit` | Confound audit |
| `python main.py localize` | Rank suspicious lines and score against golden-file diffs |
| `python main.py llm` | Evaluate recorded LLM responses |
| `python main.py cascade` | ML screens first, the LLM reviews uncertain files |
| `python main.py report` / `slides` | Rebuild the report and figures / the slide deck |
| `python main.py paper` | Rebuild the IEEE paper (needs LaTeX) |
| `python main.py scan <files or folders>` | Train (first time) and scan `.v` / `.sv` files |
| `python main.py generate` | Ask an LLM to create Trojan training samples from golden designs |
| `python main.py download` | Re-download the public Zenodo dataset |

`python main.py <command> --help` lists the options.

### Sanitisation levels (`--level`)

| Level | Removes |
|---|---|
| `comments` | Comments and blank lines |
| `paper` (default) | Also the stand-alone words the paper filters (`trojan`, `trigger`, `payload`, ...) |
| `scrubbed` | Also any identifier containing such a word, and `DEADBEEF` constants |
| `masked` | All identifier names and numbers |

## Scanning your own design

```text
> python main.py scan data\raw\trojans\riscv_alu_infected.v
...: SUSPICIOUS (trojan probability 0.92)
    note: this design is in the training data, so the score is not a test of the detector
    line    10  [0.253]  wire backdoor_cond = (a == 32'hDEADBEEF) && (b == 32'h1337C0DE);
```

The scanner is a research demonstration, **not a security tool**. On held-out families it
misses some Trojans and flags many clean designs (the exact rates are printed with every
scan), and its line ranking is only a hint. A design that is "not flagged" is not verified.

## Running new LLM experiments

Copy `.env.example` to `.env` and add a key, or run [Ollama](https://ollama.com) locally.

```powershell
# Local model, 20 designs, fully masked code
python main.py llm --collect --provider ollama --model qwen2.5:3b --limit 20

# Groq, TrustHub prompt, all matched designs (resumes where it stopped)
python main.py llm --collect --provider groq --strategy trusthub --pause 2
```

Strategies: `simple`, `trusthub`, `checklist`, `verification_engineer`, `security_analyst`,
`test_engineer` (paper Appendix A, partly condensed) and `recorded` (the prompt used for the
committed responses). New responses go to `data/llm_cache/` and results to
`results/llm_<run>.json`; the committed results are not overwritten. New collection sends
the sanitised Verilog to the chosen provider.

## Project layout

```text
main.py                 command-line entry point
htd/
  sanitizer.py          comment removal, filtering, masking
  dataset.py            loading, labels, de-duplication, families, golden pairs
  ml.py                 features, 14 classifiers, cross-validation
  audit.py              provenance, leakage and matched-family controls
  localization.py       line-level ranking
  llm.py, prompts.py    LLM clients, response cache, prompt strategies
  cascade.py            ML-then-LLM routing
  predict.py            train a detector and scan files
  generator.py          LLM-based sample generation
  stats.py, report.py   metrics, intervals, figures, report
data/                   Verilog dataset and recorded LLM responses (see data/README.md)
results/                generated tables, figures and report
paper/                  IEEE paper: LaTeX source, asset script and PDF
presentation/           slide builder and generated deck
tests/                  pytest suite
docs/                   the reference paper
```

## Differences from the paper and limitations

- 396 unique designs here; the paper used 3,808 samples that are not all public.
- LLM-embedding classifiers (V-Gen, CodeGen, OLMo, GPT-2) are not implemented.
- PyCaret is replaced by scikit-learn, XGBoost and LightGBM with mostly default settings.
- The recorded LLM run covers 299 designs with one short prompt, not the paper's Llama
  models or six prompt strategies.
- Cascade thresholds are not tuned on a separate split, and its results use a single split.
- Generated Trojans are checked textually only, not by simulation.

## Responsible use

The generator reproduces the paper's data-augmentation step for training and evaluating
detectors. Use it only for research and teaching, on designs you are allowed to modify.
