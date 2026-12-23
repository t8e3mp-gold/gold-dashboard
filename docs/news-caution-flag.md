# The news caution flag — specification

Status: **specification only. Not implemented in the feeder, and not approved to run.** The owner
approved the research that produced this; adopting a threshold is a separate decision.

## What it is

A warning attached to a US release's first move, saying the move looks like one that often gives
itself back. It is a caution, not a prediction and not a trade signal. The measured basis is a
difference between roughly one in four and roughly one in three, which is enough to say "careful" and
nowhere near enough to say "fade this".

## What it is not

- Not a buy or sell instruction. Nothing in the measurement supports trading this.
- Not a probability of a reversal for the specific event in front of the reader. It is the share of
  similar-looking past moves that gave back, and the message must say so in those words.
- Not a replacement for the release analysis. It says nothing about whether the number was a
  surprise, only about the shape of the price reaction.

## The measurement it rests on

Binance 1-minute bars, `data.binance.vision`, US releases from the BLS, BEA and Fed schedules, 2026
for XAUT/USDT (the pair's 1-minute archive starts 2026-03-26) and 2024-2026 for PAXG/USDT as the
longer sample. XAUT and PAXG move together around releases (correlation 0.999 on 15-minute and
60-minute returns across 55 shared events, mean absolute difference 2.6 bps), which is what allows the
three-year PAXG sample to inform the XAUT rule.

Definitions: `r0` is the move from the last pre-release close to the close of the 15th minute after;
`r1` the same to the 60th. `ret = r1 / r0`. **HOLD** when `ret >= 0.70`, **FADE** when `ret <= 0.30`
or the sign reversed, MIXED in between. Events with `|r0| < 5 bps` are not classified.

Base rates (all releases with a measurable move):

| sample | events | HOLD | FADE |
| --- | --- | --- | --- |
| XAUT/USDT 2026 | 56 | 70% | 18% |
| PAXG/USDT 2024-2026 | 178 | 60% | 24% |

The flag's discriminator — the adverse wick, i.e. how much of the first-15-minute range the bar gave
back before closing:

| adverse wick | XAUT fade rate | PAXG fade rate |
| --- | --- | --- |
| >= 35% of the range | 23% (n=13) | 31% (n=45) |
| < 35% of the range | 16% (n=43) | 22% (n=133) |
| all events | 18% (n=56) | 24% (n=178) |

That is the whole of the evidence: a 5-9 point lift in the fade rate. At a 50% wick the effect
disappears (PAXG 26% against a 24% base, n=19), which is why the threshold is 35% and not "half the
range". Ranking the wick against its recent median rather than a fixed share separates slightly better
(PAXG 29% vs 19%, XAUT 21% vs 14%) but needs a rolling reference and recalibration; the fixed 35% is
specified here because it is reproducible without state.

Release priors, for context in the same message (PAXG, n in brackets): CPI 72% hold (32), FOMC 67%
(21), PCE 80% (10), PPI 54% (24), NFP 42% (33). The CPI-NFP difference is +29 points, z=2.40,
p=0.017 unadjusted across four kinds tested, so it is suggestive and must not be presented as settled.
GDP has too few measurable events (1 on XAUT, 3 on PAXG) to carry any prior at all.

Signals that were tested and **failed**, and must not appear in the flag: volume multiple, taker-buy
imbalance, breakout beyond the pre-release range (94% of moves clear it), persistence of the 15
one-minute bars, volume decay, minute range, and the pre-release "leak" hypothesis (predictive raw,
gone once the size of the spike is controlled). Several flipped direction between the two symbols,
which is what noise looks like.

Economics, so nobody mistakes this for a strategy: chasing the first 15 minutes to the 60th pays
+2.3 bps on XAUT (t=0.40) and +0.7 on PAXG (t=0.27); fading it pays the mirror. Standard Binance spot
taker fees are 20 bps round trip. Every t-statistic is between 0.27 and 0.51.

## What it computes, and when

Inputs: 1-minute klines for XAUT/USDT (open, high, low, close), and the release minute `T` from the
release calendar (`tools/release_calendar.py`), which gives the exact UTC minute.

Evaluate once, at the close of the 15th bar after `T` — that is, at `T + 15 min`, using bars
`T .. T+14` (bar open times). Nothing earlier: the first five minutes are 57-71% of the eventual
one-hour move, so a flag raised at minute 5 would be judging an unfinished bar. Nothing later: after
minute 15 the decision has already been made by the reader.

```
r0          = ln(close[T+14] / close[T-1])
range15     = max(high[T..T+14]) - min(low[T..T+14])
if r0 > 0:  adverse = (max(high[T..T+14]) - close[T+14]) / range15
else:       adverse = (close[T+14] - min(low[T..T+14])) / range15
```

Fire the flag when **all** of these hold:

1. `|r0| >= 5 bps` — below that there is no move to judge, and the classification is undefined.
2. `adverse >= 0.35`.
3. The release kind is CPI, NFP, PCE, PPI or FOMC (the kinds with a measured sample; GDP excluded).
4. All 16 bars are present and `range15 > 0`.

If any input is missing — a gap in the klines, no bar at the release minute, a release the calendar
did not have — the flag says nothing at all. It must never fire on a guess, and it must never
estimate the missing bar from a neighbouring one.

## The wording it produces

Arabic, for the app. Placeholders in braces are filled from the computation; the numbers that come
from the measurement are printed as they are in this document and must not be rounded into a claim.

```
⚠️ احتمال ارتداد — {release_title_ar}
الحركة الأولى بعد الخبر: {direction_ar} {abs_r0_bps} نقطة أساس في أول 15 دقيقة،
لكن الشمعة أغلقت راجعة {adverse_pct}% من مداها — يعني السعر اخترق وتراجع جوّه.

في البيانات المقاسة، الحركات اللي شكلها كده بترتد بالكامل في {31}% من الحالات
على PAXG (عينة 45) و{23}% على XAUT (عينة 13)، مقابل {24}% و{18}% للحركات العادية.
و{kind_prior_ar}

ده تحذير مش توصية: مش معناه إن الحركة مش حقيقية، ومش إشارة دخول أو خروج.
```

`{kind_prior_ar}` is one of, verbatim:
- CPI: `CPI بيثبت أكتر من غيره: 72% من حركاته الأولى بتفضل (عينة 32).`
- NFP: `NFP أقلها ثباتاً: 42% بس بتفضل (عينة 33).`
- PCE: `PCE بيثبت غالباً: 80% (عينة 10).`
- FOMC: `FOMC بيثبت في 67% من الحالات (عينة 21).`
- PPI: `PPI قريب من النص: 54% (عينة 24).`

When the release kind has no prior (GDP), that line is omitted rather than filled with a weak number.

If the flag does not fire, the feeder says nothing about the shape of the move. Silence is the
correct output: a "the move looks real" message would be a claim the data does not support (HOLD is
the base case at 60-70%, so "looks real" carries no information).

## What it must not do

- Must not fire without all 16 bars and a calendar release minute.
- Must not state or imply a probability for the event in hand, only the historical share of similar
  moves, with the sample size.
- Must not call the move a trap, a fake, or a stop hunt. The measurement cannot see intent.
- Must not recommend entering or exiting anything, and must not appear in the recommendation module.
- Must not carry the numbers forward from memory: they come from the measurement table, and if the
  table is re-measured the wording's figures are updated with it.
- Must not fire twice for the same release minute.

## Where it plugs in, and how it is re-measured

The feeder (`tools/candidates.py`, the 5-minute pass that already fetches 1-minute klines and knows
the release minute from the calendar) is the natural place: it has both inputs in hand at `T+15`.

Re-measurement, whenever the owner wants the basis refreshed:

```
python tools/news_measure.py --klines-dir <archive of *-1m-*.zip> --events research/events.csv
```

That writes `research/measured-<symbol>.csv` and prints the base rates, the per-kind hold rates and
the walk-forward signal table this specification quotes. If a number in this document and a number
from that command disagree, the command is right and this document is stale.
