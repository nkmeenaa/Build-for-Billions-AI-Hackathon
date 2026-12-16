#!/usr/bin/env python3
"""PS-01 Paycheque Finder — Deterministic Income & Affordability Estimator (Team TB-099).

Reads ReBIT AA-like transaction histories from JSONL (truth block absent at eval)
and writes predictions.csv with columns:
    case_id,stable_monthly_income,income_lower_bound,existing_emi,max_emi

Also exposes `analyze_case(case)` for the bilingual (Hindi/English) explanation UI.
"""
import argparse
import calendar
import csv
import datetime as dt
import json
import math
import os
import re
import statistics
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "models", "estimator_config.json")

DEFAULT_CONFIG = {
    "foir_base_ratio": 0.285,
    "foir_thin_data_ratio": 0.275,
    "foir_min_ratio": 0.20,
    "foir_max_ratio": 0.36,
    "lower_bound_multi_month_factor": 0.80,
    "lower_bound_thin_data_factor": 0.74,
    "partial_month_day_cutoff": 22,
    "partial_month_max_flow_scale": 1.65,
    "seasonal_spike_ratio": 1.55,
    "seasonal_bimodal_ratio": 1.75,
    "cogs_min_ratio_to_apply": 0.12,
    "business_margin_floor": 0.18,
    "business_margin_cap": 0.92,
}

# ---- Credit classification regexes ----
RE_REFUND = re.compile(
    r"(refund|reversal|\brev/|chargeback|stock\s*return|credit\s*note|failed\s*txn|bounce\s*rev|damage\s*return)",
    re.I,
)
RE_LOAN_DISB = re.compile(
    r"(loan\s*disb|disbursal|personal\s*loan|instant\s*loan|fintech\s*loan|nbfc.*loan|"
    r"credit\s*line|overdraft|od\s*credit|mudra\s*loan|gold\s*loan|udhaar|loan\s*help|borrow)",
    re.I,
)
RE_SELF_TRF = re.compile(
    r"(self\s*trf|self\s*transfer|own\s*a/?c|own\s*account|internal\s*trf|a/c\s*to\s*a/c|bank\s*to\s*bank|wallet\s*load|sweep\s*in)",
    re.I,
)
RE_WINDFALL = re.compile(
    r"(cashback|reward|bank\s*interest|savings.*interest|fd\s*matur|rd\s*matur|dividend|"
    r"tax\s*refund|itr\s*refund|pf\s*withdr|\bepf\b|chit\s*fund|insurance\s*claim|"
    r"reimbursement|expense\s*claim|bill\s*split|dinner\s*split|\bsplit/)",
    re.I,
)

RE_SALARY = re.compile(r"(\bsalary\b|\bsal/|payroll|stipend|pension|emp\s*pay)", re.I)
RE_GIG_WAGES = re.compile(
    r"(payout|settlement|wages|labour|contractor|delivery|ride|courier|aggregator|"
    r"driver|incentive|bonus|commission|earning|mistry)",
    re.I,
)
RE_BUSINESS_SALES = re.compile(
    r"(qr\s*sale|merchant|bharatpe|phonepe|paytm\s*biz|pos/|customer|stitching|boutique|"
    r"alteration|repair|mehendi|client|tuition|consulting|retainer|invoice|subscription|"
    r"tiffin|stall|shop|dairy|cart|fees)",
    re.I,
)
RE_CASH_DEP = re.compile(r"(cash\s*deposit|\bcdm\b|by\s*cash|micro\s*atm)", re.I)

