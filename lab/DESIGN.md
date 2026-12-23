# Strategy lab: one page

Three independent strategies, one deterministic gate, one shared paper account, and records
honest enough to compare them against each other and against doing nothing.

Everything here is simulated. No exchange keys, no server, no always-on process, no model in
the execution path. Spot only, long only: the account can own an asset and sell it, and has
no way to borrow, short or lever.

## Why it exists

The live rule v2.2 has produced no signal since 7 December, so the thousand-trade gate is not
moving. One strategy at a time cannot generate a sample; three running in parallel can, and
their logs can be compared. The point is not that three strategies are better than one. The
point is that we stop waiting and start measuring.

## The path every order takes

    closed candle -> strategy intent -> sizing -> risk gate -> fill -> record

- A strategy sees only closed candles up to the current one. A signal on candle `i` fills at
  the open of candle `i+1`, never at the close that produced it.
- A strategy returns an intent: enter, exit, or nothing, plus the reason in words.
- Sizing is fixed notional, not a fit: 10 USDT per position, the whole book of that strategy.
  Named arbitrary in the code.
- The gate is a pure function. Same order and same state give the same verdict, always.
- A refused order is recorded with the code and the number that broke the limit. Nothing is
  dropped silently.

## Account model

One paper account of 30 USDT, split into three books of 10 USDT, one per strategy. The books
are separate so each strategy's profit, loss and drawdown are its own and cannot be borrowed
from a neighbour. The gate sits above all three and sees the whole account, so exposure and
daily loss are enforced across strategies, not per strategy.

## Limits, and where each number comes from

| Limit | Value | Source |
| --- | --- | --- |
| Start capital | 30 USDT | owner, 25 Nov: virtual capital is 30 USDT only |
| Max notional per position | 10 USDT | derived: half the exposure cap |
| Max total exposure | 20 USDT | derived: two thirds of capital, the same cap used on 22 Dec |
| Max open positions | 2 | derived: exposure cap divided by position cap |
| Max daily loss | 2 USDT | derived: a third of the 6 USDT total drawdown budget |
| Max strategy drawdown | 20% | owner, 25 Nov: 20% max strategy drawdown |
| Min notional | 5 USDT | exchange rule, not a preference |
| Fee per side | 0.1% | measured on the demo account, 27 Nov |
| Slippage per side | 5 bp | arbitrary, reported separately as a sensitivity |

Every limit is an entry limit. Exits are checked only for structure: you may sell what you
hold, and only that much. A gate that can refuse to close a losing position has turned a risk
limit into a larger risk.

## Shadow mode, and why the halt is still absolute

A strategy that hits its 20 percent drawdown halt holds nothing and its book is frozen for good.
But it keeps being evaluated on every closed candle, and what it would have done is recorded as a
shadow trade: same entry, same exit, same fees, same stop, on a separate shadow book.

The shadow book never touches equity, exposure, open positions or the drawdown calculation, and a
test proves it: the same run with shadow on and shadow off produces identical book equity, byte
for byte, and differs only in the shadow record. Shadow numbers are labelled as not money in the
record, and the real numbers are labelled as the book, so nobody can later mistake one for the
other.

Why do this at all: a rule that cannot survive its own book still has something to teach, and a
sample that stops at the halt can never reach a thousand trades. The thousand-trade count
therefore includes shadow trades and says so on the line where it is printed. Shadow trades carry
no capital and no risk; they are a measurement, not a position.

## Costs

Fees are 0.1% per side, charged on both the entry and the exit, so a round trip costs 0.2% of
notional before slippage. With the arbitrary 5 bp per side, the move a trade must make to
break even is about 0.3%. At 10 USDT per position that is 0.03 USDT per trade. Small in
absolute terms, decisive in a market where a scalping edge is a fraction of a percent.

## Records

- `records/summary.json`: per strategy, trades, win rate, net result after fees, maximum
  drawdown, refusals by code, decisions by reason, plus the data range and a fingerprint of
  the candle series. This is what the dashboard and the report read.
- `records/trades.json`: every closed trade, with entry and exit price, quantity, fees, net
  result, why it opened and why it closed.
- The full per-candle decision log (every candle, every strategy, including the decisions not
  taken) is written by the workflow as an artifact, not committed. It is megabytes per run
  and the repository already carries too much history.

## The release criterion

A rule is only good if two things hold: its mean net return per trade is positive at 95 percent
confidence over the sample its own edge-to-noise ratio requires, and it beats holding the metal
over the same window. The owner approved this on 23 December 2026.

It replaced a bar of 1,000 trades at a 98 percent win rate. Both parts are kept in the record with
their reasons rather than deleted: 1,000 trades is 54 years of forward record at this rule's rate
of 18.4 a year, and 98 percent describes a small-target scalper, a family this lab measured losing
at every horizon and size.

The keep-going line is lower than the criterion on purpose: 80 percent confidence plus beating
holding is enough to keep a rule running, and not enough to declare it good. Every daily record
prints the confidence it currently stands at, so the number moves as trades accumulate instead of
arriving as a verdict decades later.

## What this proves, and what it only assumes

Proven by test: the gate refuses each limit at its boundary and allows exactly at it; exits
are never blocked by loss or drawdown halts; fees are charged on both sides; accounting
balances to the cent; no look-ahead in the fill model.

Assumed, not proven: that any of the three strategies has an edge after costs. The earlier
work tested 32 rule families and all were negative after fees. This lab is built to find that
out faster and to keep the record when it does.

## What it will not do

Trade real money. Hold a key. Run on a server. Let a model place or size an order. A model may
annotate a decision afterwards; it may never be inside the loop that produces one.
