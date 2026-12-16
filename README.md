# Build for Billions AI Hackathon · Starter kit

Version 0.9 (draft for organiser review). Everything you need to start on any of the three problems:

| Folder | What is in it |
| --- | --- |
| `bfb_checker.py` | The checker. Validates your package and test cases, runs your `run.py` exactly as the evaluation machine will, and scores it on your own cases. Python 3.9+, standard library only. |
| `ps01-paycheque-finder/` | PS-01 schema, 5 sample cases, a baseline entry |
| `ps02-one-person-many-phones/` | PS-02 schema, 200 sample applications with 3 rings, a baseline entry |
| `ps03-the-second-loan/` | PS-03 schema, 5 sample borrowers, a baseline entry |

**No data from True Balance is in this kit, and none will be given.** The samples are invented, only to show the
format. Each problem's README lists the public datasets to learn from; you generate your own synthetic data.

## Five-minute start

```bash
cp -r ps01-paycheque-finder/template my-entry        # pick your problem
cd my-entry && python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python ../bfb_checker.py --problem PS-01 --repo . --run --sample     # the baseline runs on the sample
```

Then replace `run.py` with your own solution, put your 100 test cases (5,000 applications for PS-02) in
`testcases/`, and run the full check before every submission:

```bash
python ../bfb_checker.py --problem PS-01 --repo . --run
```

`PASSED` means the evaluation script can run your entry. The score it prints uses only your own cases; your real
score also uses the organisers' hidden cases and every other team's validated cases.

## Your repository at the commit you submit

```
README.md                 how to run it, what you used
requirements.txt          Python 3.11, pip-installable, CPU only, versions pinned
run.py                    python run.py --input <cases file> --output <output file>
models/                   500 MB or less in total (Git LFS allowed)
testcases/                PS-01: cases.jsonl · PS-02: applications.csv + labels.csv · PS-03: borrowers.jsonl
testcases/README.md       300 words or less: how you built your cases (PS-02: one "Attack family:" line per family)
report/summary.md         150 words or less
report/memo.pdf           the memo your brief asks for
report/deck.pdf           10 MB or less
```

## Evaluation machine

Python 3.11 with your `requirements.txt` installed in a clean environment · 4 CPU cores, 16 GB memory, no GPU ·
**no network** · 20 minutes per cases file · the same input must give the same output twice (fix random seeds,
sort before writing). The organisers remove the `truth` block (PS-02: the labels file) before calling `run.py`.

## Questions

Ask at the online Q&A (see the website), or check the Q&A page first. Schema questions answered there apply to
everyone; the kit will be updated with a new version number if anything changes.
