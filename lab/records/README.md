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

`sizing.json`. Only the position size changes between rows. Every other limit is scaled with the
book so the rules stay identical in relative terms. PAXG 4h, 2020-08 to 2026-12.

| book | share of book | position | strategy | real trades | net | net % | halted |
| --- | --- | --- | --- | --- | --- | --- | --- |
| his capital, 10 USDT | 50% | 5 USDT | s2 breakout | 129 | -0.193 | -1.93% | no |
| his capital, 10 USDT | 50% | 5 USDT | s3 trend | 116 | +1.392 | +13.92% | no |
| his capital, 10 USDT | 100% | 10 USDT | s2 breakout | 33 | -2.043 | -20.43% | yes |
| his capital, 10 USDT | 100% | 10 USDT | s3 trend | 31 | -1.897 | -18.97% | yes |
| scaled paper, 100 USDT | 10% | 10 USDT | s2 breakout | 129 | -0.386 | -0.39% | no |
| scaled paper, 100 USDT | 10% | 10 USDT | s3 trend | 116 | +2.783 | +2.78% | no |
| scaled paper, 100 USDT | 30% | 30 USDT | s2 breakout | 129 | -1.157 | -1.16% | no |
| scaled paper, 100 USDT | 30% | 30 USDT | s3 trend | 116 | +8.349 | +8.35% | no |
| scaled paper, 100 USDT | 100% | 100 USDT | s2 breakout | 33 | -20.433 | -20.43% | yes |
| scaled paper, 100 USDT | 100% | 100 USDT | s3 trend | 31 | -18.972 | -18.97% | yes |

What it shows

- Position size decides survival, and the mechanism is arithmetic, not luck. The halt is a share
  of the book, so a position at half the book draws down half as fast in book terms. The same
  losing streak that ends a rule at 100 percent leaves it alive at 50 percent.
- At his own capital the smallest order the exchange will accept is 5 USDT, which is already half
  the book. Ten and thirty percent of his book are not order sizes that exist. So the only two
  settings available to him are half and full, and they are the difference between a rule that
  finishes +13.9 percent over six years and one that halts at -19 percent and never recovers.
- s2 breakout is not rescued by any size: its gross edge of 19 bps is below the 30 bp round trip,
  so smaller positions only make the same negative edge smaller. Sizing rescues a rule that has
  an edge; it cannot create one.
- Even the rescued rule, +13.9 percent over six and a quarter years, is far below simply holding
  the metal (+82.6 percent). Surviving the halt is not the same as being worth trading.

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
