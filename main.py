"""Command-line entry point. Run `python main.py --help`."""

import argparse
import json
import sys

from htd import config
from htd.sanitizer import LEVELS


def cmd_data(args):
    from htd.dataset import load_dataset, summary
    print(json.dumps(summary(load_dataset(args.level)), indent=2))


def cmd_train_tables(args):
    from htd import ml
    from htd.dataset import load_dataset
    ml.run(load_dataset(args.level), n_splits=args.folds, level=args.level)
    print(f"Saved {config.RESULTS_DIR / 'ml_tables.csv'}")


def cmd_audit(args):
    from htd import audit
    audit.run()
    print(f"Saved {config.RESULTS_DIR / 'audit.json'}")


def cmd_localize(args):
    from htd import localization
    localization.run()
    print(f"Saved {config.RESULTS_DIR / 'localization.json'}")


def cmd_llm(args):
    from htd import llm
    path = args.cache
    if args.collect:
        client = llm.LLMClient(args.provider, args.model)
        path = llm.collect(client, args.strategy, args.level, args.scope,
                           args.limit, pause=args.pause)
    from pathlib import Path
    path = Path(path or config.DEFAULT_LLM_CACHE)
    if args.collect:
        result = llm.evaluate(path, level=args.level)
        from htd.stats import save_json
        output = config.RESULTS_DIR / f"llm_{path.stem}.json"
        save_json(result, output)
    else:
        result = llm.run(path)
        output = config.RESULTS_DIR / "llm.json"
    print(json.dumps(result["all_cached"], indent=2))
    print(f"Saved {output}")


def cmd_cascade(args):
    from pathlib import Path
    from htd import cascade
    cascade.run(Path(args.cache or config.DEFAULT_LLM_CACHE))
    print(f"Saved {config.RESULTS_DIR / 'cascade.json'}")


def cmd_report(args):
    from htd import report
    print(f"Saved {report.build()}")


def cmd_slides(args):
    import runpy
    runpy.run_path(str(config.ROOT / "presentation" / "build_ppt.py"), run_name="__main__")


def cmd_paper(args):
    import runpy
    runpy.run_path(str(config.ROOT / "paper" / "build.py"), run_name="__main__")


def cmd_run_all(args):
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    steps = [
        ("NLP + ML tables", lambda: cmd_train_tables(args)),
        ("Confound audit", lambda: cmd_audit(args)),
        ("Line localisation", lambda: cmd_localize(args)),
        ("LLM results (cached, no API calls)", lambda: _cached_llm()),
        ("Cascade", lambda: _cached_cascade()),
        ("Report", lambda: cmd_report(args)),
        ("Slide deck", lambda: cmd_slides(args)),
    ]
    for number, (title, step) in enumerate(steps, 1):
        print(f"\n=== [{number}/{len(steps)}] {title} ===", flush=True)
        step()


def _cached_llm():
    from htd import llm
    llm.run()


def _cached_cascade():
    from htd import cascade
    cascade.run()


def cmd_scan(args):
    from htd import predict
    result = predict.scan_paths(args.paths, args.level, args.top, args.retrain)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    quality = result["held_out_matched"]
    print(f"Detector: calibrated AdaBoost on TF-IDF, sanitisation '{result['level']}'")
    print(f"Held-out quality on matched families (one CV split): "
          f"clean recall {quality['clean_recall']}%, "
          f"trojan recall {quality['trojan_recall']}%, MCC {quality['mcc']}")
    print("This is a research screening aid. 'not flagged' does not mean the design is safe.\n")
    for item in result["files"]:
        if "error" in item:
            print(f"{item['file']}: ERROR {item['error']}")
            continue
        print(f"{item['file']}: {item['verdict']} "
              f"(trojan probability {item['trojan_probability']:.2f})")
        if item["in_training_data"]:
            print("    note: this design is in the training data, so the score is not a "
                  "test of the detector")
        for line in item["suspicious_lines"]:
            print(f"    line {line['line']:>5}  [{line['score']:.3f}]  {line['text'][:100]}")


def cmd_generate(args):
    from htd import generator
    counts = generator.generate(args.provider, args.model, args.limit, args.max_lines)
    stopped = counts.pop("stopped_early", None)
    print(", ".join(f"{name}: {value}" for name, value in counts.items()))
    if stopped:
        raise RuntimeError(f"Generation stopped early. {stopped}")


def cmd_download(args):
    from htd.download import download
    print(f"{download()} Verilog files available")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hardware Trojan detection in Verilog with NLP, ML and LLMs")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(func=func)
        return sub

    def level_option(sub, default="paper"):
        sub.add_argument("--level", choices=LEVELS, default=default,
                         help=f"sanitisation level (default: {default})")

    sub = add("run-all", cmd_run_all, "reproduce every offline result and the report")
    sub.add_argument("--folds", type=int, default=10, help="folds for the classifier tables")
    sub.set_defaults(level="paper")

    level_option(add("data", cmd_data, "show dataset statistics"))

    sub = add("train", cmd_train_tables, "evaluate all classifiers (paper Tables 2 and 3)")
    level_option(sub)
    sub.add_argument("--folds", type=int, default=10, help="CV folds (default: 10, as in paper)")

    add("audit", cmd_audit, "run the confound audit")
    add("localize", cmd_localize, "evaluate line-level localisation")

    sub = add("llm", cmd_llm, "evaluate cached LLM answers, or --collect new ones")
    sub.add_argument("--collect", action="store_true", help="call the model for uncached files")
    sub.add_argument("--provider", default="ollama", choices=["ollama", "groq", "openai"])
    sub.add_argument("--model")
    sub.add_argument("--strategy", default="security_analyst",
                     choices=["simple", "trusthub", "checklist", "verification_engineer",
                              "security_analyst", "test_engineer", "recorded"])
    sub.add_argument("--scope", default="matched", choices=["matched", "all"])
    sub.add_argument("--limit", type=int, default=0, help="max new requests (0 = no limit)")
    sub.add_argument("--pause", type=float, default=0.0, help="seconds between requests")
    sub.add_argument("--cache", help="cached JSONL to evaluate when not collecting")
    level_option(sub, "masked")

    sub = add("cascade", cmd_cascade, "evaluate the ML-then-LLM cascade")
    sub.add_argument("--cache", help="cached JSONL for stage 2 (must match the 'paper' dataset)")

    add("report", cmd_report, "rebuild figures and results/REPORT.md")
    add("slides", cmd_slides, "rebuild the slide deck (run 'report' first)")
    add("paper", cmd_paper, "rebuild the IEEE paper PDF from results/ (needs LaTeX)")

    sub = add("scan", cmd_scan, "scan Verilog files or folders for suspected trojans")
    sub.add_argument("paths", nargs="+")
    level_option(sub, "paper")
    sub.add_argument("--top", type=int, default=5, help="suspicious lines to show")
    sub.add_argument("--retrain", action="store_true")
    sub.add_argument("--json", action="store_true")

    sub = add("generate", cmd_generate, "create LLM-generated trojan samples from golden designs")
    sub.add_argument("--provider", default="ollama", choices=["ollama", "groq", "openai"])
    sub.add_argument("--model")
    sub.add_argument("--limit", type=int, default=3, help="max new files (0 = no limit)")
    sub.add_argument("--max-lines", type=int, default=250)

    add("download", cmd_download, "re-download the public Zenodo dataset")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
