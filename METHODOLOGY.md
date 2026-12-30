# Backtesting Methodology

This document describes exactly how the PEAD backtest works: data, event
construction, signals, execution costs, portfolio construction and metrics.
The code that implements it lives in `backtest/`.

## 1. Data

**Universe.** 48 U.S. small and mid-cap stocks, listed in `STOCKS` in
`backtest/data.py`. The list was chosen by the author (Russell 2000 style
names across several sectors).

**Prices.** Stooq daily files in `backtest/data/stooq` (open, high, low,
close, volume). After alignment the price window is
**2018-10-11 to 2026-08-24** (94,848 rows). Stooq has no adjusted close, so
prices are raw. See `LIMITATIONS.md`.

**Earnings.** Yahoo Finance `get_earnings_dates()` through `yfinance`, cached
in `backtest/data/earnings_cache/`. Each row has the earnings timestamp, EPS
estimate, reported EPS and surprise %. 47 of the 48 stocks have earnings data
(BKH has none and is excluded from events). The raw cache holds 4,041 rows back
to 1998; inside the common window there are **1,427 earnings rows**
(2018-10-25 to 2026-09-30).

**Common window.** Every stock must have earnings and prices around the same
dates, so all events are restricted to the overlap
**2018-10-25 to 2026-09-30**. Prices are padded by 10 trading days before and
90 trading days after this window so every valid event has a previous close,
a confirmation day and room for a 60-day hold.

## 2. Events

For each earnings row, `events.py` attaches:

- `previous_*`: the last trading day strictly before the earnings calendar day
- `next_*`: the first trading day strictly after the earnings calendar day
- `confirmation_return = next_close / previous_close - 1`

Events without a trading day on both sides are dropped. This leaves
**1,423 events**.

The earnings timestamp is converted to New York time and classified as
`before`, `during` or `after` the 09:30-16:00 session. This label is recorded
but not used to change the rule.

## 3. Signals

`strategy.py` applies one simple rule to each event:

| EPS surprise | Day+1 return (`confirmation_return`) | Decision |
|---|---|---|
| > 0 | > 0 | LONG |
| < 0 | < 0 | SHORT |
| anything else | | No trade |

- **Threshold (full model only):** require `abs(EPS surprise) >= 5%`.
- **Entry date:** the close of the trading day after the confirmation day
  (two trading days after the earnings calendar day). The decision only uses
  information known at the confirmation close, so the entry price is never
  look-ahead.
- **Exit date:** the close 60 trading days after entry (entry day counts as
  day 1). Signals without enough future prices are dropped.
- **Volatility:** annualised standard deviation of the previous 60 daily
  close-to-close returns, read at the previous close (pre-event). A floor of
  5% is used in sizing.

The baseline produces **845 signals**: 608 long and 237 short. Of 1,423
events, 550 fail the confirmation rule and 28 are too close to the end of the
data to complete a hold.

## 4. Execution

`execution.py` fills every trade at the close of its entry and exit date with
the costs from `thought_process.md`:

- **Slippage:** 0.20% of price, against the trade on entry and exit
  (long buys higher and sells lower; short sells lower and buys higher).
- **Commission:** 0.05% of notional, on entry and on exit.

No borrow fee is charged on shorts. No market impact is modeled beyond
slippage.

Net return on allocated capital is:

`(1 + gross) × (1 - commission) - 1 - commission`

## 5. Portfolio construction

`portfolio.py` simulates one portfolio starting with **$100,000** cash. The
daily loop marks positions at the close, processes exits, opens new entries,
and records equity, cash, exposure and open positions.

**Sizing.** All signals entering on the same day form a batch. Each batch has
a budget of **2% of equity per signal** in the batch. The budget is split by
the model:

- **equal (baseline, trailing stop):** every trade gets the same amount,
  limited only by available cash.
- **surprise:** split in proportion to `|EPS surprise|`.
- **surprise_vol:** split in proportion to `|EPS surprise| / volatility`.

**Caps (weighted variants and full model).** Maximum 6% of equity per
position, maximum 100% total exposure, maximum 30 open positions. When cash,
exposure or slots are short, the largest `|EPS surprise|` trades go first.

**Trailing stop (trailing stop and full model).** Track the best close since
entry (highest for longs, lowest for shorts). If a later close moves 10%
against that level, exit at that close with normal costs. The stop is checked
on daily closes, not intraday.

Every position is closed by the scheduled 60-day exit at the latest.
`Portfolio.build()` resets all state, so calling it twice gives identical
results.

## 6. Benchmarks

Both benchmarks run over the same calendar as the strategy, with the same
starting capital:

- **SPY buy and hold:** SPY close from the Stooq files, normalised to
  $100,000 on the first day.
- **Equal-weight universe:** buy all 48 stocks with equal dollars on the
  first day and hold to the end, no rebalancing, no costs.

## 7. Experiments

`engine.py` tests each enhancement against the baseline separately, as
`docs/STRATEGY.md` asks:

1. **Baseline** — confirmation rule, 60-day hold, equal 2% sizing.
2. **Surprise-weighted sizing** — batch budget split by `|surprise|`, 6% cap.
3. **Volatility-adjusted sizing** — batch budget split by
   `|surprise| / volatility`, 6% cap.
4. **Trailing stop** — baseline plus the 10% trailing stop.
5. **Full model** — 5% minimum surprise, surprise/volatility sizing, 6% cap,
   30-position cap, 10% trailing stop.

All parameters were fixed before looking at results. No parameter was tuned to
improve performance.

## 8. Metrics

- **CAGR:** annualised growth of equity from start to end.
- **Volatility:** annualised standard deviation of daily returns (252 days).
- **Sharpe:** mean daily return / standard deviation × √252 (risk-free rate 0).
- **Sortino:** same, using only the standard deviation of negative days.
- **Max drawdown:** largest peak-to-trough fall in equity.
- **Calmar:** CAGR / |max drawdown|.
- **Win rate:** share of closed trades with positive net return.
- **Profit factor:** sum of winning trade returns / |sum of losing returns|.
- **Exposure:** invested value / equity, averaged over all days.

## 9. Reproducing

```bash
python -m pip install -r requirements.txt
python backtest/engine.py
```

The first run downloads and caches earnings data. Later runs read the cache.
The run takes a few seconds, prints the summary table, and writes
`web/data/results.json` for the walkthrough web app.
