#!/usr/bin/env python3
"""Deterministic synthetic PS-01 test-case generator for Team TB-099.

Generates 100 realistic Indian self-employed transaction histories in ReBIT AA-like
format across 8 borrower archetypes, calibrated to NPCI UPI ticket-size patterns
and varied confounding phenomena (supplier refunds, pass-through COGS, loan
disbursals, self-transfers, P2P loans, festival peaks, disguised EMIs, and
partial-month / thin-data histories).

Usage:
    python3 scripts/generate_cases.py --output testcases/cases.jsonl
"""
import argparse
import calendar
import datetime as dt
import json
import os
import random
from collections import defaultdict

SEED = 20261216

INDIAN_FIRST = [
    "Ramesh", "Suresh", "Mahesh", "Rajesh", "Anil", "Sunil", "Vikram", "Deepak",
    "Manoj", "Sanjay", "Amit", "Rohit", "Prakash", "Ashok", "Dinesh", "Kiran",
    "Pooja", "Sunita", "Anita", "Kavita", "Meena", "Rekha", "Geeta", "Suman",
    "Farhan", "Imran", "Salman", "Arjun", "Karthik", "Ravi", "Nitin", "Harish",
]
INDIAN_LAST = [
    "Sharma", "Verma", "Gupta", "Yadav", "Patel", "Singh", "Kumar", "Das",
    "Joshi", "Mishra", "Chauhan", "Nair", "Reddy", "Kulkarni", "Khan", "Ansari",
]
UPI_HANDLES = ["@okaxis", "@okicici", "@ybl", "@ibl", "@paytm", "@oksbi"]

LIVING_MERCHANTS = [
    ("UPI/KIRANA STORE/", (35, 420), "UPI"),
    ("UPI/VEG VENDOR/", (20, 220), "UPI"),
    ("UPI/TEA STALL/", (15, 140), "UPI"),
    ("UPI/PETROL PUMP/", (90, 550), "UPI"),
    ("UPI/MEDICAL HALL/", (45, 650), "UPI"),
    ("UPI/AUTO FARE/", (25, 260), "UPI"),
    ("UPI/MOBILE RECHARGE/", (149, 399), "UPI"),
    ("UPI/ELECTRICITY BILL/BBPS", (320, 1450), "UPI"),
    ("UPI/MILK DAIRY/", (30, 180), "UPI"),
    ("ATM WDL/SELF/", (500, 3000), "ATM"),
]

EMI_TEMPLATES = [
    ("OTHER", "ACH D- {lender}-EMI-{ref}"),
    ("OTHER", "NACH/DR/{lender}/LOAN EMI"),
    ("OTHER", "ECS/{lender}/INSTALMENT"),
    ("NEFT", "SI/MANDATE/{lender} LOAN REPAY"),
    ("UPI", "UPI/AUTO DEBIT/{lender} EMI"),
    ("CARD", "CARD/EMI INSTALLMENT/{lender}"),
]

EMI_LENDERS = [
    "SMALL FINANCE LTD", "BAJAJ FINSERV", "CHOLA FIN", "MUTHOOT FIN",
    "TVS CREDIT", "HOME CREDIT", "UJJIVAN SFB", "IIFL FINANCE",
    "TRUE CREDITS", "KREDITBEE", "LNT FINANCE", "HERO FINCORP",
]


def r2(x):
    return round(float(x), 2)


def rand_upi_handle(rng, prefix=None):
    name = (prefix or rng.choice(INDIAN_FIRST)).lower()
    suffix = rng.randint(11, 99)
    return f"{name}{suffix}{rng.choice(UPI_HANDLES)}"


def rand_date_in_month(rng, year, month, max_day=None):
    last_day = calendar.monthrange(year, month)[1]
    hi = min(last_day, max_day) if max_day else last_day
    day = rng.randint(1, max(1, hi))
    return dt.date(year, month, day)


def month_sequence(end_year, end_month, count):
    ym = end_year * 12 + (end_month - 1)
    seq = []
    for offset in range(count - 1, -1, -1):
        val = ym - offset
        y, m0 = divmod(val, 12)
        seq.append((y, m0 + 1))
    return seq


