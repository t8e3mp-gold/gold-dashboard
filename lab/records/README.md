# Records

Two files, both written by `lab/run_lab.py` and both committed by the daily workflow:

- `summary.json`: the numbers a person reads. Per strategy: trades, win rate, net after fees,
  maximum drawdown, exits by type, refusals by rule, decisions by reason, and the two baselines
  (holding the same book, and doing nothing) on the same line as the result.
- `trades.json`: every closed trade with entry and exit price, quantity, both fees, net result,
  and the reason it opened and closed.

Not here: the full per-candle decision log and the full event list. They are megabytes per run
and the workflow keeps them as an artifact named `lab-decisions` for 30 days.

## First run, 2026-12-23

XAUT/USDT 5 minute candles, 78,375 closed candles, 2026-03-26 to 2026-12-23, 272 days, one
window and one regime: gold fell 19.0 percent over it.

| strategy | trades | win rate | net on a 10 USDT book | max drawdown | vs holding |
| --- | --- | --- | --- | --- | --- |
| s1_dip_buy | 82 | 9.8% | -2.007 (-20.1%) | 20.10% | worse |
| s2_breakout | 69 | 10.1% | -1.987 (-19.9%) | 20.30% | worse |
| s3_trend | 76 | 17.1% | -1.881 (-18.8%) | 20.17% | better, trivially |
| holding the same book | - | - | -1.903 (-19.0%) | - | - |
| doing nothing | 0 | - | 0.000 | 0.00% | - |

All three hit the 20 percent drawdown halt and stopped. The account as a whole finished at
24.13 USDT from 30, so -19.6 percent, against -19.0 percent for simply holding.

The control with the halt removed is the number that matters most: the same rules would have
lost about 50 percent of each book (247, 208 and 209 trades). The halt is the only component
in this run that produced a better outcome than not having it.

Read it for what it is: three rules that did not work in one falling market, measured with
costs, and a gate that stopped them at a fifth of their book instead of half.

## Every window, not just the long one

`windows.json` runs the same three rules over the last 7, 14, 30, 60 and 95 days of the same
series, with the market's own move beside them (the same book simply held).

| window | market | s1 dip buy | s2 breakout | s3 trend |
| --- | --- | --- | --- | --- |
| 7 days | -1.00% | -7.99% | -8.19% | -8.46% |
| 14 days | -5.01% | -16.73% | -15.64% | -14.65% |
| 30 days | -2.20% | -20.08% halt | -19.25% halt | -20.00% halt |
| 60 days | -10.27% | -20.81% halt | -20.28% halt | -20.36% halt |
| 95 days | -18.22% | -20.08% halt | -20.15% halt | -20.05% halt |

Every window, every rule lost several times the market's own move. In the week gold fell one
percent, each rule lost about eight. That is not a regime effect and it is not direction: it is
churn, cost and an exit that books a small loss each time. The halt lands inside 30 days in
every window.

Which exposes a tension worth naming: the risk gate ends the sample before the thousand-trade
gate can be reached. About 200 to 250 trades is what the lab produces before all three
strategies are halted. A rule that cannot survive its own book cannot be measured by trading
it. The honest ways out are a shadow mode that keeps scoring signals after a halt without
touching the book, or a smaller book per trade so a rule lives long enough to be measured.
Both are decisions for the owner, not for the code.
