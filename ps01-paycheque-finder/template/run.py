#!/usr/bin/env python3
"""PS-01 Paycheque Finder: BASELINE entry from the starter kit.

It only shows the input and output format. It treats every credit as income and guesses EMIs from narrations,
which is exactly the kind of shortcut the hidden cases punish. Replace it with your own estimator.

    python run.py --input cases.jsonl --output predictions.csv
"""
import argparse
import csv
import json
import re
import statistics
from collections import defaultdict

EMI_WORDS = re.compile(r'\b(EMI|NACH|ACH D-)', re.I)


def estimate(case):
    credits = defaultdict(float)
    emis = defaultdict(float)
    for t in case['transactions']:
        month = t['date'][:7]
        if t['direction'] == 'credit':
            credits[month] += t['amount']
        elif EMI_WORDS.search(t['narration']):
            emis[month] += t['amount']
    monthly = sorted(credits.values()) or [0.0]
    stable = statistics.median(monthly)
    lower = min(monthly) * 0.8
    emi = statistics.median(list(emis.values())) if emis else 0.0
    max_emi = max(0.0, 0.30 * stable)
    return stable, lower, emi, max_emi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True)
    ap.add_argument('--output', required=True)
    a = ap.parse_args()
    with open(a.input, encoding='utf-8') as f, open(a.output, 'w', newline='', encoding='utf-8') as out:
        w = csv.writer(out)
        w.writerow(['case_id', 'stable_monthly_income', 'income_lower_bound', 'existing_emi', 'max_emi'])
        for line in f:
            if line.strip():
                case = json.loads(line)
                w.writerow([case['case_id']] + ['%.2f' % v for v in estimate(case)])


if __name__ == '__main__':
    main()
