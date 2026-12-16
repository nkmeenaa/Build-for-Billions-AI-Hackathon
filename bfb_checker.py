#!/usr/bin/env python3
"""
bfb_checker: check a Build for Billions submission before you submit it.

It does what the organisers' evaluation script does first, on your own machine:
  1. checks the package layout (run.py, requirements.txt, testcases/, report/summary.md, sizes, word limits);
  2. validates your test cases against the published schema and rules;
  3. with --run: removes the truth block from your test cases, runs
         python run.py --input <cases file> --output <output file>
     exactly as the evaluation machine will, checks the output format, and scores your entry on your own cases
     with the published metric.

Standard library only (Python 3.9+). Usage:

  python bfb_checker.py --problem PS-01 --repo path/to/your/repo            # layout + test cases
  python bfb_checker.py --problem PS-01 --repo path/to/your/repo --run      # ... and run your entry
  python bfb_checker.py --problem PS-01 --repo path/to/your/repo --run --sample   # use the kit's small sample instead
                                                                                 # of your own test cases (size rules relaxed)

Run it in a fresh virtual environment with only your requirements.txt installed: if it passes there, it will run on
the evaluation machine. It cannot switch off your network; the evaluation machine has none, so make sure run.py
downloads nothing.

The score printed here is on YOUR cases only. Your real score also uses the organisers' hidden cases and every other
team's validated cases, so a high number here proves your entry runs, not that it will win.
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

VERSION = '0.9 (draft for review)'
KIT = os.path.dirname(os.path.abspath(__file__))
SAMPLES = {
    'PS-01': os.path.join(KIT, 'ps01-paycheque-finder', 'sample'),
    'PS-02': os.path.join(KIT, 'ps02-one-person-many-phones', 'sample'),
    'PS-03': os.path.join(KIT, 'ps03-the-second-loan', 'sample'),
}
TIME_LIMIT_S = 20 * 60
MODELS_LIMIT = 500 * 1024 * 1024
CASE_ID = re.compile(r'^[A-Za-z0-9_-]{1,40}$')


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def ok(self):
        return not self.errors


def words(path):
    with open(path, encoding='utf-8') as f:
        return len(f.read().split())


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def iso_date(s):
    try:
        return dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def iso_ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None


def read_jsonl(path, rep):
    rows = []
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                rep.err('%s line %d: not valid JSON (%s)' % (os.path.basename(path), n, e))
                continue
            if not isinstance(obj, dict):
                rep.err('%s line %d: each line must be one JSON object' % (os.path.basename(path), n))
                continue
            rows.append(obj)
    return rows


def read_csv(path, rep, header):
    with open(path, encoding='utf-8', newline='') as f:
        r = csv.reader(f)
        try:
            head = [h.strip() for h in next(r)]
        except StopIteration:
            rep.err('%s is empty' % os.path.basename(path))
            return []
        if head != header:
            rep.err('%s: header must be exactly %s, found %s' % (os.path.basename(path), ','.join(header), ','.join(head)))
            return []
        rows = []
        for n, row in enumerate(r, 2):
            if not row:
                continue
            if len(row) != len(header):
                rep.err('%s line %d: expected %d columns, found %d' % (os.path.basename(path), n, len(header), len(row)))
                continue
            rows.append(dict(zip(header, [c.strip() for c in row])))
        return rows


def to_float(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


# ---------------------------------------------------------------- PS-01 Paycheque Finder

MODES = {'UPI', 'CASH', 'NEFT', 'IMPS', 'ATM', 'CARD', 'OTHER'}
PS01_OUT = ['case_id', 'stable_monthly_income', 'income_lower_bound', 'existing_emi', 'max_emi']


def validate_ps01(cases, rep, sample=False):
    if not sample and len(cases) != 100:
        rep.err('PS-01 needs exactly 100 cases, found %d' % len(cases))
    seen, lists = set(), set()
    for i, c in enumerate(cases, 1):
        where = 'case %d (%s)' % (i, c.get('case_id', '?'))
        cid = c.get('case_id')
        if not isinstance(cid, str) or not CASE_ID.match(cid):
            rep.err('%s: case_id must be 1-40 letters, digits, - or _' % where)
        elif cid in seen:
            rep.err('%s: duplicate case_id' % where)
        seen.add(cid)
        m = c.get('months_available')
        if not isinstance(m, int) or isinstance(m, bool) or not 1 <= m <= 6:
            rep.err('%s: months_available must be a whole number from 1 to 6' % where)
            m = None
        tx = c.get('transactions')
        if not isinstance(tx, list) or not tx:
            rep.err('%s: transactions must be a non-empty list' % where)
            continue
        credits, months = 0.0, {}
        bad = 0
        for t in tx:
            if not isinstance(t, dict):
                bad += 1
                continue
            d = iso_date(t.get('date'))
            a = t.get('amount')
            if (d is None or not is_num(a) or a <= 0 or round(a, 2) != a
                    or t.get('direction') not in ('credit', 'debit') or t.get('mode') not in MODES
                    or not isinstance(t.get('narration'), str)):
                bad += 1
                continue
            months[(d.year, d.month)] = months.get((d.year, d.month), 0) + 1
            if t['direction'] == 'credit':
                credits += a
        if bad:
            rep.err('%s: %d transaction(s) break the schema (date ISO, amount > 0 with at most 2 decimals, '
                    'direction credit/debit, mode in %s, narration text)' % (where, bad, '/'.join(sorted(MODES))))
        if m is not None and len(months) != m:
            rep.err('%s: months_available is %d but transactions cover %d calendar month(s)' % (where, m, len(months)))
        thin = [k for k, v in months.items() if v < 15]
        if thin:
            rep.err('%s: every month needs at least 15 transactions (%s has fewer)' % (where, '%d-%02d' % thin[0]))
        key = json.dumps(tx, sort_keys=True)
        if key in lists:
            rep.err('%s: same transaction list as another case' % where)
        lists.add(key)
        tr = c.get('truth')
        if not isinstance(tr, dict) or not is_num(tr.get('true_monthly_income')) or not is_num(tr.get('existing_emi')):
            rep.err('%s: truth must have numbers true_monthly_income and existing_emi' % where)
            continue
        inc, emi = tr['true_monthly_income'], tr['existing_emi']
        if inc <= 0 or emi < 0:
            rep.err('%s: true_monthly_income must be > 0 and existing_emi >= 0' % where)
        if m and inc * m > 1.5 * credits:
            rep.err('%s: truth inconsistent: true_monthly_income x months (%.0f) is more than 1.5 x total credits (%.0f)'
                    % (where, inc * m, 1.5 * credits))
        if emi > 0.8 * inc:
            rep.err('%s: truth inconsistent: existing_emi is more than 80%% of true_monthly_income' % where)


def score_ps01(cases, out):
    pred = {r['case_id']: r for r in out}
    over = under = cover = 0
    ape = {'short': [], 'long': []}
    for c in cases:
        inc = c['truth']['true_monthly_income']
        p = pred[c['case_id']]
        if p['max_emi'] > 0.40 * inc:
            over += 1
        if p['max_emi'] < 0.20 * inc:
            under += 1
        if inc >= p['income_lower_bound']:
            cover += 1
        e = abs(p['stable_monthly_income'] - inc) / inc
        if c['months_available'] <= 2:
            ape['short'].append(e)
        elif c['months_available'] >= 5:
            ape['long'].append(e)
    n = len(cases)
    over, under, cover = over / n, under / n, cover / n
    deg = 0.0
    if ape['short'] and ape['long']:
        deg = max(0.0, sum(ape['short']) / len(ape['short']) - sum(ape['long']) / len(ape['long']) - 0.10)
    s = 100 - 300 * over - 100 * under - 100 * max(0.0, 0.90 - cover) - 100 * deg
    return max(0.0, s), {'over_lend_rate': over, 'under_lend_rate': under, 'coverage': cover, 'degradation_penalty': deg}


def read_out_ps01(path, ids, rep):
    rows = read_csv(path, rep, PS01_OUT)
    out = []
    for r in rows:
        vals = {k: to_float(r[k]) for k in PS01_OUT[1:]}
        if any(v is None or v < 0 for v in vals.values()):
            rep.err('predictions.csv %s: every number must be a finite value >= 0' % r['case_id'])
            continue
        vals['case_id'] = r['case_id']
        out.append(vals)
    check_ids(out, ids, 'predictions.csv', rep)
    return out


# ---------------------------------------------------------------- PS-02 One Person, Many Phones

PS02_APPS = ['application_id', 'ts', 'name', 'dob', 'pin_code', 'device_id', 'sim_hash', 'payout_account_hash',
             'ifsc', 'amount', 'channel']
PS02_LABELS = ['application_id', 'ring_id']
PS02_OUT = ['application_id', 'fraud_score', 'ring_id']
CHANNELS = {'android', 'ios', 'web'}
IFSC = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
PIN = re.compile(r'^[1-9][0-9]{5}$')


def validate_ps02(apps, labels, rep, readme_text, sample=False):
    if not sample and len(apps) != 5000:
        rep.err('PS-02 needs exactly 5,000 applications, found %d' % len(apps))
    ids, tss = set(), []
    bad = 0
    for a in apps:
        aid = a['application_id']
        if not CASE_ID.match(aid) or aid in ids:
            rep.err('applications.csv: application_id %r is invalid or repeated' % aid)
        ids.add(aid)
        ts = iso_ts(a['ts'])
        amt = to_float(a['amount'])
        if (ts is None or iso_date(a['dob']) is None or not PIN.match(a['pin_code']) or not IFSC.match(a['ifsc'])
                or amt is None or not 1000 <= amt <= 50000 or a['channel'] not in CHANNELS
                or not a['name'] or not a['device_id'] or not a['sim_hash'] or not a['payout_account_hash']):
            bad += 1
        elif ts is not None:
            tss.append(ts.replace(tzinfo=None))
    if bad:
        rep.err('applications.csv: %d row(s) break the schema (ts ISO date-time, dob ISO date, 6-digit pin_code, '
                'IFSC like SBIN0001234, amount 1000-50000, channel android/ios/web, no empty ids)' % bad)
    if tss and (max(tss) - min(tss)).days > 90:
        rep.err('applications.csv: all ts values must fall within a 90-day window')
    lab_ids = set()
    rings = {}
    for l in labels:
        if l['application_id'] in lab_ids:
            rep.err('labels.csv: application_id %s listed twice' % l['application_id'])
        lab_ids.add(l['application_id'])
        if l['application_id'] not in ids:
            rep.err('labels.csv: application_id %s is not in applications.csv' % l['application_id'])
        if not l['ring_id']:
            rep.err('labels.csv: ring_id missing for %s' % l['application_id'])
        rings.setdefault(l['ring_id'], set()).add(l['application_id'])
    if apps:
        share = len(lab_ids) / len(apps)
        if not 0.02 <= share <= 0.10:
            rep.err('labels.csv: ring members must be 2%%-10%% of rows, found %.1f%%' % (100 * share))
    if len(rings) < 3:
        rep.err('labels.csv: at least 3 rings needed, found %d' % len(rings))
    if readme_text is not None:
        fams = re.findall(r'(?im)^\s*[-*]?\s*attack family\s*[:\-]', readme_text)
        if len(fams) < 2:
            rep.err('testcases/README.md must declare at least 2 attack families, one per line starting '
                    '"Attack family:"')
    return rings


def recall_at_fpr(scores, positives, fpr=0.02):
    neg = sorted((s for a, s in scores.items() if a not in positives), reverse=True)
    pos = [s for a, s in scores.items() if a in positives]
    if not pos:
        return 0.0
    if not neg:
        return 1.0
    k = int(math.floor(fpr * len(neg)))
    thr = neg[k] if k < len(neg) else -1.0
    return sum(1 for s in pos if s > thr) / len(pos)


def score_ps02(rings, out):
    positives = set().union(*rings.values()) if rings else set()
    scores = {r['application_id']: r['fraud_score'] for r in out}
    rec = recall_at_fpr(scores, positives)
    pred = {}
    for r in out:
        if r['ring_id']:
            pred.setdefault(r['ring_id'], set()).add(r['application_id'])

    def jac(a, b):
        return len(a & b) / len(a | b)

    true_sets = list(rings.values())
    pred_sets = list(pred.values())
    mp = sum(1 for p in pred_sets if any(jac(p, t) >= 0.5 for t in true_sets))
    mt = sum(1 for t in true_sets if any(jac(p, t) >= 0.5 for p in pred_sets))
    rp = mp / len(pred_sets) if pred_sets else 0.0
    rr = mt / len(true_sets) if true_sets else 0.0
    return 50 * rec + 25 * rp + 25 * rr, {'recall_at_2pct_fpr': rec, 'ring_precision': rp, 'ring_recall': rr}


def read_out_ps02(path, ids, rep):
    rows = read_csv(path, rep, PS02_OUT)
    out = []
    for r in rows:
        s = to_float(r['fraud_score'])
        if s is None or not 0 <= s <= 1:
            rep.err('scores.csv %s: fraud_score must be a number from 0 to 1' % r['application_id'])
            continue
        out.append({'application_id': r['application_id'], 'fraud_score': s, 'ring_id': r['ring_id']})
    check_ids(out, ids, 'scores.csv', rep, key='application_id')
    return out


# ---------------------------------------------------------------- PS-03 The Second Loan

PS03_OUT = ['case_id', 'offer_amount', 'offer_tenure_months', 'reason_en', 'reason_hi']
AGE_BANDS = {'18-24', '25-34', '35-44', '45-54', '55+'}
LOAN_STATUS = {'closed', 'active', 'written_off'}


def validate_ps03(cases, rep, sample=False):
    if not sample and len(cases) != 100:
        rep.err('PS-03 needs exactly 100 cases, found %d' % len(cases))
    seen, bodies = set(), set()
    for i, c in enumerate(cases, 1):
        where = 'case %d (%s)' % (i, c.get('case_id', '?'))
        cid = c.get('case_id')
        if not isinstance(cid, str) or not CASE_ID.match(cid):
            rep.err('%s: case_id must be 1-40 letters, digits, - or _' % where)
        elif cid in seen:
            rep.err('%s: duplicate case_id' % where)
        seen.add(cid)
        p = c.get('profile')
        if (not isinstance(p, dict) or p.get('age_band') not in AGE_BANDS or p.get('city_tier') not in (1, 2, 3, 4)
                or not isinstance(p.get('months_on_app'), int) or p.get('months_on_app') < 0
                or not is_num(p.get('declared_income')) or p.get('declared_income') < 0):
            rep.err('%s: profile needs age_band (%s), city_tier 1-4, months_on_app >= 0, declared_income >= 0'
                    % (where, ', '.join(sorted(AGE_BANDS))))
        h = c.get('history')
        closed = 0
        if not isinstance(h, list) or not h:
            rep.err('%s: history must be a non-empty list' % where)
            h = []
        for l in h:
            ok = (isinstance(l, dict) and is_num(l.get('amount')) and l['amount'] > 0
                  and isinstance(l.get('tenure_months'), int) and l['tenure_months'] >= 1
                  and iso_date(l.get('disbursed_on')) is not None and isinstance(l.get('max_days_late'), int)
                  and l['max_days_late'] >= 0 and l.get('status') in LOAN_STATUS)
            if ok and l['status'] == 'closed' and iso_date(l.get('closed_on')) is None:
                ok = False
            if not ok:
                rep.err('%s: a history entry breaks the schema (amount > 0, tenure_months >= 1, disbursed_on ISO, '
                        'closed_on ISO when closed, max_days_late >= 0, status %s)' % (where, '/'.join(sorted(LOAN_STATUS))))
                break
            closed += l['status'] == 'closed'
        if h and not closed:
            rep.err('%s: history needs at least one closed loan' % where)
        q = c.get('request')
        if (not isinstance(q, dict) or not is_num(q.get('amount')) or q['amount'] <= 0
                or not isinstance(q.get('tenure_months'), int) or q['tenure_months'] < 1):
            rep.err('%s: request needs amount > 0 and tenure_months >= 1' % where)
            continue
        tr = c.get('truth')
        if not isinstance(tr, dict) or not is_num(tr.get('repays_up_to')) or not is_num(tr.get('accepts_from')):
            rep.err('%s: truth must have numbers repays_up_to and accepts_from' % where)
            continue
        if tr['repays_up_to'] < 0:
            rep.err('%s: truth inconsistent: repays_up_to must be >= 0' % where)
        if not 0 < tr['accepts_from'] <= q['amount']:
            rep.err('%s: truth inconsistent: accepts_from must be > 0 and at most request.amount' % where)
        body = json.dumps({k: c.get(k) for k in ('profile', 'history', 'request')}, sort_keys=True)
        if body in bodies:
            rep.err('%s: same borrower and request as another case' % where)
        bodies.add(body)


def outcome_ps03(offer, tr):
    if offer <= 0 or offer < tr['accepts_from']:
        return 0.0
    if offer <= tr['repays_up_to']:
        return 0.05 * offer
    return -0.50 * offer


def ladder_ps03(c):
    closed = [l for l in c['history'] if l['status'] == 'closed']
    last = max(closed, key=lambda l: l['disbursed_on'])
    return min(c['request']['amount'], 2 * last['amount'])


def score_ps03(cases, out):
    pred = {r['case_id']: r for r in out}
    pt = pl = po = 0.0
    no_reason = 0
    for c in cases:
        tr = c['truth']
        r = pred[c['case_id']]
        o = outcome_ps03(r['offer_amount'], tr)
        if not r['reason_en'] or not r['reason_hi']:
            no_reason += 1
            o = min(0.0, o)          # a missing reason can lose money but never earn it
        pt += o
        pl += outcome_ps03(ladder_ps03(c), tr)
        po += outcome_ps03(tr['repays_up_to'] if tr['repays_up_to'] >= tr['accepts_from'] else 0, tr)
    if po - pl <= 0:
        s = 100.0 if pt >= pl else 0.0
    else:
        s = 100 * min(1.0, max(0.0, (pt - pl) / (po - pl)))
    return s, {'profit_team': round(pt, 2), 'profit_ladder': round(pl, 2), 'profit_oracle': round(po, 2),
               'cases_missing_a_reason': no_reason}


def read_out_ps03(path, ids, rep):
    rows = read_csv(path, rep, PS03_OUT)
    out = []
    for r in rows:
        a, t = to_float(r['offer_amount']), to_float(r['offer_tenure_months'])
        if a is None or a < 0 or t is None or t < 0 or (a > 0 and t < 1):
            rep.err('offers.csv %s: offer_amount >= 0, and offer_tenure_months >= 1 when there is an offer' % r['case_id'])
            continue
        if not r['reason_en'] or not r['reason_hi']:
            rep.warn('offers.csv %s: reason_en and reason_hi must both be filled (1-3 sentences)' % r['case_id'])
        out.append({'case_id': r['case_id'], 'offer_amount': a, 'offer_tenure_months': t,
                    'reason_en': r['reason_en'], 'reason_hi': r['reason_hi']})
    check_ids(out, ids, 'offers.csv', rep)
    return out


# ---------------------------------------------------------------- shared

def check_ids(out, ids, name, rep, key='case_id'):
    got = [r[key] for r in out]
    if len(got) != len(set(got)):
        rep.err('%s: some ids appear more than once' % name)
    missing = set(ids) - set(got)
    extra = set(got) - set(ids)
    if missing:
        rep.err('%s: %d id(s) missing, e.g. %s' % (name, len(missing), sorted(missing)[0]))
    if extra:
        rep.err('%s: %d id(s) not in the input, e.g. %s' % (name, len(extra), sorted(extra)[0]))


def check_layout(repo, problem, rep):
    for f in ('README.md', 'requirements.txt', 'run.py', 'report/summary.md', 'testcases/README.md'):
        if not os.path.isfile(os.path.join(repo, f)):
            rep.err('missing %s' % f)
    tc = {'PS-01': ['testcases/cases.jsonl'], 'PS-02': ['testcases/applications.csv', 'testcases/labels.csv'],
          'PS-03': ['testcases/borrowers.jsonl']}[problem]
    for f in tc:
        if not os.path.isfile(os.path.join(repo, f)):
            rep.err('missing %s' % f)
    p = os.path.join(repo, 'report/summary.md')
    if os.path.isfile(p) and words(p) > 150:
        rep.err('report/summary.md has %d words; the limit is 150' % words(p))
    p = os.path.join(repo, 'testcases/README.md')
    if os.path.isfile(p) and words(p) > 300:
        rep.err('testcases/README.md has %d words; the limit is 300' % words(p))
    for f in ('report/memo.pdf', 'report/deck.pdf'):
        if not os.path.isfile(os.path.join(repo, f)):
            rep.warn('%s not found (needed for judging, not for the automated run)' % f)
    deck = os.path.join(repo, 'report/deck.pdf')
    if os.path.isfile(deck) and os.path.getsize(deck) > 10 * 1024 * 1024:
        rep.err('report/deck.pdf is larger than 10 MB')
    md = os.path.join(repo, 'models')
    if os.path.isdir(md):
        size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(md) for f in fs)
        if size > MODELS_LIMIT:
            rep.err('models/ is %.0f MB; the limit is 500 MB' % (size / 1048576))
        lfs = [f for d, _, fs in os.walk(md) for f in fs
               if os.path.getsize(os.path.join(d, f)) < 200 and open(os.path.join(d, f), 'rb').read(40).startswith(b'version https://git-lfs')]
        if lfs:
            rep.warn('models/ holds Git LFS pointer files; run "git lfs pull" before testing')
    req = os.path.join(repo, 'requirements.txt')
    if os.path.isfile(req):
        txt = open(req, encoding='utf-8').read().lower()
        if re.search(r'(?m)^\s*(torch|tensorflow)\S*.*\+cu', txt) or 'nvidia-' in txt:
            rep.warn('requirements.txt mentions CUDA/GPU packages; the evaluation machine is CPU only')


def load_cases(problem, repo, sample, rep):
    src = SAMPLES[problem] if sample else os.path.join(repo, 'testcases')
    if problem == 'PS-02':
        apps = read_csv(os.path.join(src, 'applications.csv'), rep, PS02_APPS)
        labels = read_csv(os.path.join(src, 'labels.csv'), rep, PS02_LABELS)
        rp = os.path.join(src, 'README.md')
        readme = open(rp, encoding='utf-8').read() if os.path.isfile(rp) else None
        rings = validate_ps02(apps, labels, rep, readme, sample)
        return {'apps': apps, 'rings': rings}
    name = 'cases.jsonl' if problem == 'PS-01' else 'borrowers.jsonl'
    cases = read_jsonl(os.path.join(src, name), rep)
    (validate_ps01 if problem == 'PS-01' else validate_ps03)(cases, rep, sample)
    return {'cases': cases}


def run_entry(problem, repo, data, rep):
    work = tempfile.mkdtemp(prefix='bfb-')
    try:
        if problem == 'PS-02':
            inp = os.path.join(work, 'applications.csv')
            with open(inp, 'w', encoding='utf-8', newline='') as f:
                w = csv.writer(f)
                w.writerow(PS02_APPS)
                for a in data['apps']:
                    w.writerow([a[k] for k in PS02_APPS])
            ids = [a['application_id'] for a in data['apps']]
            outname = 'scores.csv'
        else:
            inp = os.path.join(work, 'cases.jsonl' if problem == 'PS-01' else 'borrowers.jsonl')
            with open(inp, 'w', encoding='utf-8') as f:
                for c in data['cases']:
                    f.write(json.dumps({k: v for k, v in c.items() if k != 'truth'}, ensure_ascii=False) + '\n')
            ids = [c['case_id'] for c in data['cases']]
            outname = 'predictions.csv' if problem == 'PS-01' else 'offers.csv'
        outs = []
        for attempt in (1, 2):
            out = os.path.join(work, 'run%d-%s' % (attempt, outname))
            cmd = [sys.executable, 'run.py', '--input', inp, '--output', out]
            print('  run %d: python run.py --input %s --output %s' % (attempt, inp, out))
            t0 = time.time()
            try:
                p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=TIME_LIMIT_S)
            except subprocess.TimeoutExpired:
                rep.err('run.py did not finish within 20 minutes')
                return None
            print('         finished in %.1f s, exit code %d' % (time.time() - t0, p.returncode))
            if p.returncode != 0:
                rep.err('run.py exited with code %d. Last lines of its error output:\n%s'
                        % (p.returncode, '\n'.join(p.stderr.strip().splitlines()[-15:])))
                return None
            if not os.path.isfile(out):
                rep.err('run.py finished but did not write %s' % outname)
                return None
            outs.append(out)
        if open(outs[0], 'rb').read() != open(outs[1], 'rb').read():
            rep.err('run.py gave different output on two identical runs; the evaluation requires deterministic '
                    'output (fix random seeds, sort before writing)')
        reader = {'PS-01': read_out_ps01, 'PS-02': read_out_ps02, 'PS-03': read_out_ps03}[problem]
        return reader(outs[0], ids, rep)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description='Check a Build for Billions submission (version %s).' % VERSION)
    ap.add_argument('--problem', required=True, choices=['PS-01', 'PS-02', 'PS-03'])
    ap.add_argument('--repo', required=True, help='path to your repository (the folder with run.py)')
    ap.add_argument('--run', action='store_true', help='also run run.py on your test cases and score the output')
    ap.add_argument('--sample', action='store_true',
                    help="use the kit's small sample instead of your testcases folder (size rules relaxed)")
    a = ap.parse_args()
    repo = os.path.abspath(a.repo)
    rep = Report()
    print('bfb_checker %s · %s · %s\n' % (VERSION, a.problem, repo))

    print('1. Package layout')
    if not a.sample:
        check_layout(repo, a.problem, rep)
    elif not os.path.isfile(os.path.join(repo, 'run.py')):
        rep.err('missing run.py')
    print('   %s' % ('ok' if rep.ok() else '%d problem(s)' % len(rep.errors)))

    print('2. Test cases%s' % (' (kit sample)' if a.sample else ''))
    n0 = len(rep.errors)
    data = None
    try:
        data = load_cases(a.problem, repo, a.sample, rep)
    except FileNotFoundError as e:
        rep.err('cannot read test cases: %s' % e.filename)
    print('   %s' % ('ok' if len(rep.errors) == n0 else '%d problem(s)' % (len(rep.errors) - n0)))

    if a.run:
        print('3. Running your entry')
        if not rep.ok() or data is None:
            print('   skipped: fix the problems above first')
        else:
            out = run_entry(a.problem, repo, data, rep)
            if out is not None and rep.ok():
                if a.problem == 'PS-01':
                    s, parts = score_ps01(data['cases'], out)
                elif a.problem == 'PS-02':
                    s, parts = score_ps02(data['rings'], out)
                else:
                    s, parts = score_ps03(data['cases'], out)
                print('   output format ok, deterministic')
                print('   score on these cases: %.1f / 100   %s' % (s, ', '.join(
                    '%s %s' % (k, ('%.3f' % v) if isinstance(v, float) else v) for k, v in parts.items())))

    print()
    for w in rep.warnings:
        print('WARNING ' + w)
    for e in rep.errors:
        print('ERROR   ' + e)
    print('\n%s' % ('PASSED' if rep.ok() else 'FAILED: %d error(s)' % len(rep.errors)))
    sys.exit(0 if rep.ok() else 1)


if __name__ == '__main__':
    main()
