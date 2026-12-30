# PEAD

A Python-based backtesting framework for studying **Post-Earnings Announcement
Drift (PEAD)**. This project stems from deep interest in all things economics,
bridging that with my deep passion of creating things through programming.

**Disclaimer**: I am not a skilled programmer by any means. You will find that a
lot of code is in a less-than-ideal state. I am always trying to improve and get
better, but a project like this stems from such a deep place of interest that I
tend to power through and find ways to make it happen. Most importantly, for my
own learning, I am trying to keep my use of AI extremely limited. That being
said, it can still be useful for debugging and cleaning up VERY bad code (yes –
unfortunately the bar is very low for me), but I take immense pride in being
able to say that I understand what each line of code does in this program.

The project implements a PEAD strategy from end to end:

- Collect historical price data from Stooq and earnings data from yfinance
- Identify earnings events and EPS surprises
- Generate trading signals from earnings surprises and movement one day after
  announcement
- Simulate execution with slippage and commission
- Build a daily portfolio with position sizing, exposure limits and a trailing
  stop
- Compare the baseline and each planned enhancement against SPY and an
  equal-weight benchmark of the universe

The current release is **v1.0** – the full planned scope from the beta is
implemented, tested on the sample and documented, including the parts that did
not work.

## Documentation

- [`docs/STRATEGY.md`](docs/STRATEGY.md) — Strategy design; signals; future research
- [`METHODOLOGY.md`](METHODOLOGY.md) — Backtesting methodology
- [`RESULTS.md`](RESULTS.md) — Results among versions and testing
- [`LIMITATIONS.md`](LIMITATIONS.md) — Known gaps and caveats

## Walkthrough web app

A static walkthrough that shows the whole process – data, events, signals,
execution, portfolio, results – lives in `web/`. It reads the JSON written by
the backtest engine.

```bash
python -m http.server 8000 --directory web --bind 127.0.0.1
```

Then open <http://127.0.0.1:8000>.

## Usage

First clone the repo.

`git clone https://github.com/remypicciano/PEAD-Variant`

Then set up a Python environment (3.10 or newer):

`cd PEAD-Variant`

`python -m venv .venv`

`source .venv/bin/activate`

`pip install -r requirements.txt`

Run the full backtest (all experiments, benchmarks, and the JSON for the web
app):

`python backtest/engine.py`

The first run downloads earnings data and caches it under
`backtest/data/earnings_cache`. Later runs read the cache and finish in a few
seconds.

## Results at a glance

Window 2018-10-11 to 2026-08-24, $100,000 starting capital, costs included.

| Model | CAGR | Sharpe | Max drawdown |
|---|---:|---:|---:|
| Baseline | 3.09% | 0.54 | -9.43% |
| Surprise-weighted sizing | 3.46% | 0.54 | -11.80% |
| Volatility-adjusted sizing | 3.57% | 0.57 | -9.91% |
| Trailing stop | -0.74% | -0.15 | -13.06% |
| Full model | -0.68% | -0.14 | -12.51% |
| SPY buy and hold | 15.51% | 0.84 | -33.72% |
| Equal-weight universe | 12.28% | 0.60 | -38.42% |

The baseline and the sizing improvements make money, but they do not beat
passive benchmarks. The trailing stop made the strategy worse. Full details
and reasoning are in [`RESULTS.md`](RESULTS.md).

## Current Status

**Version:** 1.0

Implemented from the beta wish-list:

- Rank-based trade selection (surprise and surprise/volatility)
- Volatility-adjusted position sizing
- EPS-surprise-weighted sizing
- Position, exposure and open-position limits
- Trailing stop exits
- Execution costs (0.20% slippage, 0.05% commission)
- Benchmarks (SPY buy and hold, equal-weight universe)
- Idempotent portfolio simulation and corrected return accounting
- Full documentation and a process walkthrough web app

Still open for future work: out-of-sample testing, a larger and more diverse
universe, dividend/split adjustment, short borrow costs, alternative stop
rules and statistical significance tests. See [`LIMITATIONS.md`](LIMITATIONS.md).
