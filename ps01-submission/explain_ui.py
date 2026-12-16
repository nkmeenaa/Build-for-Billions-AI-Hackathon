#!/usr/bin/env python3
"""Generates a self-contained, offline bilingual (English + Hindi) one-screen
explanation dashboard (`explanation_screen.html`) using `run.analyze_case`.

Usage:
    python3 explain_ui.py
"""
import json
import os
from run import analyze_case

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

REASON_LABELS = {
    "refund_or_reversal": ("Refund / Stock Return (Excluded)", "रिफंड / स्टॉक वापसी (आय नहीं)"),
    "self_transfer": ("Own-Account Self Transfer (Excluded)", "स्वयं के खाते से ट्रांसफर (आय नहीं)"),
    "loan_disbursal": ("Loan Disbursal / Borrowed Funds (Excluded)", "ऋण वितरण / उधार राशि (आय नहीं)"),
    "windfall_or_reimbursement": ("Cashback / Reimbursement / Windfall (Excluded)", "कैशबैक / रीइम्बर्समेंट / अन्य (आय नहीं)"),
    "roundtrip_passthrough": ("Matched Round-Trip Pass-Through (Excluded)", "राउंड-ट्रिप पास-थ्रू लेनदेन (आय नहीं)"),
    "isolated_unclassified_spike": ("Isolated Unverified Spike (Excluded)", "एकमुश्त असत्यापित राशि (आय नहीं)"),
}

CATEGORY_LABELS = {
    "salary": ("Salary", "वेतन"),
    "gig_or_wages": ("Platform Payout / Wages", "प्लेटफ़ॉर्म भुगतान / मजदूरी"),
    "business_sales": ("Customer / QR Sales", "ग्राहक / क्यूआर बिक्री"),
    "cash_deposit": ("Branch / Micro-ATM Cash Deposit", "नकद जमा (व्यापार)"),
    "unclassified_credit": ("Verified Regular Credit", "नियमित क्रेडिट"),
}