def add_living_debits(rng, txns, year, month, monthly_income, max_day=None, min_txns=14, fuel_heavy=False):
    n = rng.randint(min_txns, min_txns + 10)
    scale = max(0.65, min(1.8, monthly_income / 18000.0))
    for _ in range(n):
        if fuel_heavy and rng.random() < 0.30:
            tpl, (lo, hi), mode = ("UPI/PETROL PUMP/", (120, 620), "UPI")
        else:
            tpl, (lo, hi), mode = rng.choice(LIVING_MERCHANTS)
        d = rand_date_in_month(rng, year, month, max_day)
        if mode == "ATM":
            amt = float(rng.choice([500, 1000, 1500, 2000]))
            narration = f"{tpl}{rng.randint(100000, 999999)}"
        elif "BBPS" in tpl:
            amt = r2(rng.uniform(lo, hi) * (0.8 + 0.2 * scale))
            narration = f"{tpl}/{rng.randint(10000, 99999)}"
        else:
            amt = r2(rng.uniform(lo, hi) * (0.75 + 0.25 * scale))
            narration = f"{tpl}{rng.randint(100000, 999999)}"
        txns.append({
            "date": d.isoformat(),
            "amount": max(10.0, amt),
            "direction": "debit",
            "mode": mode,
            "narration": narration,
        })


def add_fixed_obligations(rng, txns, months, emi_specs, rent_amt, extra_non_emi_recurring, partial_last_cutoff=None):
    """Add true EMIs, rent, and non-EMI recurring debits (SIP/LIC/Chit)."""
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        if rent_amt > 0:
            rday = min(rng.choice([1, 2, 3, 5, 7]), cutoff)
            txns.append({
                "date": dt.date(y, m, rday).isoformat(),
                "amount": r2(rent_amt),
                "direction": "debit",
                "mode": "UPI",
                "narration": f"UPI/HOUSE RENT/landlord{rng.randint(1,9)}@okaxis" if idx == 0 else "UPI/HOUSE RENT/landlord@okaxis",
            })
        for spec in emi_specs:
            eday = spec["day"]
            if eday <= cutoff:
                txns.append({
                    "date": dt.date(y, m, eday).isoformat(),
                    "amount": r2(spec["amount"]),
                    "direction": "debit",
                    "mode": spec["mode"],
                    "narration": spec["narration"],
                })
        for rec in extra_non_emi_recurring:
            rday = min(rec["day"], cutoff)
            txns.append({
                "date": dt.date(y, m, rday).isoformat(),
                "amount": r2(rec["amount"]),
                "direction": "debit",
                "mode": rec["mode"],
                "narration": rec["narration"],
            })


def make_emi_specs(rng, true_income, force_emi=None):
    if force_emi is False:
        return [], 0.0
    if force_emi is None and rng.random() < 0.35:
        return [], 0.0
    count = 2 if (true_income >= 22000 and rng.random() < 0.30) else 1
    total = 0.0
    specs = []
    used_lenders = set()
    max_total = 0.42 * true_income
    for k in range(count):
        lender = rng.choice([x for x in EMI_LENDERS if x not in used_lenders])
        used_lenders.add(lender)
        mode, fmt = rng.choice(EMI_TEMPLATES)
        raw = rng.uniform(0.06, 0.22) * true_income
        amt = round(raw / 50.0) * 50.0
        amt = max(550.0, min(amt, max_total - total - (200.0 if k == 0 and count == 2 else 0.0)))
        if amt < 500:
            continue
        total += amt
        specs.append({
            "day": rng.choice([3, 5, 7, 10, 12, 15]),
            "amount": amt,
            "mode": mode,
            "narration": fmt.format(lender=lender, ref=f"{rng.randint(100,999)}"),
        })
    return specs, r2(total)


def make_non_emi_recurring(rng, true_income):
    """Lookalike recurring debits (SIP, LIC, Chit fund) that are NOT loan EMIs."""
    items = []
    if rng.random() < 0.40:
        kind = rng.choice(["SIP", "LIC", "CHIT"])
        amt = round(rng.uniform(0.04, 0.12) * true_income / 100.0) * 100.0
        amt = max(500.0, amt)
        if kind == "SIP":
            items.append({
                "day": rng.choice([8, 14, 18]),
                "amount": amt,
                "mode": "OTHER",
                "narration": "ACH D- SBI MUTUAL FUND SIP",
            })
        elif kind == "LIC":
            items.append({
                "day": rng.choice([9, 16, 21]),
                "amount": amt,
                "mode": "UPI",
                "narration": "UPI/LIC PREMIUM/POLICY",
            })
        else:
            items.append({
                "day": rng.choice([11, 20]),
                "amount": amt,
                "mode": "UPI",
                "narration": "UPI/CHIT COMMITTEE/MONTHLY",
            })
    return items


