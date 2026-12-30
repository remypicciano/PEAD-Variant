# Limitations

These are known gaps. They limit how much weight to put on the results.

## Data

- **No adjusted prices.** The Stooq files have no adjusted close, so prices
  ignore dividends and any stock split. A scan of the 2018-2026 window found no
  split-like price jumps (the largest jump inside the window is a real event,
  EFOR on 2026-04-23, with heavy volume). Dividends are not modeled, which
  slightly understates long returns.
- **One stock has no earnings.** BKH has prices but no earnings data from
  Yahoo, so it is left out of event-driven trading. It stays in the
  equal-weight benchmark.
- **Yahoo earnings history is a best-effort dataset.** EPS estimates can be
  revised after the fact, and the "Surprise(%)" values are what Yahoo shows
  today. If estimates were revised, the signal has some look-ahead. The data is
  also incomplete before 2018 for several tickers, which sets the common window.
- **Small universe.** 48 stocks, all U.S. small and mid-caps from one hand-made
  list. This is not a broad or sector-balanced universe.
- **Short sample.** 7.87 years, mostly a bull market, with one sharp drawdown
  (2020) and one bear year (2022). Results depend heavily on what the market
  did in that period.

## Strategy and execution

- **Simplified earnings timing.** The confirmation day is the first close
  after the earnings calendar date. For before-open reports that is the same
  day's close; for after-close reports it is the next day's close. Real
  reaction timing differs.
- **No borrow fees or short restrictions.** Shorts pay no stock-loan fee and
  have no locate or hard-to-borrow limits. This flatters short returns.
- **Close-only fills.** Entries, exits and stops all fill at the close with a
  fixed 0.20% slippage. Real fills would differ, especially on gap opens after
  bad earnings.
- **Trailing stop uses closes.** Intraday stop triggers are ignored. A stop
  tested only on closes can lose more than 10% from the best close.
- **No taxes.** Returns are pre-tax.
- **Unopened trades.** Weighted variants cap open positions at 30, so 74
  baseline signals are skipped when slots run out. When cash or slots are
  short, the largest `|surprise|` trades go first, which is itself a rule that
  could be tested.

## Testing

- **Single parameter set.** Parameters (60-day hold, 2% budget, 6% cap, 10%
  stop, 5% threshold) were chosen before looking at results and not tuned. That
  is good for honesty, but each was tested at one value only.
- **No out-of-sample or walk-forward split.** All years are in-sample. The
  full model's threshold and stop were not validated on unseen data.
- **No statistical significance tests.** With 845 trades and overlapping
  holding periods, daily returns are correlated. Confidence intervals or
  bootstraps would show how noisy these numbers are.
- **No event-cost model.** Commissions and slippage are linear; no market
  impact, no spread widening around earnings.

## Interpretation

The project answers "is there a signal here, and how do the planned
enhancements change it?" It does not prove the strategy is investable.
