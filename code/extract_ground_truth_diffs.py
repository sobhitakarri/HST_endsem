"""
Module B1: Ground-Truth Line Diff Extractor
Iterates over matched pairs (clean file vs sibling trojan variants).
Computes exact line diffs using Python's difflib.
Produces ground-truth line-level annotations:
For each trojan file, records:
- core family group
- clean file path & trojan file path
- inserted/modified line numbers in the trojan file
- ground-truth trojan code snippets
"""

import difflib
import json
from pathlib import Path
import re
import pandas as pd
from src.nlp_ml.dataset_loader import load_combined_dataset

df = load_combined_dataset()

# Clean code without comments
def strip_comments(text):
    text = re.sub(r'/\*[\s\S]*?\*/', '', text)
    text = re.sub(r'//.*', '', text)
    return text

# Identify clean files by group
clean_files = df[df['label'] == 0].set_index('group')['code'].to_dict()
clean_filenames = df[df['label'] == 0].set_index('group')['filename'].to_dict()

trojan_df = df[df['label'] == 1].copy()

diff_records = []
total_trojan_files = 0
matched_pairs_found = 0

for _, row in trojan_df.iterrows():
    grp = row['group']
    if grp in clean_files:
        matched_pairs_found += 1
        clean_code = clean_files[grp]
        trojan_code = row['code']
        
        clean_lines = [l.strip() for l in clean_code.splitlines()]
        trojan_lines = [l.strip() for l in trojan_code.splitlines()]
        
        # Use SequenceMatcher to find modified / inserted lines in the trojan code
        matcher = difflib.SequenceMatcher(None, clean_lines, trojan_lines)
        modified_line_indices = []
        modified_line_texts = []
        
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag in ('insert', 'replace'):
                for idx in range(j1, j2):
                    line_text = trojan_lines[idx]
                    if line_text:  # ignore empty lines
                        modified_line_indices.append(idx + 1) # 1-based indexing
                        modified_line_texts.append(line_text)
                        
        diff_records.append({
            'group': grp,
            'trojan_filename': row['filename'],
            'clean_filename': clean_filenames[grp],
            'trojan_total_lines': len(trojan_lines),
            'ground_truth_modified_line_count': len(modified_line_indices),
            'ground_truth_line_numbers': modified_line_indices,
            'ground_truth_snippets': modified_line_texts[:5]  # sample of up to 5 lines
        })

print(f"Total Trojan files examined: {len(trojan_df)}")
print(f"Matched Trojan files with golden base in dataset: {matched_pairs_found}")

diff_df = pd.DataFrame(diff_records)
print("\nSample ground truth diff records:")
print(diff_df[['group', 'trojan_filename', 'trojan_total_lines', 'ground_truth_modified_line_count']].head(10))

Path("results").mkdir(exist_ok=True)
diff_df.to_json("results/ground_truth_diff_labels.json", orient="records", indent=2)
print("\n[Done] Saved ground-truth diff labels to results/ground_truth_diff_labels.json")