# ---- Debit classification regexes ----
RE_EMI_POS = re.compile(
    r"(\bemi\b|\bnach\b|\becs\b|ach\s*d[-/]|si/mandate|auto\s*debit|loan\s*repay|"
    r"instalment|installment|finserv|finance|microfinance|chola|muthoot|bajaj|"
    r"tvs\s*credit|home\s*credit|kreditbee|true\s*credits|truecred|iifl|ujjivan|fincorp|\bsfb\b)",
    re.I,
)
RE_EMI_NEG = re.compile(
    r"(mutual\s*fund|\bsip\b|\blic\b|insurance|premium|chit\s*comm|rent|landlord|"
    r"\bbbps\b|electricity|recharge|broadband|school|salary|refund)",
    re.I,
)
RE_COGS = re.compile(
    r"(wholesale|distributor|supplier|stock\s*purchase|raw\s*material|mandi|"
    r"inventory|kirana\s*stock|trader|dealer|goods\s*purchase)",
    re.I,
)
RE_LIVING_EXCL = re.compile(
    r"(kirana\s*store|veg\s*vendor|tea\s*stall|petrol\s*pump|medical\s*hall|"
    r"auto\s*fare|mobile\s*recharge|electricity|milk\s*dairy|atm\s*wdl|house\s*rent|landlord)",
    re.I,
)


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.isfile(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def quantile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def normalize_emi_signature(narration):
    s = narration.upper().strip()
    s = re.sub(r"\d+", "#", s)
    s = re.sub(r"\s+", " ", s)
    return s


def classify_credit(tx):
    nar = tx.get("narration", "")
    mode = tx.get("mode", "")

    if RE_REFUND.search(nar):
        return False, "refund_or_reversal"
    if RE_SELF_TRF.search(nar):
        return False, "self_transfer"
    if RE_WINDFALL.search(nar):
        return False, "windfall_or_reimbursement"
    if RE_LOAN_DISB.search(nar) and not (RE_SALARY.search(nar) or RE_GIG_WAGES.search(nar)):
        return False, "loan_disbursal"

    if RE_SALARY.search(nar):
        return True, "salary"
    if RE_BUSINESS_SALES.search(nar):
        return True, "business_sales"
    if RE_GIG_WAGES.search(nar):
        return True, "gig_or_wages"
    if mode == "CASH" or RE_CASH_DEP.search(nar):
        return True, "cash_deposit"
    return True, "unclassified_credit"


def detect_roundtrip_credits(txns):
    """Identify unclassified credits matched by a nearly equal debit within +-3 days."""
    debits = []
    for idx, t in enumerate(txns):
        if t["direction"] == "debit":
            d = dt.date.fromisoformat(t["date"])
            debits.append((idx, d, float(t["amount"]), t.get("narration", "")))

    matched_credit_indices = set()
    used_debits = set()
    for c_idx, t in enumerate(txns):
        if t["direction"] != "credit":
            continue
        is_inc, tag = classify_credit(t)
        if not is_inc or tag in ("salary", "gig_or_wages", "business_sales", "cash_deposit"):
            continue
        cd = dt.date.fromisoformat(t["date"])
        ca = float(t["amount"])
        for d_idx, dd, da, dnar in debits:
            if d_idx in used_debits or RE_EMI_POS.search(dnar):
                continue
            if abs((dd - cd).days) <= 3 and 0.97 * ca <= da <= 1.03 * ca:
                matched_credit_indices.add(c_idx)
                used_debits.add(d_idx)
                break
    return matched_credit_indices


def detect_emis(txns, months_sorted):
    """Detect active monthly EMI obligations from narration + structural recurrence."""
    emi_txns = []
    emi_indices = set()
    for idx, t in enumerate(txns):
        if t["direction"] != "debit":
            continue
        nar = t.get("narration", "")
        if RE_EMI_NEG.search(nar):
            continue
        if RE_EMI_POS.search(nar):
            emi_txns.append((idx, t))
            emi_indices.add(idx)

    # Structural fallback across >=2 months for disguised EMI mandates
    if len(months_sorted) >= 2:
        candidates = []
        for idx, t in enumerate(txns):
            if idx in emi_indices or t["direction"] != "debit":
                continue
            nar = t.get("narration", "")
            if RE_EMI_NEG.search(nar) or RE_LIVING_EXCL.search(nar) or RE_COGS.search(nar):
                continue
            amt = float(t["amount"])
            if amt >= 450.0 and t.get("mode") in ("OTHER", "NEFT", "IMPS", "CARD"):
                candidates.append((idx, t))
        # Group by signature or close amount+day
        by_sig = defaultdict(list)
        for idx, t in candidates:
            by_sig[normalize_emi_signature(t["narration"])].append((idx, t))
        for sig, items in by_sig.items():
            distinct_months = {t["date"][:7] for _, t in items}
            if len(distinct_months) >= max(2, len(months_sorted) - 1):
                amts = [float(t["amount"]) for _, t in items]
                days = [int(t["date"][8:10]) for _, t in items]
                med_a = statistics.median(amts)
                if med_a > 0 and max(abs(a - med_a) / med_a for a in amts) <= 0.02 and (max(days) - min(days)) <= 5:
                    for idx, t in items:
                        emi_txns.append((idx, t))
                        emi_indices.add(idx)

    if not emi_txns:
        return 0.0, []

    # Aggregate by EMI stream signature per month -> sum of stream medians
    streams = defaultdict(lambda: defaultdict(float))
    stream_examples = {}
    for _, t in emi_txns:
        sig = normalize_emi_signature(t["narration"])
        m = t["date"][:7]
        streams[sig][m] += float(t["amount"])
        stream_examples[sig] = t

    total_emi = 0.0
    emi_details = []
    for sig, monthly_map in sorted(streams.items()):
        # Only count streams present in >= max(1, floor(len(months)/2)) or active recently
        med_val = statistics.median(list(monthly_map.values()))
        total_emi += med_val
        emi_details.append({
            "signature": sig,
            "monthly_amount": round(med_val, 2),
            "months_seen": len(monthly_map),
            "sample_narration": stream_examples[sig]["narration"],
        })

    return round(total_emi, 2), emi_details


def analyze_case(case, cfg=None):
    if cfg is None:
        cfg = load_config()

    txns = sorted(
        case["transactions"],
        key=lambda t: (t["date"], t["direction"], float(t["amount"]), t.get("narration", "")),
    )
    months_sorted = sorted({t["date"][:7] for t in txns})
    n_months = max(1, int(case.get("months_available") or len(months_sorted)))

    roundtrip_idx = detect_roundtrip_credits(txns)
    existing_emi, emi_details = detect_emis(txns, months_sorted)

    # First pass: classify credits & COGS debits
    classified_credits = []
    unclassified_amts = []
    for idx, t in enumerate(txns):
        if t["direction"] == "credit":
            is_inc, tag = classify_credit(t)
            if idx in roundtrip_idx:
                is_inc, tag = False, "roundtrip_passthrough"
            classified_credits.append((idx, t, is_inc, tag))
            if is_inc and tag == "unclassified_credit":
                unclassified_amts.append(float(t["amount"]))

    # Outlier dampening for unseen single-month unclassified credit spikes (e.g. unlabelled loan)
    all_inc_amts = [float(t["amount"]) for _, t, ok, _ in classified_credits if ok]
    med_inc_tx = statistics.median(all_inc_amts) if all_inc_amts else 0.0
    unclassified_counts_by_month = defaultdict(set)
    for _, t, ok, tag in classified_credits:
        if ok and tag == "unclassified_credit":
            unclassified_counts_by_month[round(float(t["amount"]), -2)].add(t["date"][:7])

    monthly_salary = defaultdict(float)
    monthly_gig = defaultdict(float)
    monthly_business = defaultdict(float)
    monthly_other_inc = defaultdict(float)
    monthly_cogs = defaultdict(float)
    monthly_max_day = defaultdict(int)

    relied_credits = []
    excluded_credits = []
    cogs_txns = []

    for idx, t in enumerate(txns):
        m = t["date"][:7]
        day = int(t["date"][8:10])
        if day > monthly_max_day[m]:
            monthly_max_day[m] = day

        if t["direction"] == "debit":
            nar = t.get("narration", "")
            if not RE_LIVING_EXCL.search(nar) and RE_COGS.search(nar):
                monthly_cogs[m] += float(t["amount"])
                cogs_txns.append(t)

    for idx, t, is_inc, tag in classified_credits:
        m = t["date"][:7]
        amt = float(t["amount"])
        if is_inc and tag == "unclassified_credit" and n_months >= 2:
            # Isolated huge unclassified lump sum > 3.5x median credit
            seen_months = len(unclassified_counts_by_month.get(round(amt, -2), set()))
            if med_inc_tx > 0 and amt > 3.5 * med_inc_tx and seen_months == 1:
                is_inc = False
                tag = "isolated_unclassified_spike"

        if not is_inc:
            excluded_credits.append({
                "date": t["date"],
                "amount": round(amt, 2),
                "mode": t["mode"],
                "narration": t["narration"],
                "reason": tag,
            })
            continue

        relied_credits.append({
            "date": t["date"],
            "amount": round(amt, 2),
            "mode": t["mode"],
            "narration": t["narration"],
            "category": tag,
        })
        if tag == "salary":
            monthly_salary[m] += amt
        elif tag in ("business_sales", "cash_deposit"):
            monthly_business[m] += amt
        elif tag == "gig_or_wages":
            monthly_gig[m] += amt
        else:
            monthly_other_inc[m] += amt

    # Business COGS reconciliation (apply smooth case-level margin when COGS is material)
    total_biz = sum(monthly_business.values())
    total_cogs = sum(monthly_cogs.values())
    cogs_applied = False
    biz_margin = 1.0
    if total_biz > 0 and total_cogs >= cfg["cogs_min_ratio_to_apply"] * total_biz:
        cogs_applied = True
        raw_margin = 1.0 - (total_cogs / total_biz)
        biz_margin = max(cfg["business_margin_floor"], min(cfg["business_margin_cap"], raw_margin))

    # Build per-month net income series with gentle partial-month adjustment
    monthly_net = {}
    partial_months = []
    for idx_m, m in enumerate(months_sorted):
        y, mo = map(int, m.split("-"))
        dim = calendar.monthrange(y, mo)[1]
        max_d = monthly_max_day[m]
        sal = monthly_salary[m]
        biz_net = monthly_business[m] * biz_margin if cogs_applied else monthly_business[m]
        flow = biz_net + monthly_gig[m] + monthly_other_inc[m]

        is_last = (idx_m == len(months_sorted) - 1)
        if is_last and max_d <= cfg["partial_month_day_cutoff"]:
            partial_months.append((m, max_d, dim))
            if n_months == 1 or flow > 0:
                max_sc = cfg["partial_month_max_flow_scale"] if n_months == 1 else 1.35
                blend = 0.80 if n_months == 1 else 0.65
                scale = min(max_sc, dim / float(max(max_d, 14)))
                flow = flow * ((1.0 - blend) + blend * scale)
        monthly_net[m] = round(sal + flow, 2)

    vals = [monthly_net[m] for m in months_sorted]
    vals_sorted = sorted(vals)

    # Aggregate across months with seasonal-spike & partial-month protection
    if len(vals_sorted) == 1:
        stable = vals_sorted[0]
    elif len(vals_sorted) == 2:
        # Weight toward lower if second month is truncated or spiky
        lo_v, hi_v = vals_sorted[0], vals_sorted[1]
        if hi_v > 1.45 * max(lo_v, 1.0):
            stable = 0.65 * lo_v + 0.35 * hi_v
        else:
            stable = 0.50 * lo_v + 0.50 * hi_v
    else:
        med = statistics.median(vals_sorted)
        q25 = quantile(vals_sorted, 0.25)
        q35 = quantile(vals_sorted, 0.35)
        if max(vals_sorted) > cfg["seasonal_bimodal_ratio"] * max(vals_sorted[0], 1.0):
            # Multi-month festival / bimodal surge: anchor near off-peak baseline
            stable = 0.75 * vals_sorted[0] + 0.25 * vals_sorted[1]
        elif max(vals_sorted) > cfg["seasonal_spike_ratio"] * max(q35, 1.0):
            # Single-month seasonal peak detected: anchor below unweighted median
            stable = 0.60 * q35 + 0.40 * med
        else:
            stable = 0.70 * med + 0.30 * (sum(vals_sorted) / len(vals_sorted))

    stable = max(0.0, round(stable, 2))

    # Conservative lower bound targeting >= 90% coverage (higher uncertainty for thin data)
    is_thin = (n_months <= 2) or bool(partial_months)
    if n_months == 1:
        lower = stable * cfg["lower_bound_thin_data_factor"]
    elif n_months == 2:
        lower = min(stable * 0.78, vals_sorted[0] * 0.84)
    else:
        q25 = quantile(vals_sorted, 0.25)
        std = statistics.pstdev(vals_sorted) if len(vals_sorted) > 1 else 0.0
        cv = std / max(stable, 1.0)
        discount = max(0.68, min(0.84, cfg["lower_bound_multi_month_factor"] - 0.20 * min(cv, 0.40)))
        lower = min(stable * discount, max(0.65 * stable, q25 * 0.88))
    lower = max(0.0, round(lower, 2))

    # Affordability rule: conservative FOIR target inside [20%, 40%] safe band
    foir = cfg["foir_thin_data_ratio"] if is_thin else cfg["foir_base_ratio"]
    # Extra conservatism if month-to-month volatility is high
    if len(vals_sorted) >= 3 and stable > 0:
        cv = statistics.pstdev(vals_sorted) / stable
        if cv > 0.25:
            foir = max(0.255, foir - 0.02)
    max_emi = round(max(0.0, foir * stable), 2)

    incremental_headroom = round(max(0.0, 0.40 * stable - existing_emi), 2)

    return {
        "case_id": case["case_id"],
        "months_available": n_months,
        "stable_monthly_income": stable,
        "income_lower_bound": lower,
        "existing_emi": existing_emi,
        "max_emi": max_emi,
        "incremental_headroom": incremental_headroom,
        "foir_used": round(foir, 4),
        "thin_data_mode": is_thin,
        "partial_months": partial_months,
        "cogs_applied": cogs_applied,
        "business_margin": round(biz_margin, 4),
        "monthly_net": monthly_net,
        "relied_credits": relied_credits,
        "excluded_credits": excluded_credits,
        "emi_details": emi_details,
        "cogs_txns": cogs_txns,
    }


def estimate(case, cfg=None):
    res = analyze_case(case, cfg=cfg)
    return (
        res["stable_monthly_income"],
        res["income_lower_bound"],
        res["existing_emi"],
        res["max_emi"],
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    cfg = load_config()
    cases = []
    with open(args.input, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                cases.append(json.loads(line))

    # Deterministic order matching input (or sorted if duplicate safety needed)
    with open(args.output, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["case_id", "stable_monthly_income", "income_lower_bound", "existing_emi", "max_emi"])
        for c in cases:
            vals = estimate(c, cfg=cfg)
            w.writerow([c["case_id"]] + [f"{v:.2f}" for v in vals])


if __name__ == "__main__":
    main()
