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

## Shadow results, after the halt

Once a rule hits its halt it stops trading but keeps being scored, on a separate shadow book that
never touches the account. That is the number that says whether these rules are merely
unprofitable, or wrong in a way that carries information.

| strategy | real trades | real net | shadow trades | shadow net on a 10 USDT book | shadow win rate |
| --- | --- | --- | --- | --- | --- |
| s1_dip_buy | 82 | -2.007 (-20.1%) | 1206 | -9.720 (-97.2%) | 5.1% |
| s2_breakout | 69 | -1.987 (-19.9%) | 902 | -9.363 (-93.6%) | 9.8% |
| s3_trend | 76 | -1.881 (-18.8%) | 697 | -8.933 (-89.3%) | 11.2% |

Over 2,805 shadow trades the three rules lose between 89 and 97 percent of a book. With slippage
set to zero they still lose 77 to 90 percent, so it is not slippage and it is not one bad window:
these rules bleed continuously, and the loss is dominated by fees paid on a very large number of
small trades. They are not uninformative; they are informative in the wrong direction, which is
worth knowing before anyone spends a month tuning them.

Shadow trades are not positions and carry no capital. The thousand-trade count includes them and
prints both numbers on one line: 227 real trades plus 2,805 shadow trades, 3,032 counted. Without
shadow mode the halt would have ended the sample at 227.

## Controls: is it the rules or the cost

`controls.json` holds two experiments that are not strategies and are never mixed into the
results above.

The mirror is the opposite side of the same entries, computed as arithmetic on the record. It is
not tradeable: we are spot only and cannot short. Its value is diagnostic.

| strategy | trades in the sample | the rules (long) | the mirror (opposite side) | before fees, long |
| --- | --- | --- | --- | --- |
| s1_dip_buy | 1288 | -11.726 | -4.410 | -3.658 |
| s2_breakout | 971 | -11.351 | -3.087 | -4.132 |
| s3_trend | 773 | -10.814 | -2.908 | -3.953 |

The mirror loses too, and it loses even before fees. So the signal does not carry information we
are reading backwards: it carries almost none at all, slightly negative, and the fees are what
turn "almost none" into a steady bleed. That is the answer to the question the mirror was built
to ask.

The second control charges a 0.075 percent maker fee instead of 0.1, prices fills as resting
limit orders with no slippage, and forbids the exit signal from acting in the first 12 candles.
Stops still apply. Shadow results improve by a fifth to a quarter and stay solidly negative:
s1 -9.720 to -7.915, s2 -9.363 to -7.021, s3 -8.933 to -6.554.

Read together: cheaper execution buys about a quarter of the loss back and no more. A rule needs
a gross edge above 0.3 percent per trade to survive 0.1 percent per side, and none of these three
has a gross edge at all. At this stake size, on this cost structure, better rules are not the
lever. Cheaper execution and fewer, larger moves are.