def add_confounding_credits(rng, txns, months, true_income, trap_level="normal", partial_last_cutoff=None):
    """Inject realistic non-income credits (self-transfers, P2P loans, loan disbursals, cashbacks)."""
    added = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        p_mult = 1.8 if trap_level == "heavy" else 1.0

        # Own-account self-transfer
        if rng.random() < min(0.85, 0.25 * p_mult):
            amt = r2(round(rng.uniform(0.15, 0.55) * true_income / 100.0) * 100.0)
            d = rand_date_in_month(rng, y, m, cutoff)
            nar = rng.choice([
                "UPI/SELF TRANSFER/OWN AC",
                "IMPS/OWN ACCOUNT TRF/SAVINGS",
                "NEFT/SELF TRF/HDFC TO SBI",
            ])
            mode = "UPI" if nar.startswith("UPI") else ("IMPS" if nar.startswith("IMPS") else "NEFT")
            txns.append({"date": d.isoformat(), "amount": amt, "direction": "credit", "mode": mode, "narration": nar})
            added.append(("self_transfer", amt))

        # Friend/family P2P borrow or split reimbursement
        if rng.random() < min(0.85, 0.30 * p_mult):
            friend = rng.choice(INDIAN_FIRST)
            amt = r2(rng.uniform(350, min(6500, 0.35 * true_income)))
            d = rand_date_in_month(rng, y, m, cutoff)
            nar = rng.choice([
                f"UPI/P2P/{friend.upper()} LOAN HELP",
                f"UPI/{rand_upi_handle(rng, friend)}/UDHAAR RETURN",
                f"UPI/{rand_upi_handle(rng, friend)}/DINNER SPLIT",
            ])
            txns.append({"date": d.isoformat(), "amount": amt, "direction": "credit", "mode": "UPI", "narration": nar})
            added.append(("p2p", amt))

        # One-off fintech/NBFC loan disbursal (never repeat in every month; max once in case)
        if trap_level == "heavy" and idx == 0 and rng.random() < 0.65:
            amt = r2(round(rng.uniform(0.6, 1.4) * true_income / 500.0) * 500.0)
            d = rand_date_in_month(rng, y, m, min(15, cutoff))
            nar = rng.choice([
                "IMPS/FINTECH LOAN DISBURSAL/REF",
                "NEFT/NBFC PERSONAL LOAN CREDIT",
                "IMPS/INSTANT LOAN DISB/TRUECRED",
            ])
            mode = "IMPS" if nar.startswith("IMPS") else "NEFT"
            txns.append({"date": d.isoformat(), "amount": amt, "direction": "credit", "mode": mode, "narration": nar})
            added.append(("loan_disbursal", amt))

        # Small cashback / bank interest
        if rng.random() < 0.35:
            amt = r2(rng.choice([15.0, 29.0, 50.0, 75.0, 120.0, rng.uniform(18, 95)]))
            d = rand_date_in_month(rng, y, m, cutoff)
            nar = rng.choice(["UPI/CASHBACK REWARD/PAY", "NEFT/SAVINGS BANK INTEREST"])
            mode = "UPI" if nar.startswith("UPI") else "OTHER"
            txns.append({"date": d.isoformat(), "amount": amt, "direction": "credit", "mode": mode, "narration": nar})
            added.append(("cashback", amt))
    return added


# ------------------------------------------------------------------ Archetype builders

