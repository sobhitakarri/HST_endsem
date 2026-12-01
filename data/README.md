# Data

## `raw/` - Verilog designs

| Folder | Label | Origin |
|---|---|---|
| `zenodo/` | clean, or trojan if the name ends in `_T<n>` | Hayashi & Ruggiero, *Hardware Trojan Dataset of RISC-V and Web3 Generated with ChatGPT-4*, DOI [10.5281/zenodo.11035341](https://doi.org/10.5281/zenodo.11035341). RISC-V, miner and wallet designs. |
| `golden/` | clean | Open-source cores (`os_*`) and small hand-written or AI-written designs. See [golden/SOURCES.md](raw/golden/SOURCES.md). |
| `trojans/` | trojan | Hand-written seed Trojans. `python main.py generate` adds `<design>_T<n>.v` files here. |

The loader strips comments and removes duplicate files (425 files give 396 unique designs).
A design "family" is its file name without the variant suffix; all variants of a family stay
in the same cross-validation fold.

Third-party Verilog keeps its original licence. Check the source repository before
redistributing it.

## `llm_cache/` - recorded LLM responses

Real Groq API responses from `openai/gpt-oss-120b`, one JSON object per line. They let the
LLM and cascade results be reproduced without an API key. Do not edit them by hand.

| File | Contents |
|---|---|
| `gpt-oss-120b__security_analyst_v1.jsonl` | 299 designs (297 in matched families, 2 others). Prompt: the `recorded` strategy. Input: `scrubbed` code, up to 20,000 characters. |
| `gpt-oss-120b__fp_check_25_clean.jsonl` | 25 large clean cores, same prompt, input capped at 12,000 characters. |

Each record is matched to a design by file name and a hash of its `paper`-level code, so
editing a Verilog file invalidates its cached answer.

New runs are written to separate files named `<model>__<strategy>__<level>.jsonl`.
