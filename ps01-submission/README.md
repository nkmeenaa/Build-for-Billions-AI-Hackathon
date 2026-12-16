# Team TB-099 · PS-01 Paycheque Finder

Team ID: `TB-099`

## How to run

```bash
pip install -r requirements.txt
python run.py --input cases.jsonl --output predictions.csv
```

To regenerate the bilingual (English + Hindi) one-screen explanation dashboard (`explanation_screen.html`):

```bash
python explain_ui.py
```

To regenerate the 100 synthetic test cases (`testcases/cases.jsonl`):

```bash
python scripts/generate_cases.py --output testcases/cases.jsonl
```

## What we built

Paycheque Finder (`run.py`) is a deterministic, CPU-only Account Aggregator cashflow and affordability engine for self-employed Indians:

1. **Credit & Confounder Filtering:** Separates true earnings (salary, gig payouts, contractor wages, merchant QR sales, business cash deposits) from supplier refunds/stock returns, NBFC/fintech loan disbursals, own-account self-transfers, round-trip pass-throughs (±3 days, ±3%), cashbacks/reimbursements, and isolated single-month unclassified spikes.
2. **Retail COGS Margin Reconciliation:** Detects wholesale supplier/distributor/mandi inventory debits and estimates net retail profit margin (`1 - COGS/Sales`, clamped to `[0.18, 0.92]`) rather than treating gross turnover as income.
3. **EMI Obligation Detection:** Combines debt-mandate narration patterns (`ACH D-`, `NACH`, `ECS`, `SI/MANDATE`, `CARD/EMI`) with non-EMI exclusions (`SIP`, `LIC`, `CHIT`, `RENT`, `BBPS`) and multi-month structural recurrence clustering.
4. **Seasonality, Thin-Data Mode & Asymmetric FOIR Sizing:** Protects against festival/bimodal spikes (`>1.75x` baseline), handles partial-month truncation (`max_day <= 22`) on non-salary flow income, and sets `max_emi` at `27.5%–28.5%` FOIR with uncertainty-adjusted lower bounds (`>= 90%` coverage target).
5. **Bilingual One-Screen Explanation (`explanation_screen.html`):** Offline English + Hindi UI for borrowers and human reviewers showing relied-upon credits, excluded transactions, detected EMIs, thin-data conclusions, and FOIR justification.

## Data, models and tools used

- **ReBIT Account Aggregator Schema** (public specification, https://api.rebit.org.in/)
- **NPCI UPI Product Statistics** (public ticket-size & volume reference, https://www.npci.org.in/what-we-do/upi/product-statistics)
- **PaySim & PKDD'99 Berka** (public transaction pattern inspiration)
- **Synthetic Generator (`scripts/generate_cases.py`):** 100% synthetic Indian transaction histories generated with Python 3 standard library (`seed=20261216`); zero real financial records used.
- **Model Configuration (`models/estimator_config.json`):** Calibrated rule/statistical thresholds; pure Python 3 standard library runtime (zero network, deterministic).
