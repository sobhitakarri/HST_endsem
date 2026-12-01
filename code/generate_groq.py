"""Generate matched Trojan twins for golden designs with a Groq model.
Usage: python generate_groq.py --limit 3        (test)
       python generate_groq.py --limit 0        (all; resumable, stops at daily limit)
"""
import argparse
from src.synthetic_generator.generator import GroqTrojanGenerator

ap = argparse.ArgumentParser()
ap.add_argument("--model", default="openai/gpt-oss-120b")
ap.add_argument("--limit", type=int, default=3)
ap.add_argument("--max-lines", type=int, default=250)
a = ap.parse_args()
GroqTrojanGenerator(model_name=a.model).generate_missing(limit=a.limit, max_lines=a.max_lines)
