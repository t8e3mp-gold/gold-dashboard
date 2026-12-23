# Records

## The running book, as of 23 December 2026

One strategy, the trend rule. A 30 USDT book, which is the whole account. 9 USDT per position, 30
percent of the book. Four-hour candles on XAUT, the instrument he actually holds. The 20 percent
halt untouched. The dip buy and the breakout are not in the running set any more: they stay in this
record as measured and rejected, not as live books.

Why 9 and not 15: at 15 USDT the same rule's deepest drawdown was 13.11 percent of the book,
leaving 6.89 points before the halt, which one losing streak 1.5 times worse than anything in six
years would end permanently. At 9 USDT the deepest was 8.65 percent, leaving 11.35 points, room for
a streak 2.3 times worse than the sample contains.

Running record, XAUT 4h since March 2026: 12 trades, -3.66 percent, deepest drawdown 5.76 percent,
no halt. Holding the same book over the same window lost 19.44 percent. Twelve trades is a sample
of events, not a track record; the longer evidence for the same rule, over six years on the PAXG
proxy, is in `horizons.json`.

## The release criterion, as approved on 23 December 2026

A rule is only good if its mean net return per trade is positive at 95 percent confidence over the
sample its own edge-to-noise ratio requires, and it beats holding the metal over the same window.

The bar it replaced, withdrawn and kept here with its reasons rather than deleted: 1,000 trades
and a 98 percent win rate. One thousand trades is 54 years of forward record at this rule's rate,
and 139 years if the true edge is half the measured one. 98 percent describes a small-target
scalper, a family this lab measured losing at every horizon and every size; a trend rule wins
about 38 percent of its trades by design.

The keep-going line: 80 percent confidence plus beating holding over the same window keeps a rule
running. It does not make the rule good, and the record says which of the two it is claiming.

Standing line on this run: confidence the mean is positive 14.16 percent on 12 trades and 3
episodes, below the keep-going line, so the trend rule on XAUT is a measurement, not a candidate.
On the six-year PAXG proxy the same rule reaches 79.8 percent confidence and fails the holding
half: +13.92 percent against +82.6 percent for holding. By the new criterion, nothing in this lab
is a candidate yet, and that is the honest state of it.

## The arithmetic behind the retired bar

`gate_math.json`. The trend rule at 9 USDT on PAXG 4h: 116 trades over 6.32 years, 18.4 a year, 19
independent episodes. Mean net after fees 0.2399 percent per trade, standard deviation 3.0913
percent, so the edge is 0.078 of the noise. Win rate 37.9 percent.

| case | trades needed | years at 18.4 a year | episodes |
| --- | --- | --- | --- |
| 95 percent confidence, measured edge | 638 | 34.7 | 104 |
| 99 percent confidence, measured edge | 1102 | 60.0 | 180 |
| 95 percent confidence, edge at half | 2551 | 139.0 | 418 |
| 99 percent confidence, edge at half | 4406 | 240.0 | 722 |

What we have is 116 trades, which puts the confidence that the mean is positive at 79.8 percent,
not 95. At 1,000 trades it would be 99.3 percent, so the count itself is not a foolish number for a
99 percent test: it is simply 54 years away at this rule's trade rate, and 139 years away if the
true edge is half of what the sample shows.

The 98 percent part is the part that cannot be met. A trend rule wins 37.9 percent of its trades by
design: few large wins, many small losses. A 98 percent win rate describes a different family, the
small-target scalper, which is exactly the family this lab measured losing money at every horizon.

So the replacement criterion, in one sentence: the rule must show a positive mean net return per
trade at 95 percent confidence over the number of trades its own edge-to-noise ratio requires, and
it must beat holding the metal over the same window.

Two files, both written by `lab/run_lab.py` and both committed by the daily workflow:

- `summary.json`: the numbers a person reads. Per strategy: trades, win rate, net after fees,
  maximum drawdown, exits by type, refusals by rule, decisions by reason, and the two baselines
  (holding the same book, and doing nothing) on the same line as the result.
