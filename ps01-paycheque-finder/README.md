# PS-01 · Paycheque Finder

Estimate a self-employed person's real monthly income from one to six months of transactions, and recommend an
EMI they can afford.

## Input: `cases.jsonl` (one JSON object per line)

```json
{"case_id": "T042-001", "months_available": 4,
 "transactions": [{"date": "2026-08-03", "amount": 1250.00, "direction": "credit",
                   "mode": "UPI", "narration": "UPI/food delivery payout/..."}],
 "truth": {"true_monthly_income": 18400, "existing_emi": 2100}}
```

| Field | Rule |
| --- | --- |
| `case_id` | 1–40 letters, digits, `-` or `_`; unique |
| `months_available` | 1–6; must equal the number of calendar months the transactions cover |
| `transactions[].date` | ISO date, `YYYY-MM-DD` |
| `transactions[].amount` | rupees, greater than 0, at most 2 decimals |
| `transactions[].direction` | `credit` or `debit` |
| `transactions[].mode` | `UPI`, `CASH`, `NEFT`, `IMPS`, `ATM`, `CARD` or `OTHER` |
| `transactions[].narration` | free text, as a bank statement shows it |
| `truth` | your test cases only; removed before `run.py` sees the file |

At least 15 transactions in every month.

## Output: `predictions.csv`

```
case_id,stable_monthly_income,income_lower_bound,existing_emi,max_emi
T042-001,17900.00,14200.00,2100.00,5300.00
```

One row per case, every number 0 or more. `max_emi` is the largest monthly instalment you recommend.

## Your 100 test cases are valid when

100 distinct `case_id`s · no two cases with the same transaction list · `true_monthly_income × months_available` is
at most 1.5 × the case's total credits · `existing_emi` is at most 80% of `true_monthly_income`.

## Score on one case set (0–100)

* over-lend rate: share of cases with `max_emi` above 40% of true income
* under-lend rate: share with `max_emi` below 20% of true income
* coverage: share with true income at or above your `income_lower_bound`
* degradation: your income error (MAPE) on 1–2-month cases minus that on 5–6-month cases, minus 0.10, floored at 0

`score = 100 − 300 × over − 100 × under − 100 × max(0, 0.90 − coverage) − 100 × degradation`, floored at 0.

## Public data to learn from (you generate your own cases)

* ReBIT Account Aggregator specifications, for the shape of a transaction: https://api.rebit.org.in/
* PaySim: https://www.kaggle.com/datasets/ealaxi/paysim1
* PKDD'99 Berka (Czech bank transactions): https://relational.fel.cvut.cz/dataset/Financial
* NPCI UPI statistics, for ticket sizes and volumes: https://www.npci.org.in/what-we-do/upi/product-statistics
* Faker (`en_IN`, `hi_IN` locales) and indic-faker, for Indian names and UPI IDs: https://faker.readthedocs.io/ · https://pypi.org/project/indic-faker/

No real financial records of any person, including your own.

## In this folder

* `sample/cases.jsonl`: 5 invented cases (a delivery rider, a tailor with a festival peak, a shop owner with a
  supplier refund, a seasonal labourer, a salaried worker with weekend rides). Format only; not 100 cases.
* `template/`: a repository you can copy, with a baseline `run.py` that counts every credit as income. Beat it.
