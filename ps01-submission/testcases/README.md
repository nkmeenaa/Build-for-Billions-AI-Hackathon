# PS-01 Synthetic Test Cases (Team TB-099)

We generated 100 deterministic synthetic cases (`seed=20261216`) in ReBIT Account Aggregator transaction shape using `scripts/generate_cases.py`, calibrated to NPCI UPI ticket-size patterns across 1–6 calendar months (16–17 cases per month count, ≥15 transactions/month).

## Borrower Archetypes (8 types)
- **Gig / Delivery / Cab Rider (15):** Weekly IMPS/NEFT platform payouts, occasional surge bonuses, fuel-heavy UPI debits.
- **Kirana / Retail Shop Owner (15):** Daily merchant QR UPI sales and branch cash deposits balanced against wholesale distributor COGS debits (`WHOLESALE`, `SUPPLIER`) and non-income `DISTRIBUTOR REFUND/STOCK RETURN` credits.
- **Tailor / Artisan (13):** Irregular customer UPI receipts and cash deposits with 1.65×–2.25× Sep–Nov festival peaks above sustainable baseline income.
- **Seasonal / Daily-Wage Labourer (12):** Contractor wage credits (`UPI`/`IMPS`) with sporadic multi-week work gaps.
- **Salaried + Side-Gig (12):** Fixed monthly NEFT salary plus variable weekend rides or tuition UPI income.
- **Freelancer / Tutor (11):** Irregular client retainers plus non-income client expense reimbursements.
- **Micro-Vendor / Street Food (11):** High-frequency small-ticket UPI sales and micro-ATM cash deposits offset by raw-material mandi purchases.
- **Credit-Trap Earner (11):** Core earners with heavy confounding non-income credits and disguised EMIs.

## Realism & Traps
Every case embeds realistic Indian living debits (kirana, petrol, tea, medical, BBPS utilities, ATM, rent) and tests judgement calls: non-income credits (own-account self-transfers, P2P borrows/splits, NBFC loan disbursals, cashbacks), disguised EMIs (`ACH D-`, `NACH`, `ECS`, `SI/MANDATE`, `CARD/EMI`, `UPI/AUTO DEBIT`) alongside non-EMI recurring lookalikes (`SIP`, `LIC`, `CHIT`), and partial-month cutoffs (days 17–23) in thin-data cases.