- `trades.json`: every closed trade with entry and exit price, quantity, both fees, net result,
  and the reason it opened and closed.

Not here: the full per-candle decision log and the full event list. They are megabytes per run
and the workflow keeps them as an artifact named `lab-decisions` for 30 days.

Everything from here down was produced on the earlier comparison configuration: three books of
10 USDT and two positions at a time, so the three strategies could be compared on equal terms. It is
kept because it is the evidence for what was rejected, and every number in it is reproducible with
the research limits pinned in `lab/risk_gate.py`.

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

## Horizon: the same rules on 4-hour and 1-day candles

`horizons.json`. No parameter was tuned for this. The three strategies run exactly as they run on
5-minute candles, same bar counts, same bands, same stops, so the rule is the same rule and only
its clock changes. PAXG is used for the long window because XAUT candles only start in late March
2026: a different token for the same metal, on the same venue, and the record never mixes them.

Per trade, in basis points of that trade's own notional, against a 30 bp round trip:

| data | window | market | strategy | trades | gross | cost | net |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PAXG 4h | 2020-08 to 2026-12 | +82.6% | s1 dip buy | 282 | -6.0 | 30.0 | -26.0 |
| PAXG 4h | | | s2 breakout | 128 | +19.1 | 30.0 | -0.9 |
| PAXG 4h | | | s3 trend | 116 | +46.3 | 30.0 | +26.2 |
| PAXG 1d | 2020-08 to 2026-12 | +84.1% | s1 dip buy | 48 | -8.5 | 30.0 | -28.5 |
| PAXG 1d | | | s2 breakout | 24 | +203.0 | 30.0 | +182.8 |
| PAXG 1d | | | s3 trend | 22 | +276.0 | 30.0 | +255.7 |
| XAUT 4h | 2026-03 to 2026-12 | -19.4% | s1 / s2 / s3 | 62 / 19 / 12 | +5.5 / -54.1 / -86.3 | 30.0 | all negative |
| XAUT 1d | 2026-03 to 2026-12 | -18.8% | s1 / s2 / s3 | 10 / 1 / 1 | -17.3 / +152.8 / -135.4 | 30.0 | too few to read |

What this answers, stated before the run: is the gross edge positive at longer horizons?

- s1 dip buy: no. Gross is negative at 5 minutes, 4 hours and 1 day. The idea is wrong, not the
  cost, and no horizon rescues it. It should be retired rather than retuned.
- s2 breakout and s3 trend: yes at 4h and 1d. Gross is +19 and +46 bps at 4h, and +203 and +276
  at 1d, against a 30 bp round trip. So at these horizons cost stops being the binding constraint,
  which is exactly the scenario the 5-minute run could not test.

Three caveats that belong next to that result, not after it:

- At 4h every strategy halted in the real book (about -2 USDT each) and the positive numbers are
  shadow: s3's 85 shadow trades earned +4.84 USDT after the halt. So a trend rule is being killed
  by its own losing streak before the trend that pays for it. A 20 percent halt and trend
  following are structurally in conflict at this stake size. That is a design decision for the
  owner, not a bug.
- At 1d the results are real and positive (s2 +4.23, s3 +5.26 USDT) but they rest on 24 and 22
  trades over six years. That is a sample of events, not of trades, and it cannot carry a
  conclusion on its own.
- Holding the same book over the same window returned +8.26 USDT. Even the best rule here made
  less than simply owning the metal in a bull market, with far more work and risk.

## Sizing: what the halt is really doing

`sizing.json`. The book is 30 USDT per strategy, on the owner's instruction, so the sizes that
exist are the ones the exchange will accept: 5 USDT (17 percent), 9 (30), 15 (50), 30 (100). Every
other limit is scaled with the book, so the share is the only thing that moves. PAXG 4h,
2020-08 to 2026-12. Halt untouched, nothing tuned.