def build_gig_rider(rng, months, partial_last_cutoff):
    true_inc = round(rng.uniform(12500, 29000) / 100.0) * 100.0
    platform = rng.choice(["FOOD DELIVERY PAYOUT", "RIDE AGGREGATOR PAYOUT", "PARCEL COURIER SETTLEMENT"])
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        weeks = [2, 9, 16, 23] if cutoff >= 23 else [2, 9, 16]
        weekly_base = true_inc / 4.0
        for w_i, day in enumerate(weeks, 1):
            if day > cutoff:
                continue
            amt = r2(weekly_base * rng.uniform(0.84, 1.16))
            mode = rng.choice(["IMPS", "NEFT"]) if w_i == 1 else "IMPS"
            txns.append({
                "date": dt.date(y, m, day).isoformat(),
                "amount": amt,
                "direction": "credit",
                "mode": mode,
                "narration": f"{mode}/{platform}/WK{w_i}",
            })
        # Occasional rain/festival incentive
        if rng.random() < 0.25 and cutoff >= 20:
            txns.append({
                "date": dt.date(y, m, min(26, cutoff)).isoformat(),
                "amount": r2(rng.uniform(450, 1400)),
                "direction": "credit",
                "mode": "IMPS",
                "narration": f"IMPS/{platform}/SURGE BONUS",
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=15, fuel_heavy=True)
    return txns, true_inc, {"fuel_heavy": True}


def build_kirana_shop(rng, months, partial_last_cutoff):
    # Net monthly income is ~22-35% margin on gross sales; wholesale debits + supplier refunds appear!
    true_inc = round(rng.uniform(18000, 52000) / 100.0) * 100.0
    margin = rng.uniform(0.24, 0.36)
    gross_sales = true_inc / margin
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        frac = cutoff / float(calendar.monthrange(y, m)[1])
        target_gross = gross_sales * frac * rng.uniform(0.92, 1.08)

        # UPI QR settlements + cash deposit
        cash_share = rng.uniform(0.18, 0.32)
        qr_total = target_gross * (1.0 - cash_share)
        n_qr = max(8, int(round(14 * frac)))
        qr_weights = [rng.uniform(0.6, 1.5) for _ in range(n_qr)]
        wsum = sum(qr_weights)
        for w in qr_weights:
            amt = r2(qr_total * (w / wsum))
            d = rand_date_in_month(rng, y, m, cutoff)
            txns.append({
                "date": d.isoformat(),
                "amount": amt,
                "direction": "credit",
                "mode": "UPI",
                "narration": rng.choice(["UPI/QR SALE/MERCHANT", "UPI/BHARATPE SETTLEMENT", "UPI/SHOP QR/CUSTOMER"]),
            })
        # Cash deposit
        cash_amt = r2(target_gross * cash_share)
        txns.append({
            "date": dt.date(y, m, min(25, cutoff)).isoformat(),
            "amount": cash_amt,
            "direction": "credit",
            "mode": "CASH",
            "narration": "CASH DEPOSIT/SELF BRANCH",
        })

        # Wholesale supplier inventory purchases (COGS)
        cogs = target_gross * (1.0 - margin) * rng.uniform(0.92, 1.06)
        n_sup = rng.randint(2, 4)
        for s_i in range(n_sup):
            d = rand_date_in_month(rng, y, m, cutoff)
            txns.append({
                "date": d.isoformat(),
                "amount": r2(cogs / n_sup * rng.uniform(0.85, 1.15)),
                "direction": "debit",
                "mode": rng.choice(["NEFT", "IMPS", "UPI"]),
                "narration": rng.choice([
                    "NEFT/WHOLESALE FMCG DISTRIBUTOR",
                    "IMPS/KIRANA STOCK SUPPLIER",
                    "UPI/MANDI TRADER/STOCK PURCHASE",
                ]),
            })

        # Non-income supplier stock-return refund trap!
        if rng.random() < 0.85:
            ref_amt = r2(rng.uniform(0.25, 0.70) * true_inc)
            txns.append({
                "date": dt.date(y, m, min(12, cutoff)).isoformat(),
                "amount": ref_amt,
                "direction": "credit",
                "mode": rng.choice(["NEFT", "IMPS"]),
                "narration": rng.choice([
                    "NEFT/DISTRIBUTOR REFUND/STOCK RETURN",
                    "IMPS/WHOLESALER CREDIT NOTE/DAMAGE RETURN",
                ]),
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=12)
    return txns, true_inc, {}


def build_tailor_artisan(rng, months, partial_last_cutoff):
    true_inc = round(rng.uniform(9500, 26000) / 100.0) * 100.0
    job = rng.choice(["stitching", "boutique work", "alteration", "mehendi service", "repair work"])
    txns = []
    # Festival peak in months 9, 10, 11 (Sep-Nov) if present
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        frac = cutoff / float(calendar.monthrange(y, m)[1])
        is_peak = m in (9, 10, 11) and len(months) >= 3
        mult = rng.uniform(1.65, 2.25) if is_peak else rng.uniform(0.88, 1.12)
        target = true_inc * mult * frac

        cash_amt = r2(target * rng.uniform(0.30, 0.45))
        upi_total = target - cash_amt
        n_cust = max(6, int(round((12 if is_peak else 8) * frac)))
        weights = [rng.uniform(0.5, 1.7) for _ in range(n_cust)]
        wsum = sum(weights)
        for w in weights:
            d = rand_date_in_month(rng, y, m, cutoff)
            cname = rng.choice(INDIAN_FIRST).upper()
            txns.append({
                "date": d.isoformat(),
                "amount": max(50.0, r2(upi_total * (w / wsum))),
                "direction": "credit",
                "mode": "UPI",
                "narration": f"UPI/CUSTOMER/{cname}/{job}",
            })
        txns.append({
            "date": dt.date(y, m, min(25, cutoff)).isoformat(),
            "amount": max(200.0, cash_amt),
            "direction": "credit",
            "mode": "CASH",
            "narration": "CASH DEPOSIT/BRANCH",
        })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=14)
    return txns, true_inc, {}


def build_seasonal_labour(rng, months, partial_last_cutoff):
    true_inc = round(rng.uniform(8500, 18500) / 100.0) * 100.0
    contractor = rng.choice(["FARM LABOUR CONTRACTOR", "MISTRY SITE CONTRACTOR", "CIVIL WORK PAY", "WAREHOUSE LOADER PAY"])
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        frac = cutoff / float(calendar.monthrange(y, m)[1])
        # Seasonal wave: sometimes 1 slow month or 3-week burst
        wave = rng.uniform(0.75, 1.25)
        target = true_inc * wave * frac
        days = [d for d in [3, 10, 17, 24] if d <= cutoff]
        if len(days) >= 3 and rng.random() < 0.25:
            # Skip one week to simulate work gap
            days.pop(rng.randrange(len(days)))
        weights = [rng.uniform(0.8, 1.2) for _ in days]
        wsum = sum(weights)
        for d_num, w in zip(days, weights):
            mode = "UPI" if rng.random() < 0.80 else "IMPS"
            txns.append({
                "date": dt.date(y, m, d_num).isoformat(),
                "amount": r2(target * (w / wsum)),
                "direction": "credit",
                "mode": mode,
                "narration": f"{mode}/{contractor}/wages",
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=15)
    return txns, true_inc, {}


def build_salaried_sidegig(rng, months, partial_last_cutoff):
    salary = round(rng.uniform(12000, 32000) / 100.0) * 100.0
    side_avg = round(rng.uniform(2200, 7500) / 100.0) * 100.0
    true_inc = salary + side_avg
    employer = rng.choice(["STAFFING AGENCY", "LOGISTICS PVT LTD", "RETAIL SERVICES", "SECURITY SOLUTIONS"])
    side_nar = rng.choice(["UPI/WEEKEND RIDES/payout", "UPI/HOME TUITION/FEES", "UPI/EVENING DELIVERY/PAY"])
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        sday = min(rng.choice([1, 2, 3]), cutoff)
        txns.append({
            "date": dt.date(y, m, sday).isoformat(),
            "amount": r2(salary),
            "direction": "credit",
            "mode": "NEFT",
            "narration": f"NEFT/{employer}/SALARY",
        })
        n_side = rng.randint(2, 4)
        for _ in range(n_side):
            d = rand_date_in_month(rng, y, m, cutoff)
            txns.append({
                "date": d.isoformat(),
                "amount": r2((side_avg / n_side) * rng.uniform(0.75, 1.25)),
                "direction": "credit",
                "mode": "UPI",
                "narration": side_nar,
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=16)
    return txns, true_inc, {}


def build_freelancer_tutor(rng, months, partial_last_cutoff):
    true_inc = round(rng.uniform(16000, 48000) / 100.0) * 100.0
    niche = rng.choice(["TUITION FEES", "TIFFIN SUBSCRIPTION", "GRAPHIC DESIGN", "ACCOUNTING RETAINER"])
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        frac = cutoff / float(calendar.monthrange(y, m)[1])
        target = true_inc * frac * rng.uniform(0.85, 1.18)
        n_clients = max(3, int(round(rng.randint(4, 9) * frac)))
        weights = [rng.uniform(0.6, 1.6) for _ in range(n_clients)]
        wsum = sum(weights)
        for w in weights:
            d = rand_date_in_month(rng, y, m, cutoff)
            cname = f"{rng.choice(INDIAN_FIRST)} {rng.choice(INDIAN_LAST)}".upper()
            mode = rng.choice(["UPI", "UPI", "IMPS", "NEFT"])
            txns.append({
                "date": d.isoformat(),
                "amount": r2(target * (w / wsum)),
                "direction": "credit",
                "mode": mode,
                "narration": f"{mode}/{cname}/{niche}",
            })
        # Occasional travel/material reimbursement (non-income!)
        if rng.random() < 0.35:
            txns.append({
                "date": rand_date_in_month(rng, y, m, cutoff).isoformat(),
                "amount": r2(rng.uniform(600, 2800)),
                "direction": "credit",
                "mode": "UPI",
                "narration": "UPI/CLIENT REIMBURSEMENT/EXPENSE",
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=15)
    return txns, true_inc, {}


def build_micro_vendor(rng, months, partial_last_cutoff):
    # Street food / dairy / veg stall: many small UPI credits + daily raw material debits
    true_inc = round(rng.uniform(11000, 27000) / 100.0) * 100.0
    margin = rng.uniform(0.38, 0.52)
    gross = true_inc / margin
    stall = rng.choice(["TIFFIN STALL QR", "VEG CART UPI", "CHAI SNACKS PAY", "DAIRY BOOTH QR"])
    txns = []
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        frac = cutoff / float(calendar.monthrange(y, m)[1])
        target_gross = gross * frac * rng.uniform(0.90, 1.10)
        cash_part = r2(target_gross * rng.uniform(0.25, 0.40))
        upi_part = target_gross - cash_part

        n_upi = max(10, int(round(18 * frac)))
        weights = [rng.uniform(0.5, 1.6) for _ in range(n_upi)]
        wsum = sum(weights)
        for w in weights:
            txns.append({
                "date": rand_date_in_month(rng, y, m, cutoff).isoformat(),
                "amount": max(20.0, r2(upi_part * (w / wsum))),
                "direction": "credit",
                "mode": "UPI",
                "narration": f"UPI/{stall}/CUSTOMER",
            })
        txns.append({
            "date": dt.date(y, m, min(24, cutoff)).isoformat(),
            "amount": cash_part,
            "direction": "credit",
            "mode": "CASH",
            "narration": "CASH DEPOSIT/MICRO ATM",
        })
        # Raw material wholesale debits
        cogs = target_gross * (1.0 - margin)
        for _ in range(max(3, int(round(5 * frac)))):
            txns.append({
                "date": rand_date_in_month(rng, y, m, cutoff).isoformat(),
                "amount": r2((cogs / max(3, int(round(5 * frac)))) * rng.uniform(0.8, 1.2)),
                "direction": "debit",
                "mode": "UPI",
                "narration": "UPI/MANDI RAW MATERIAL/SUPPLIER",
            })
        add_living_debits(rng, txns, y, m, true_inc, max_day=cutoff, min_txns=10)
    return txns, true_inc, {}


def build_credit_trap_earner(rng, months, partial_last_cutoff):
    """Regular gig/shop/freelance earner heavily loaded with non-income credits + disguised EMIs."""
    base_fn = rng.choice([build_gig_rider, build_freelancer_tutor, build_salaried_sidegig])
    txns, true_inc, flags = base_fn(rng, months, partial_last_cutoff)
    flags["trap_level"] = "heavy"
    flags["force_emi"] = True
    return txns, true_inc, flags


ARCHETYPES = [
    ("gig_rider", 15, build_gig_rider),
    ("kirana_shop", 15, build_kirana_shop),
    ("tailor_artisan", 13, build_tailor_artisan),
    ("seasonal_labour", 12, build_seasonal_labour),
    ("salaried_sidegig", 12, build_salaried_sidegig),
    ("freelancer_tutor", 11, build_freelancer_tutor),
    ("micro_vendor", 11, build_micro_vendor),
    ("credit_trap", 11, build_credit_trap_earner),
]


def ensure_min_txns_per_month(rng, txns, months, partial_last_cutoff):
    by_m = defaultdict(list)
    for t in txns:
        y, m, _ = map(int, t["date"].split("-"))
        by_m[(y, m)].append(t)
    for idx, (y, m) in enumerate(months):
        is_last = (idx == len(months) - 1)
        cutoff = partial_last_cutoff if (is_last and partial_last_cutoff) else calendar.monthrange(y, m)[1]
        while len(by_m[(y, m)]) < 16:
            d = rand_date_in_month(rng, y, m, cutoff)
            t = {
                "date": d.isoformat(),
                "amount": r2(rng.choice([20.0, 30.0, 45.0, 60.0, 80.0, 120.0])),
                "direction": "debit",
                "mode": "UPI",
                "narration": f"UPI/TEA STALL/{rng.randint(100000, 999999)}",
            }
            txns.append(t)
            by_m[(y, m)].append(t)


def generate_all(seed=SEED):
    rng = random.Random(seed)
    # Build balanced months_available schedule across 100 cases (1..6)
    month_pool = ([1, 2, 3, 4, 5, 6] * 17)[:100]
    rng.shuffle(month_pool)

    # Flatten archetype plan (total = 100)
    plan = []
    for name, count, fn in ARCHETYPES:
        for _ in range(count):
            plan.append((name, fn))
    rng.shuffle(plan)

    cases = []
    meta_stats = defaultdict(int)
    seen_tx_keys = set()

    for idx in range(100):
        arch_name, builder = plan[idx]
        m_avail = month_pool[idx]
        # End month in Oct or Nov 2026
        end_m = 10 if rng.random() < 0.7 else 11
        months = month_sequence(2026, end_m, m_avail)

        # Thin-data partial-month truncation on ~35% of 1-2m cases and ~15% of 3-6m cases
        partial_cutoff = None
        if (m_avail <= 2 and rng.random() < 0.35) or (m_avail >= 3 and rng.random() < 0.15):
            partial_cutoff = rng.randint(17, 23)
            meta_stats["partial_month_cases"] += 1

        txns, true_inc, flags = builder(rng, months, partial_cutoff)
        emi_specs, total_emi = make_emi_specs(rng, true_inc, force_emi=flags.get("force_emi"))
        non_emi_rec = make_non_emi_recurring(rng, true_inc)
        rent_amt = round(rng.uniform(0.10, 0.22) * true_inc / 100.0) * 100.0 if rng.random() < 0.80 else 0.0

        add_fixed_obligations(rng, txns, months, emi_specs, rent_amt, non_emi_rec, partial_last_cutoff=partial_cutoff)
        added_traps = add_confounding_credits(
            rng, txns, months, true_inc, trap_level=flags.get("trap_level", "normal"), partial_last_cutoff=partial_cutoff
        )
        ensure_min_txns_per_month(rng, txns, months, partial_cutoff)

        # Sort chronologically
        txns.sort(key=lambda t: (t["date"], t["direction"], t["amount"], t["narration"]))

        # Verify total_credits consistency (true_inc * m_avail <= 1.45 * total_credits)
        tot_cred = sum(t["amount"] for t in txns if t["direction"] == "credit")
        if true_inc * m_avail > 1.45 * tot_cred:
            # Adjust true_inc conservatively only if partial cutoff shrunk credits unexpectedly
            true_inc = round((1.35 * tot_cred / m_avail) / 100.0) * 100.0

        # Ensure uniqueness of transaction list
        tx_key = json.dumps(txns, sort_keys=True)
        while tx_key in seen_tx_keys:
            txns[-1]["amount"] = r2(txns[-1]["amount"] + 1.0)
            tx_key = json.dumps(txns, sort_keys=True)
        seen_tx_keys.add(tx_key)

        case_obj = {
            "case_id": f"TB099-{idx + 1:03d}",
            "months_available": m_avail,
            "transactions": txns,
            "truth": {
                "true_monthly_income": r2(true_inc),
                "existing_emi": r2(total_emi),
            },
        }
        cases.append(case_obj)
        meta_stats[f"arch:{arch_name}"] += 1
        meta_stats[f"months:{m_avail}"] += 1
        if total_emi > 0:
            meta_stats["has_emi"] += 1
        if added_traps:
            meta_stats["has_confounding_credits"] += 1

    return cases, dict(meta_stats)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="testcases/cases.jsonl")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    cases, stats = generate_all(seed=args.seed)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    print(f"Generated {len(cases)} cases -> {args.output}")
    for k in sorted(stats):
        print(f"  {k}: {stats[k]}")


if __name__ == "__main__":
    main()
