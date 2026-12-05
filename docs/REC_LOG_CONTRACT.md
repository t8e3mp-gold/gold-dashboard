# Recommendation log — one fixed record per decision

Status: contract, approved 2026-12-05 by the owner (relayed by Instinct): the pipeline scores the outcome, not the agent that made the call; exposure is a whole number 0-100.

Applies to: `data/rec-log.json`, the demo agent that emits decisions, and the pipeline module that scores them.

## Why

The head of this project is the decision, and there is no record of decisions yet. This log stores one fixed record per decision so the same question can be asked a year from now: what did it see, what did it decide, why, at what size, and what happened. The shape is frozen here so two writers (the demo agent and the pipeline) cannot drift.

## The record

One decision = one record. The file is `data/rec-log.json`, append only, newest last, and every record uses the same outer shape as every other module record on the page.

### Outer fields (fixed)

| field | type | rule |
|---|---|---|
| `id` | string | `reclog.<pair>.<YYYYMMDDTHHMMSSZ>`, unique and immutable, e.g. `reclog.xautusdt.20261205T053000Z` |
| `title_ar` | string | display line, e.g. `قرار XAUT — 05 ديسمبر 05:30 القاهرة` |
| `unit` | string | always `rec-decision` |
| `value` | object | the decision, below |
| `source` | object | `{name, url}` — where the price and inputs came from |
| `fetched_at` | string | ISO 8601 UTC, must equal `value.ts_decision` |
| `label` | string | always `simulated` (demo money) |
| `max_age_hours` | number | `87600` — a log entry never goes stale |
| `checked_against` | null | always `null` |
| `track` | string, optional | which demo track produced the record, e.g. `demo_testnet`. Records without it are counted as `demo` |

### `value` fields

| field | type | rule |
|---|---|---|
| `symbol` | string | `XAUT/USDT`, `BNB/USDT`, `ETH/USDT` or `SOL/USDT` |
| `pair_id` | string | `xautusdt`, `bnbusdt`, `ethusdt` or `solusdt` |
| `ts_decision` | string | ISO 8601 UTC, when the decision was made |
| `exposure_pct` | number, at most two decimals | 0-100, percent of demo equity deployed at that moment; `0` means flat. 20 USDT on 4,920 USDT is `0.41`, not `0` and not `1` |
| `direction` | string | `long` or `flat`. `short` is not allowed; leverage is fixed at 1 (spot only) |
| `reason_ar` | string | one sentence, max 140 characters, plain Egyptian Arabic, no number that is not already in this record |
| `invalidation` | object or null | `null` when flat, otherwise `{price: >0, basis: "close_1h_below" or "close_1d_below" or "touch", note_ar: one short sentence}` |
| `size` | object or null | `null` when flat, otherwise `{usdt: notional, units: usdt / price_at_decision.price}` |
| `equity_usdt` | number | demo equity at decision time, so size is checkable |
| `price_at_decision` | object | `{price, venue: "gateio" or "kucoin" or "binance", ts}` |
| `horizon_h` | integer | hours until the outcome is scored (default 24) |
| `fees` | object | `{fee_pct_roundtrip: 0.2, source: "measured demo tier 0.1% + 0.1%"}` |
| `mode` | string | always `demo` |
| `leverage` | integer | always `1` |
| `inputs` | object | `{levels_ts, news_ts, backtest_ts}` — which snapshot fed the decision. Any of the three may be `null` when no such snapshot exists; a missing one is never invented |
| `rules_version` | string | free, non-empty: which gate produced it, e.g. `v2.1-no-time-exit-2026-12-04` or `FT1-2026-12-05`. No fixed pattern |
| `equity_as_of` | string, optional | ISO 8601 UTC. When the equity figure was read, so a stale balance is visible instead of implied fresh |
| `outcome` | object or null | `null` at emit time; filled once later, see Scoring |

`outcome` object: `{status, ts, price, venue, pnl_usdt, pnl_pct, max_adverse_pct, max_favorable_pct, scored_at, scored_by}`.

## Example (flat, the normal case today)

```json
{"id":"reclog.xautusdt.20261205T053000Z","title_ar":"قرار XAUT — 05 ديسمبر 05:30 القاهرة","unit":"rec-decision","value":{"symbol":"XAUT/USDT","pair_id":"xautusdt","ts_decision":"2026-12-05T05:30:00Z","exposure_pct":0,"direction":"flat","reason_ar":"مفيش أفضلية مثبتة على أي قاعدة، فالقرار انتظار.","invalidation":null,"size":null,"equity_usdt":30,"price_at_decision":{"price":3758.89,"venue":"gateio","ts":"2026-12-05T05:30:00Z"},"horizon_h":24,"fees":{"fee_pct_roundtrip":0.2,"source":"measured demo tier 0.1% + 0.1%"},"mode":"demo","leverage":1,"inputs":{"levels_ts":"2026-12-05T03:27:49Z","news_ts":"2026-12-05T03:26:29Z","backtest_ts":"2026-11-29T04:43:19Z"},"rules_version":"stages-60-70-80-90-98","outcome":null},"source":{"name":"recommendation, levels and news modules","url":"https://data-api.binance.vision/api/v3/klines"},"fetched_at":"2026-12-05T05:30:00Z","label":"simulated","max_age_hours":87600,"checked_against":null}
```

## Invariants (enforced by `tools/check_rec_log.py` in CI)