| share | position | strategy | trades | net | net % | max drawdown | room below the halt | halted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 17% | 5 USDT | s1 dip buy | 263 | -3.036 | -10.12% | 11.96% | 8.04 | no |
| 17% | 5 USDT | s2 breakout | 129 | -0.193 | -0.64% | 5.29% | 14.71 | no |
| 17% | 5 USDT | s3 trend | 116 | +1.392 | +4.64% | 5.14% | 14.86 | no |
| 30% | 9 USDT | s1 dip buy | 256 | -6.143 | -20.48% | 20.52% | -0.52 | yes |
| 30% | 9 USDT | s2 breakout | 129 | -0.347 | -1.16% | 9.18% | 10.82 | no |
| 30% | 9 USDT | s3 trend | 116 | +2.505 | +8.35% | 8.65% | 11.35 | no |
| 50% | 15 USDT | s1 dip buy | 124 | -6.159 | -20.53% | 20.61% | -0.61 | yes |
| 50% | 15 USDT | s2 breakout | 129 | -0.578 | -1.93% | 14.52% | 5.48 | no |
| 50% | 15 USDT | s3 trend | 116 | +4.175 | +13.92% | 13.11% | 6.89 | no |
| 100% | 30 USDT | s1 dip buy | 60 | -5.987 | -19.96% | 20.11% | -0.11 | yes |
| 100% | 30 USDT | s2 breakout | 33 | -6.130 | -20.43% | 20.43% | -0.43 | yes |
| 100% | 30 USDT | s3 trend | 31 | -5.692 | -18.97% | 20.79% | -0.79 | yes |

What it shows

- Only the trend rule is positive at every size that survives: +4.64, +8.35 and +13.92 percent at
  17, 30 and 50 percent of the book. At 100 percent it halts and never trades again.
- The dip buy is negative at every size and halts from 9 USDT upward. The breakout is negative at
  every size and halts at 30. Neither is rescued by sizing, because sizing rescales an edge and
  cannot create one.
- The halt is a share of the book, so the number that matters is the room left below it. At 15
  USDT the deepest drawdown was 13.11 percent, leaving 6.89 points: a losing streak 1.5 times
  worse than anything in six years ends the rule. At 9 USDT the deepest was 8.65 percent, leaving
  11.35 points, room for a streak 2.3 times worse than the sample contains.
- The share this record argues for is 9 USDT, 30 percent of the book, on the trend rule: it gives
  up 5.6 points of six-year return against 15 USDT and buys a margin that survives a much worse
  streak than the one we have seen.
- The line that matters most: even at its best, the trend rule made +13.92 percent over six and a
  quarter years while simply holding the metal made +82.6 percent. It is worth running as a
  measurement, not as the way to make money.

## How big is the sample, really

A trade count is not a sample size when trades arrive in clusters. An episode here is a cluster of
entries with no gap longer than 30 days.

| data | strategy | trades | real | shadow | months with trades | episodes |
| --- | --- | --- | --- | --- | --- | --- |
| PAXG 4h | s1 dip buy | 282 | 60 | 222 | 75 | 5 |
| PAXG 4h | s2 breakout | 128 | 33 | 95 | 69 | 16 |
| PAXG 4h | s3 trend | 116 | 31 | 85 | 68 | 19 |
| PAXG 1d | s1 dip buy | 48 | 48 | 0 | 31 | 24 |
| PAXG 1d | s2 breakout | 24 | 24 | 0 | 22 | 21 |
| PAXG 1d | s3 trend | 22 | 22 | 0 | 18 | 16 |
| XAUT 4h | s1 / s2 / s3 | 62 / 19 / 12 | all real | 0 | 9 / 8 / 8 | 1 / 2 / 3 |
| XAUT 1d | s1 / s2 / s3 | 10 / 1 / 1 | all real | 0 | 5 / 1 / 1 | 3 / 1 / 1 |

Read the 1-day rows as events, not as a track record: 22 trades in 16 episodes over six years is
22 decisions the rule made about the market, not evidence of a repeatable edge. The 4-hour rows
are the only ones with enough independent episodes to argue about, and there the real trades are a
minority because the halt arrived first.