def build_case_payload(case, label_prefix=""):
    res = analyze_case(case)
    m = res["months_available"]
    partial = res["partial_months"]
    is_thin = res["thin_data_mode"]

    if is_thin:
        if m == 1 and partial:
            _, max_d, dim = partial[0]
            thin_en = (
                f"THIN-DATA MODE (1 month, truncated at day {max_d}/{dim}): "
                f"Can observe active EMIs before day {max_d} and non-salary inflow pace. "
                f"Cannot conclude multi-month income stability, seasonal peaks, or late-month obligations."
            )
            thin_hi = (
                f"सीमित डेटा मोड (केवल 1 महीना, {max_d}/{dim} दिन तक): "
                f"अब तक के सक्रिय EMI और दैनिक/साप्ताहिक आय की गति देखी जा सकती है। "
                f"मासिक आय की निरंतरता, मौसमी उतार-चढ़ाव या महीने के अंत के खर्चों का निष्कर्ष नहीं निकाला जा सकता।"
            )
        elif m == 1:
            thin_en = (
                "THIN-DATA MODE (1 month only): Can verify single-month earned inflows and scheduled EMIs. "
                "Cannot conclude multi-month earnings volatility, seasonal cycles, or durability of side income."
            )
            thin_hi = (
                "सीमित डेटा मोड (केवल 1 महीना): इस महीने की आय और दिखने वाले EMI की पुष्टि हो सकती है। "
                "कई महीनों की आय स्थिरता, त्योहारी/मौसमी बदलाव या अतिरिक्त आय के टिकाऊपन का निष्कर्ष नहीं निकाला जा सकता।"
            )
        else:
            thin_en = (
                f"THIN-DATA MODE ({m} months"
                + (f", last month stops at day {partial[0][1]}/{partial[0][2]}" if partial else "")
                + "): Can verify recurring obligations and short-term run-rate. "
                "Cannot reliably isolate full-year seasonality; applying conservative FOIR (27.5%)."
            )
            thin_hi = (
                f"सीमित डेटा मोड ({m} महीने"
                + (f", अंतिम माह {partial[0][1]}/{partial[0][2]} दिन तक" if partial else "")
                + "): नियमित EMI और अल्पकालिक आय दर दिखती है। "
                "वार्षिक मौसमी उतार-चढ़ाव पूरी तरह तय नहीं हो सकते, इसलिए सुरक्षित FOIR (27.5%) लागू किया गया है।"
            )
    else:
        thin_en = (
            f"FULL HISTORY ({m} months): Multi-month cadence, seasonal baseline, and recurring EMI "
            "consistency are established with standard FOIR calibration."
        )
        thin_hi = (
            f"पर्याप्त डेटा ({m} महीने): कई महीनों की आय लय, मौसमी आधार और नियमित EMI की पुष्टि हो चुकी है।"
        )

    foir_pct = round(res["foir_used"] * 100, 1)
    just_en = (
        f"Affordability Rule ({foir_pct}% Conservative FOIR): We estimate sustainable net monthly income at "
        f"₹{res['stable_monthly_income']:,.0f} (conservative lower bound ₹{res['income_lower_bound']:,.0f}) "
        f"after excluding {len(res['excluded_credits'])} non-income credit(s)"
        + (f" and applying a {res['business_margin']*100:.0f}% net retail margin for wholesale COGS" if res["cogs_applied"] else "")
        + f". Because over-lending carries 3x default harm relative to under-lending, we set total safe EMI capacity "
        f"at {foir_pct}% of stable income (₹{res['max_emi']:,.0f}/mo, safely inside the 20%–40% regulatory band), "
        f"with ₹{res['existing_emi']:,.0f}/mo existing EMI detected (net incremental headroom: ₹{res['incremental_headroom']:,.0f}/mo)."
    )
    just_hi = (
        f"किश्त क्षमता नियम ({foir_pct}% सुरक्षित FOIR): {len(res['excluded_credits'])} गैर-आय क्रेडिट को हटाने"
        + (f" और थोक खरीद (COGS) के बाद {res['business_margin']*100:.0f}% शुद्ध व्यापार मार्जिन निकालने" if res["cogs_applied"] else "")
        + f" के बाद अनुमानित स्थिर मासिक आय ₹{res['stable_monthly_income']:,.0f} (सुरक्षित न्यूनतम सीमा ₹{res['income_lower_bound']:,.0f}) है। "
        f"अधिक कर्ज देने के जोखिम से बचने के लिए कुल सुरक्षित EMI सीमा स्थिर आय का {foir_pct}% (₹{res['max_emi']:,.0f}/माह) तय की गई है; "
        f"मौजूदा EMI ₹{res['existing_emi']:,.0f}/माह पाई गई (अतिरिक्त गुंजाइश: ₹{res['incremental_headroom']:,.0f}/माह)।"
    )

    relied_enriched = []
    for item in res["relied_credits"]:
        en_c, hi_c = CATEGORY_LABELS.get(item["category"], (item["category"], item["category"]))
        relied_enriched.append({**item, "cat_en": en_c, "cat_hi": hi_c})

    excl_enriched = []
    for item in res["excluded_credits"]:
        en_r, hi_r = REASON_LABELS.get(item["reason"], (item["reason"], item["reason"]))
        excl_enriched.append({**item, "reason_en": en_r, "reason_hi": hi_r})

    return {
        "label": f"{label_prefix}{res['case_id']} ({m}m)",
        "case_id": res["case_id"],
        "months_available": m,
        "stable_monthly_income": res["stable_monthly_income"],
        "income_lower_bound": res["income_lower_bound"],
        "existing_emi": res["existing_emi"],
        "max_emi": res["max_emi"],
        "incremental_headroom": res["incremental_headroom"],
        "foir_pct": foir_pct,
        "thin_data_mode": is_thin,
        "thin_en": thin_en,
        "thin_hi": thin_hi,
        "just_en": just_en,
        "just_hi": just_hi,
        "cogs_applied": res["cogs_applied"],
        "business_margin": res["business_margin"],
        "monthly_net": res["monthly_net"],
        "relied_credits": relied_enriched,
        "excluded_credits": excl_enriched,
        "emi_details": res["emi_details"],
    }


