from src.nlp_ml.dataset_loader import load_combined_dataset
import pandas as pd

df = load_combined_dataset()
print('=== DATASET SUMMARY ===')
print(f'Total samples: {len(df)}')
clean_count = (df['label'] == 0).sum()
trojan_count = (df['label'] == 1).sum()
print(f'Clean (Golden) samples: {clean_count}')
print(f'Trojan-infected samples: {trojan_count}')
print(f'Unique hardware core groups: {df["group"].nunique()}')

g = df.groupby('group')['label'].agg(
    total='count',
    trojan=lambda x: (x == 1).sum(),
    clean=lambda x: (x == 0).sum()
)

mixed = g[(g['clean'] > 0) & (g['trojan'] > 0)]
clean_only = g[(g['clean'] > 0) & (g['trojan'] == 0)]
trojan_only = g[(g['clean'] == 0) & (g['trojan'] > 0)]

print(f'\nMixed groups (contain BOTH Clean and Trojan variants): {len(mixed)}')
print(f'Clean-only groups: {len(clean_only)}')
print(f'Trojan-only groups: {len(trojan_only)}')

print('\nTop 15 hardware core families:')
print(g.sort_values(by='total', ascending=False).head(15).to_string())

# Check code lengths
df['char_len'] = df['code'].str.len()
df['lines'] = df['code'].str.count('\n')
print('\nCode size statistics:')
print('Clean designs - Mean chars:', int(df[df['label']==0]['char_len'].mean()), 'Mean lines:', int(df[df['label']==0]['lines'].mean()))
print('Trojan designs - Mean chars:', int(df[df['label']==1]['char_len'].mean()), 'Mean lines:', int(df[df['label']==1]['lines'].mean()))
