# Research tables

Inputs and outputs of the trap-versus-real measurement behind `docs/news-caution-flag.md`. They are
here so the numbers in that document can be checked and re-derived rather than taken on trust.

| file | what it is |
| --- | --- |
| `events.csv` | The releases measured: UTC time, kind, impact, title, source. Built from the BLS schedule pages, the BEA full schedule and the Fed meeting calendar, with same-minute duplicates of the same release collapsed. |
| `measured-xautusdt.csv` | One row per measurable release on Binance XAUT/USDT (2026). |
| `measured-paxgusdt.csv` | The same for PAXG/USDT (2024-2026), the longer sample that carries the statistics. |

Columns in the measured files: `r0`/`r1`/`r4` are log returns from the last pre-release close to 15,
60 and 240 minutes after; `ret = r1/r0`; `cat` is HOLD (`ret >= 0.70`), FADE (`ret <= 0.30` or the
sign reversed) or MIXED; `vol_ratio`, `taker_adv`, `wick_adv`, `pre_adv`, `brk`, `persist`,
`vol_decay`, `rng_bps` and `fade5` are the candidate signals, each computed only from bars that
existed at the 15th minute.

To regenerate:

```
python tools/release_calendar.py research/events.csv          # needs bls.gov reachable; it 403s outside the US
python tools/news_measure.py --klines-dir <dir of *-1m-*.zip> --events research/events.csv --out research
```

The klines are the free archive at `data.binance.vision` (monthly and daily `*-1m-*.zip`), which is
also the only free source that carries taker-buy volume. XAUT/USDT's 1-minute archive starts
2026-03-26, which is why the XAUT sample is nine months and PAXG carries the long history: the two
move together around releases (0.999 correlation across 55 shared events), so the longer series can
inform the shorter one.

The numbers are measured, not settled. Read `docs/news-caution-flag.md` for what they do and do not
support.