def main():
    sample_path = os.path.join(BASE_DIR, "..", "ps01-paycheque-finder", "sample", "cases.jsonl")
    cases_path = os.path.join(BASE_DIR, "testcases", "cases.jsonl")

    payloads = []
    if os.path.isfile(sample_path):
        with open(sample_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    payloads.append(build_case_payload(json.loads(line), "[Sample] "))

    # Add 12 diverse cases from TB-099 testcases (spanning 1m partial, kirana COGS, tailor peak, credit trap)
    if os.path.isfile(cases_path):
        with open(cases_path, encoding="utf-8") as f:
            all_cases = [json.loads(l) for l in f if l.strip()]
        seen_tags = set()
        picked = []
        for c in all_cases:
            res = analyze_case(c)
            tag = (
                "partial1m" if (res["months_available"] == 1 and res["partial_months"]) else
                "cogs" if res["cogs_applied"] else
                "excluded_heavy" if len(res["excluded_credits"]) >= 3 else
                f"m{res['months_available']}"
            )
            if tag not in seen_tags or len(picked) < 12:
                if tag not in seen_tags:
                    seen_tags.add(tag)
                    picked.append(c)
        for c in all_cases:
            if len(picked) >= 12:
                break
            if c not in picked:
                picked.append(c)
        for c in picked[:12]:
            payloads.append(build_case_payload(c, "[TB-099] "))

    data_json = json.dumps(payloads, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Paycheque Finder · Bilingual Income & EMI Explanation (Team TB-099)</title>
<style>
  :root {{
    --bg: #f6f8fb;
    --card: #ffffff;
    --ink: #0f172a;
    --muted: #475569;
    --line: #e2e8f0;
    --accent: #0f766e;
    --accent-soft: #ccfbf1;
    --warn: #b45309;
    --warn-soft: #fef3c7;
    --danger: #b91c1c;
    --danger-soft: #fee2e2;
    --ok: #15803d;
    --ok-soft: #dcfce7;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif;
    background: var(--bg); color: var(--ink); line-height: 1.45;
  }}
  .wrap {{ max-width: 1260px; margin: 0 auto; padding: 16px 20px 28px; }}
  .topbar {{
    display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between;
    background: #0f172a; color: #fff; padding: 14px 18px; border-radius: 12px; margin-bottom: 14px;
  }}
  .brand h1 {{ margin: 0; font-size: 18px; font-weight: 700; letter-spacing: -0.2px; }}
  .brand p {{ margin: 2px 0 0; font-size: 12px; color: #cbd5e1; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
  select, button {{
    font-size: 13px; padding: 7px 11px; border-radius: 8px; border: 1px solid #334155;
    background: #1e293b; color: #f8fafc; cursor: pointer;
  }}
  .lang-btn.active {{ background: var(--accent); border-color: var(--accent); font-weight: 600; }}
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 12px;
  }}
  @media (max-width: 900px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
  .kpi {{
    background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px;
  }}
  .kpi .lbl {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
  .kpi .val {{ font-size: 24px; font-weight: 700; margin: 4px 0 2px; color: var(--ink); }}
  .kpi .sub {{ font-size: 11.5px; color: var(--muted); }}
  .kpi.primary {{ border-left: 4px solid var(--accent); }}
  .banner {{
    border-radius: 10px; padding: 11px 14px; margin-bottom: 12px; border: 1px solid;
    display: flex; flex-direction: column; gap: 4px; font-size: 13px;
  }}
  .banner.thin {{ background: var(--warn-soft); border-color: #f59e0b; color: #78350f; }}
  .banner.full {{ background: var(--ok-soft); border-color: #22c55e; color: #14532d; }}
  .two-col {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 12px; margin-bottom: 12px; }}
  @media (max-width: 980px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
  .card {{
    background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 13px 15px;
  }}
  .card h2 {{ margin: 0 0 8px; font-size: 14px; font-weight: 700; color: var(--ink); display: flex; justify-content: space-between; }}
  .just-box {{ font-size: 13px; color: #1e293b; display: flex; flex-direction: column; gap: 8px; }}
  .hi-text {{ color: #0f172a; background: #f8fafc; padding: 8px 10px; border-radius: 7px; border-left: 3px solid var(--accent); }}
  .en-text {{ color: #1e293b; }}
  .tables-grid {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 12px; }}
  @media (max-width: 980px) {{ .tables-grid {{ grid-template-columns: 1fr; }} }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th, td {{ padding: 6px 7px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
  th {{ font-size: 11px; text-transform: uppercase; color: var(--muted); background: #f8fafc; position: sticky; top: 0; }}
  .scroll-box {{ max-height: 280px; overflow-y: auto; border: 1px solid var(--line); border-radius: 8px; }}
  .pill {{
    display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600;
  }}
  .pill-ok {{ background: var(--ok-soft); color: var(--ok); }}
  .pill-no {{ background: var(--danger-soft); color: var(--danger); }}
  .pill-emi {{ background: var(--warn-soft); color: var(--warn); }}
  .amt {{ font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }}
  .chart-bars {{ display: flex; align-items: flex-end; gap: 10px; height: 130px; padding: 12px 6px 4px; border-bottom: 1px solid var(--line); }}
  .bar-col {{ flex: 1; display: flex; flex-direction: column; align-items: center; gap: 4px; height: 100%; justify-content: flex-end; }}
  .bar {{ width: 100%; max-width: 54px; background: var(--accent); border-radius: 6px 6px 0 0; transition: height 0.2s; }}
  .bar-val {{ font-size: 11px; font-weight: 600; color: var(--ink); }}
  .bar-lbl {{ font-size: 11px; color: var(--muted); }}
  .footer-note {{ margin-top: 10px; font-size: 11.5px; color: var(--muted); text-align: right; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <h1>Paycheque Finder · पे-चेक फ़ाइंडर <span style="font-weight:400;font-size:13px;color:#94a3b8;">(Team TB-099)</span></h1>
      <p>Borrower & Underwriter One-Screen Evidence · ग्राहक और समीक्षक के लिए एक-स्क्रीन आय विवरण</p>
    </div>
    <div class="controls">
      <select id="caseSelect"></select>
      <button class="lang-btn active" data-lang="both">EN + हिंदी</button>
      <button class="lang-btn" data-lang="en">English</button>
      <button class="lang-btn" data-lang="hi">हिंदी</button>
    </div>
  </div>

  <div class="kpi-grid" id="kpiGrid"></div>
  <div id="thinBanner"></div>

  <div class="two-col">
    <div class="card">
      <h2>
        <span data-en="Affordability Rule Justification" data-hi="किश्त क्षमता नियम और कारण">Affordability Rule Justification · किश्त क्षमता नियम</span>
        <span id="cogsBadge"></span>
      </h2>
      <div class="just-box" id="justBox"></div>
    </div>
    <div class="card">
      <h2><span data-en="Monthly Net Earned Income (₹)" data-hi="मासिक शुद्ध अर्जित आय (₹)">Monthly Net Earned Income · मासिक शुद्ध आय (₹)</span></h2>
      <div class="chart-bars" id="chartBars"></div>
      <div id="emiSummary" style="margin-top:10px;font-size:12.5px;"></div>
    </div>
  </div>

  <div class="tables-grid">
    <div class="card">
      <h2>
        <span id="reliedTitle">Relied-Upon Income Transactions · आय में शामिल लेनदेन</span>
      </h2>
      <div class="scroll-box">
        <table>
          <thead><tr><th>Date</th><th>Mode</th><th>Narration</th><th>Category / श्रेणी</th><th>Amount</th></tr></thead>
          <tbody id="reliedBody"></tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>
        <span id="exclTitle">Excluded Credits & Detected EMIs · बाहर रखे क्रेडिट और EMI</span>
      </h2>
      <div class="scroll-box">
        <table>
          <thead><tr><th>Date</th><th>Type / प्रकार</th><th>Narration</th><th>Amount</th></tr></thead>
          <tbody id="exclBody"></tbody>
        </table>
      </div>
    </div>
  </div>
  <div class="footer-note">Deterministic offline inference via <code>run.py::analyze_case</code> · Zero real customer data · Team TB-099</div>
</div>

<script>
const CASES = {data_json};
let langMode = "both";
const fmt = n => "₹" + Number(n).toLocaleString("en-IN", {{maximumFractionDigits: 0}});

const sel = document.getElementById("caseSelect");
CASES.forEach((c, idx) => {{
  const opt = document.createElement("option");
  opt.value = idx;
  opt.textContent = c.label;
  sel.appendChild(opt);
}});

function bi(en, hi) {{
  if (langMode === "en") return en;
  if (langMode === "hi") return hi;
  return en + " · " + hi;
}}

function render(idx) {{
  const c = CASES[idx];
  const kpis = [
    {{ lbl: bi("Stable Monthly Income", "स्थिर मासिक आय"), val: fmt(c.stable_monthly_income), sub: bi("Net sustainable earnings", "शुद्ध टिकाऊ मासिक कमाई"), primary: true }},
    {{ lbl: bi("Conservative Lower Bound", "न्यूनतम सुरक्षित आय"), val: fmt(c.income_lower_bound), sub: bi("Uncertainty-adjusted floor (≥90% target)", "अनिश्चितता-समायोजित न्यूनतम सीमा") }},
    {{ lbl: bi("Detected Existing EMI", "मौजूदा मासिक EMI"), val: fmt(c.existing_emi), sub: bi(c.emi_details.length + " active debt obligation(s)", c.emi_details.length + " सक्रिय ऋण किश्त") }},
    {{ lbl: bi("Recommended Max EMI", "सुझाई गई अधिकतम EMI"), val: fmt(c.max_emi), sub: bi(c.foir_pct + "% FOIR · Headroom " + fmt(c.incremental_headroom), c.foir_pct + "% FOIR · अतिरिक्त " + fmt(c.incremental_headroom)), primary: true }},
  ];
  document.getElementById("kpiGrid").innerHTML = kpis.map(k =>
    `<div class="kpi ${{k.primary ? "primary" : ""}}"><div class="lbl">${{k.lbl}}</div><div class="val">${{k.val}}</div><div class="sub">${{k.sub}}</div></div>`
  ).join("");

  const tb = document.getElementById("thinBanner");
  tb.className = "banner " + (c.thin_data_mode ? "thin" : "full");
  let tbHtml = "";
  if (langMode !== "hi") tbHtml += `<div><strong>${{c.thin_data_mode ? "⚠ Thin-Data Mode:" : "✓ Standard History:"}}</strong> ${{c.thin_en}}</div>`;
  if (langMode !== "en") tbHtml += `<div><strong>${{c.thin_data_mode ? "⚠ सीमित डेटा मोड:" : "✓ पर्याप्त डेटा:"}}</strong> ${{c.thin_hi}}</div>`;
  tb.innerHTML = tbHtml;

  document.getElementById("cogsBadge").innerHTML = c.cogs_applied
    ? `<span class="pill pill-emi">${{bi("Retail Margin " + Math.round(c.business_margin*100) + "%", "शुद्ध मार्जिन " + Math.round(c.business_margin*100) + "%")}}</span>`
    : "";

  let jHtml = "";
  if (langMode !== "hi") jHtml += `<div class="en-text">${{c.just_en}}</div>`;
  if (langMode !== "en") jHtml += `<div class="hi-text">${{c.just_hi}}</div>`;
  document.getElementById("justBox").innerHTML = jHtml;

  const months = Object.entries(c.monthly_net);
  const maxVal = Math.max(1, ...months.map(x => x[1]));
  document.getElementById("chartBars").innerHTML = months.map(([m, v]) => {{
    const h = Math.max(6, Math.round((v / maxVal) * 88));
    return `<div class="bar-col"><div class="bar-val">${{fmt(v)}}</div><div class="bar" style="height:${{h}}px"></div><div class="bar-lbl">${{m}}</div></div>`;
  }}).join("");

  document.getElementById("emiSummary").innerHTML = c.emi_details.length
    ? `<strong>${{bi("Detected EMIs", "पहचानी गई EMI")}}:</strong> ` + c.emi_details.map(e => `${{e.sample_narration}} (${{fmt(e.monthly_amount)}}/mo)`).join("; ")
    : `<strong>${{bi("Detected EMIs", "पहचानी गई EMI")}}:</strong> ${{bi("None found", "कोई EMI नहीं मिली")}}`;

  document.getElementById("reliedTitle").textContent = bi(
    `Relied-Upon Income Credits (${{c.relied_credits.length}})`,
    `आय में शामिल लेनदेन (${{c.relied_credits.length}})`
  );
  document.getElementById("reliedBody").innerHTML = c.relied_credits.slice(0, 60).map(r =>
    `<tr><td>${{r.date}}</td><td>${{r.mode}}</td><td>${{r.narration}}</td><td><span class="pill pill-ok">${{bi(r.cat_en, r.cat_hi)}}</span></td><td class="amt">${{fmt(r.amount)}}</td></tr>`
  ).join("") || `<tr><td colspan="5">${{bi("No earned credits", "कोई आय क्रेडिट नहीं")}}</td></tr>`;

  const exclRows = [
    ...c.excluded_credits.map(e => `<tr><td>${{e.date}}</td><td><span class="pill pill-no">${{bi(e.reason_en, e.reason_hi)}}</span></td><td>${{e.narration}}</td><td class="amt">${{fmt(e.amount)}}</td></tr>`),
    ...c.emi_details.map(e => `<tr><td>${{e.months_seen}} mo</td><td><span class="pill pill-emi">${{bi("Existing EMI", "मौजूदा EMI")}}</span></td><td>${{e.sample_narration}}</td><td class="amt">-${{fmt(e.monthly_amount)}}</td></tr>`)
  ];
  document.getElementById("exclTitle").textContent = bi(
    `Excluded Credits (${{c.excluded_credits.length}}) & EMIs (${{c.emi_details.length}})`,
    `बाहर रखे क्रेडिट (${{c.excluded_credits.length}}) व EMI (${{c.emi_details.length}})`
  );
  document.getElementById("exclBody").innerHTML = exclRows.join("") || `<tr><td colspan="4">${{bi("No exclusions or EMIs", "कोई अपवाद या EMI नहीं")}}</td></tr>`;
}}

sel.addEventListener("change", () => render(Number(sel.value)));
document.querySelectorAll(".lang-btn").forEach(btn => {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll(".lang-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    langMode = btn.dataset.lang;
    render(Number(sel.value));
  }});
}});
render(0);
</script>
</body>
</html>
"""
    out_path = os.path.join(BASE_DIR, "explanation_screen.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote {out_path} ({len(payloads)} cases preloaded)")


if __name__ == "__main__":
    main()
