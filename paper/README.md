# IEEE paper

[HST_Trojan_Detection_IEEE.pdf](HST_Trojan_Detection_IEEE.pdf) - six pages, IEEE conference
format.

```powershell
python main.py paper      # needs pdflatex and bibtex (MiKTeX or TeX Live)
```

| File | Purpose |
|---|---|
| `main.tex` | Text, diagrams and layout. Edit author affiliation near the top. |
| `refs.bib` | Bibliography |
| `make_assets.py` | Builds charts, tables and every in-text result from `../results/` |
| `generated/` | Output of `make_assets.py`; do not edit by hand |
| `build.py` | Runs the asset script and LaTeX |

Before submitting: confirm the author order, add surnames or initials if required, check the
venue's rules on page length and AI-assistance disclosure, and read the whole paper.

## Bundled third-party files

`IEEEtran.cls`, `IEEEtran.bst` (Michael Shell), `cite.sty` (Donald Arseneau) and the `*.fd`
font definitions (PSNFSS) are unmodified copies from [CTAN](https://ctan.org) under their own
licences (see the file headers). They are included so the paper builds without extra
package downloads.
