# Team TB-099 · PS-01 Paycheque Finder

Team ID: TB-099

## How to run

```bash
pip install -r requirements.txt
python run.py --input cases.jsonl --output predictions.csv
```

## What we built

(Pipeline summary — to be finalized after estimator implementation.)

## Data, models and tools used

- ReBIT Account Aggregator Transaction Schema (public specification)
- NPCI UPI Product Statistics (ticket size and volume calibration)
- Synthetic Indian bank narration & transaction generator (`scripts/generate_cases.py`, deterministic seed)