1. Append only. One object per decision. Never edit or delete a past record.
2. The only later write allowed is filling `outcome` once, on the same record, after `horizon_h`.
3. `exposure_pct` is a number 0-100 with at most two decimals. `0` means flat, and then `size` and `invalidation` are `null`. Changed 2026-12-05: an integer would call a 20 USDT position on 4,920 USDT either flat or 1% when the truth is 0.41%.
4. `exposure_pct` > 0 requires `invalidation.price` > 0 and `size.usdt` > 0, and `size.usdt` must equal `equity_usdt × exposure_pct / 100` within 0.5% of the stated size (the tolerance covers the two-decimal rounding of `exposure_pct`, nothing more).
5. Spot only, leverage 1, demo equity only. No short, no margin.
6. The venue in `price_at_decision` is fixed for that record, and the outcome is measured on the same venue. Never mix venues inside one record.
7. The log is stored sorted by `ts_decision`. A record may arrive late (transport lag) and is inserted in its correct position; its id is immutable. Two records may never share an id.
8. `reason_ar`: one sentence, max 140 characters, no number that is not in the record.
9. A wrong record is never edited: emit a new record with `corrects: "<old id>"`.
10. `label` stays `simulated`; the outcome prices are measured from real candles.

## Ids, extra keys and amendments

- Ids are stored in the canonical lowercase form (`reclog.xautusdt.20261205t034058z`). The envelope schema requires lowercase, so a delivered id in any case is stored lowercased and matched case-insensitively; the demo side may keep its own spelling.
- Extra keys are allowed on a record and at the top level (for example `track`), so nothing honest is forced out of shape. Keys that look like private data are refused outright: `balance`, `order_id`, `telegram`, `account`, `screenshot`, `password`, `api_key`, `secret`, `email`.
- Amendments 2026-12-05, settled by the owner (relayed by Instinct): (1) `rules_version` is a free non-empty string; (2) `news_ts` may be `null` when no news snapshot exists, never invented; (3) `equity_as_of` is allowed and wanted; (4) `track` is allowed and extra keys are accepted; (5) `close_1d_below` joins the invalidation bases and the scorer honours the basis — a daily basis is scored on daily closes, not on 1h. Invariant 7 was rewritten the same day to allow honest late arrival instead of forbidding it.

## Scoring

The pipeline scores the outcome; the demo agent does not grade itself. It fills `outcome` once on the same record, after `horizon_h`, from the same venue's 1h candles, net of the fees recorded in the record (`scored_by: "pipeline"`).

- `exposure_pct = 0`: status `flat` after `horizon_h`, `pnl_usdt` and `pnl_pct` 0. Flat decisions are scored too, so the hit rate stays honest.
- `exposure_pct > 0`:
  - `invalidated` if the invalidation is hit before the horizon: a close beyond `invalidation.price` for `basis: close_1h_below` (scored on 1h closes) or `basis: close_1d_below` (scored on daily closes), or a touch for `basis: touch`. The exit price is the invalidation price for `touch` and that candle's close for the close bases.
  - otherwise `expired`, priced at the 1h close at or after the horizon.
  - `win` if `pnl_pct` is above 0 after fees, `loss` if below 0, `flat` if exactly 0.
  - `max_adverse_pct` and `max_favorable_pct` come from the same venue's 1h lows and highs over the window.
- If the decision venue has no candles for the window, status stays `unscored` with a note. Never substitute another venue to fill a gap.

## What the page shows

A new section, `سجل التوصيات`: counters for decisions, open, scored, hit rate, average net pnl after fees and max drawdown; then the newest 20 rows with time, symbol, exposure as a bar, reason, invalidation, size and outcome. Total open exposure is the sum of open records, capped at 100, shown next to the per-decision number. Every number keeps its source and time and the `simulated` label.

## Versioning

`rules_version` records which gate produced a decision. If the field set changes, bump the module version and add a note here. Old records are never rewritten.

## Decision-time context (2026-12-05)

Optional, so a record without it is still valid:

- `inputs.candle_close_ts`: the close of the candle the decision was taken on, so a reader can see the decision was made after the candle closed.
- `book`: the order book the decision looked at, capped so one record never carries a whole book. It must carry exactly `ts`, `venue`, `levels_looked_at` (`bids` and `asks`, each a list of `[price, size]` pairs, at most 20 levels per side), `depth_levels_hashed` (how many levels the hash covers) and `book_sha256` (64 hex characters of the full book at that moment).

The pipeline validates the digest's shape and refuses more than 20 levels per side. It does not score the book yet; it is stored so a later version can test order-book rules without new history.

## What the log is measured against (2026-12-05)

The owner retired the old bar (98% hit rate over 1000+ trades). The target is now: **out of sample, net of fees, the rule must beat buy and hold with a materially lower max drawdown.** A hit rate is a diagnostic and is never headlined.

The summary reports, per `rules_version` and per `symbol`:

- `scored`: scored position decisions in the group (a position decision is a decision with `exposure_pct` > 0; waits are recorded and never counted in the sample)
- `net_return_pct`: the rule's compounded return over its own window, each trade weighted by its `exposure_pct` and net of the fee recorded in the decision
- `max_drawdown_pct`: worst peak-to-trough of that equity curve
- `buy_hold`: the same window, same venue, same pair, one entry and one exit with one roundtrip fee, max drawdown measured on hourly closes
- `excess_return_pct` and `dd_improvement_pct_points`: rule minus buy and hold
- `min_sample` = 30 scored position decisions. Below it the group reports `sufficient: false`, every number is `null`, and the page says "not enough data" with the count. No verdict is shown below the floor.

The exposure cell in the table renders the decimal and a bar whose width is `exposure_pct`, so 0.41% looks like 0.41% and not like nothing.
