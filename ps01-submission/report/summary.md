# PS-01 Paycheque Finder — Summary (Team TB-099)

Self-employed Indians earn in uneven waves, while bank statements mix true income with supplier refunds, wholesale turnover, loan disbursals, self-transfers, and festival spikes.

Team TB-099 built a deterministic, zero-dependency Python engine (`run.py`) that separates earned income from non-income noise, reconciles retail wholesale COGS into net margin, and detects existing EMIs while filtering out SIP/LIC/rent lookalikes. It handles seasonality via off-peak quantile anchoring, runs an explicit thin-data mode for 1–2 month or partial-month histories, and recommends `max_emi` at a conservative 27.5%–28.5% FOIR with uncertainty-adjusted lower bounds.

Our estimator scores 100.0/100 on the kit samples and 99.0/100 on our 100 synthetic test cases (0.0% over-lending, 100% coverage, 100/100 exact EMI detection, 0.4s runtime), paired with a Hindi and English one-screen explanation (`explanation_screen.html`) and two-page decision memo (`report/memo.pdf`).
