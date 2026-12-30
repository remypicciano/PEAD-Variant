# PEAD backtest engine.
#
# Runs the full pipeline (data -> events -> signals -> execution -> portfolio),
# tests every planned enhancement against the baseline one at a time, compares
# against benchmarks, prints a summary, and writes web/data/results.json for
# the walkthrough web app.
#
# Run from the project root:
#   python backtest/engine.py

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BACKTEST_DIR = Path(__file__).resolve().parent
if str(BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(BACKTEST_DIR))

from data import MarketData, config as data_config  # noqa: E402
from events import EventData  # noqa: E402
from strategy import Signal, Strategy, StrategyConfig  # noqa: E402
from execution import (  # noqa: E402
    Costs,
    Execute,
    Trade,
    entry_fill_price,
    exit_fill_price,
)
from portfolio import (  # noqa: E402
    Portfolio,
    PortfolioConfig,
    STARTING_CAPITAL,
    POSITION_SIZE,
    MAX_POSITION_WEIGHT,
    MAX_PORTFOLIO_EXPOSURE,
    MAX_OPEN_POSITIONS,
)
from metrics import (  # noqa: E402
    benchmark_equity,
    drawdown_series,
    equal_weight_equity,
    equity_metrics,
    trade_metrics,
)

PROJECT_DIR = BACKTEST_DIR.parent
WEB_DATA_DIR = PROJECT_DIR / "web" / "data"
RESULTS_JSON = WEB_DATA_DIR / "results.json"

COSTS = Costs()
HOLDING_PERIOD = 60
MIN_SURPRISE_THRESHOLD = 5.0  # percent, used only by the "full" model
TRAILING_STOP = 0.10  # 10% from the best close since entry


# --------------------------------------------------------------------------
# Experiment definitions
# --------------------------------------------------------------------------

EXPERIMENTS = [
    {
        "id": "baseline",
        "name": "Baseline",
        "tagline": "The simple rule from the first draft",
        "description": (
            "Long when EPS beat and day+1 close rose. Short when EPS missed and "
            "day+1 close fell. Enter the next close, hold 60 trading days, "
            "allocate 2% of equity per trade. No surprise threshold, no stop."
        ),
        "enhancements": ["Confirmation rule", "Fixed 60-day hold", "Equal 2% sizing"],
        "strategy": StrategyConfig(min_abs_surprise=0.0),
        "portfolio": PortfolioConfig(
            sizing="equal",
            per_trade_budget=POSITION_SIZE,
            max_weight=1.0,
            max_exposure=MAX_PORTFOLIO_EXPOSURE,
            max_positions=10_000,
            trailing_stop=0.0,
        ),
    },
    {
        "id": "surprise_weighted",
        "name": "Surprise-weighted sizing",
        "tagline": "Bigger surprise, bigger position",
        "description": (
            "Same signals as the baseline. The daily batch budget is split in "
            "proportion to the absolute EPS surprise, capped at 6% of equity "
            "per position."
        ),
        "enhancements": ["EPS-surprise-weighted sizing", "6% max position"],
        "strategy": StrategyConfig(min_abs_surprise=0.0),
        "portfolio": PortfolioConfig(
            sizing="surprise",
            per_trade_budget=POSITION_SIZE,
            max_weight=MAX_POSITION_WEIGHT,
            max_exposure=MAX_PORTFOLIO_EXPOSURE,
            max_positions=MAX_OPEN_POSITIONS,
            trailing_stop=0.0,
        ),
    },
    {
        "id": "vol_adjusted",
        "name": "Volatility-adjusted sizing",
        "tagline": "Size = conviction / volatility",
        "description": (
            "Same signals as the baseline. Each trade's share of the batch "
            "budget is proportional to |EPS surprise| / annualised volatility, "
            "capped at 6% of equity. Calmer stocks get more capital for the "
            "same conviction."
        ),
        "enhancements": ["EPS-surprise ranking", "Volatility-adjusted sizing", "6% max position"],
        "strategy": StrategyConfig(min_abs_surprise=0.0),
        "portfolio": PortfolioConfig(
            sizing="surprise_vol",
            per_trade_budget=POSITION_SIZE,
            max_weight=MAX_POSITION_WEIGHT,
            max_exposure=MAX_PORTFOLIO_EXPOSURE,
            max_positions=MAX_OPEN_POSITIONS,
            trailing_stop=0.0,
        ),
    },
    {
        "id": "trailing_stop",
        "name": "Trailing stop",
        "tagline": "Cut a position that reverses 10%",
        "description": (
            "Baseline signals and equal 2% sizing, plus a 10% trailing stop "
            "measured from the best close since entry (inverted for shorts). "
            "The stop is checked on daily closes."
        ),
        "enhancements": ["10% trailing stop", "Equal 2% sizing"],
        "strategy": StrategyConfig(min_abs_surprise=0.0),
        "portfolio": PortfolioConfig(
            sizing="equal",
            per_trade_budget=POSITION_SIZE,
            max_weight=1.0,
            max_exposure=MAX_PORTFOLIO_EXPOSURE,
            max_positions=10_000,
            trailing_stop=TRAILING_STOP,
        ),
    },
    {
        "id": "full",
        "name": "Full model",
        "tagline": "All enhancements together",
        "description": (
            "Require |EPS surprise| >= 5%. Rank by |surprise| / volatility "
            "for sizing, cap each position at 6% of equity, keep total "
            "exposure within 100% and 30 open positions, and use the 10% "
            "trailing stop."
        ),
        "enhancements": [
            "5% minimum surprise",
            "Surprise/volatility sizing",
            "Exposure and position caps",
            "10% trailing stop",
        ],
        "strategy": StrategyConfig(min_abs_surprise=MIN_SURPRISE_THRESHOLD),
        "portfolio": PortfolioConfig(
            sizing="surprise_vol",
            per_trade_budget=POSITION_SIZE,
            max_weight=MAX_POSITION_WEIGHT,
            max_exposure=MAX_PORTFOLIO_EXPOSURE,
            max_positions=MAX_OPEN_POSITIONS,
            trailing_stop=TRAILING_STOP,
        ),
    },
]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def round_series(values, digits=2):
    return [round(float(v), digits) for v in values]


def weekly_curve(history: pd.DataFrame) -> pd.DataFrame:
    indexed = history.set_index("date").sort_index()
    sampled = indexed.resample("W-FRI").last().dropna(how="all")
    return sampled.reset_index()


def count_rejections(events: pd.DataFrame, strategy: Strategy) -> dict:
    return dict(strategy.rejections)


def run_experiment(
    experiment: dict,
    prices: pd.DataFrame,
    events: pd.DataFrame,
) -> dict:
    strategy = Strategy(prices, events, experiment["strategy"])
    signals = strategy.build()

    executor = Execute(prices, signals, COSTS)
    trades = executor.execute_all(signals)

    portfolio = Portfolio(prices, trades, experiment["portfolio"])
    history = portfolio.build()

    equity_stats = equity_metrics(
        history["date"], history["equity"], portfolio.starting_capital
    )
    trade_stats = trade_metrics(portfolio.closed_positions)

    return {
        "id": experiment["id"],
        "name": experiment["name"],
        "tagline": experiment["tagline"],
        "description": experiment["description"],
        "enhancements": experiment["enhancements"],
        "params": {
            "min_abs_surprise": experiment["strategy"].min_abs_surprise,
            "holding_period": experiment["strategy"].holding_period,
            "sizing": experiment["portfolio"].sizing,
            "per_trade_budget": experiment["portfolio"].per_trade_budget,
            "max_weight": experiment["portfolio"].max_weight,
            "max_exposure": experiment["portfolio"].max_exposure,
            "max_positions": experiment["portfolio"].max_positions,
            "trailing_stop": experiment["portfolio"].trailing_stop,
            "slippage": COSTS.slippage,
            "commission": COSTS.commission,
        },
        "signals": signals,
        "trades": trades,
        "history": history,
        "portfolio": portfolio,
        "equity": equity_stats,
        "trade_stats": trade_stats,
        "rejections": count_rejections(events, strategy),
        "exposure_avg": round(float(history["exposure"].mean()), 4),
        "max_open_positions": int(history["open_positions"].max()),
        "open_positions_at_end": len(portfolio.positions),
        "unclosed_cash": round(float(history["cash"].iloc[-1]), 2),
    }


def sample_trade_payload(result: dict, prices: pd.DataFrame) -> dict:
    closed = result["portfolio"].closed_positions
    if not closed:
        return {}

    # First trade taken by this model: neutral, not cherry-picked.
    sample = sorted(closed, key=lambda p: (p.entry_date, p.ticker))[0]
    ticker_prices = prices[prices["ticker"] == sample.ticker].sort_values("date")
    dates = ticker_prices["date"].reset_index(drop=True)

    event_position = dates.searchsorted(sample.event_date)
    entry_position = dates.searchsorted(sample.entry_date)
    exit_position = dates.searchsorted(sample.exit_date)

    window_start = max(0, event_position - 8)
    window_end = min(len(dates), exit_position + 6)

    path = []
    for position in range(window_start, window_end):
        day = dates.iloc[position]
        close = float(ticker_prices.iloc[position]["close"])
        if day < sample.event_date:
            phase = "before"
        elif position == event_position:
            phase = "earnings"
        elif position == entry_position:
            phase = "entry"
        elif position < entry_position:
            phase = "confirmation"
        elif position < exit_position:
            phase = "holding"
        elif position == exit_position:
            phase = "exit"
        else:
            phase = "after"
        path.append({
            "date": day.strftime("%Y-%m-%d"),
            "close": round(close, 2),
            "phase": phase,
        })

    signal = next(
        (
            s for s in result["signals"]
            if s.ticker == sample.ticker and s.entry_date == sample.entry_date
        ),
        None,
    )

    return {
        "ticker": sample.ticker,
        "direction": sample.direction,
        "eps_surprise": round(sample.eps_surprise, 2),
        "volatility": round(sample.volatility, 4),
        "event_date": sample.event_date.strftime("%Y-%m-%d"),
        "entry_date": sample.entry_date.strftime("%Y-%m-%d"),
        "exit_date": sample.exit_date.strftime("%Y-%m-%d"),
        "planned_exit_date": sample.planned_exit_date.strftime("%Y-%m-%d"),
        "entry_price": round(sample.entry_price, 2),
        "exit_price": round(sample.exit_price, 2),
        "entry_fill": round(entry_fill_price(sample.entry_price, sample.direction, COSTS), 4),
        "exit_fill": round(exit_fill_price(sample.exit_price, sample.direction, COSTS), 4),
        "gross_return": round(sample.gross_return, 2),
        "net_return": round(sample.net_return, 2),
        "capital_allocated": round(sample.capital_allocated, 2),
        "exit_reason": sample.exit_reason,
        "confirmation_return": round(signal.confirmation_return, 4) if signal else None,
        "market_timing": signal.market_timing if signal else None,
        "previous_close": round(signal.previous_close, 2) if signal else None,
        "next_close": round(signal.next_close, 2) if signal else None,
        "path": path,
    }


def trade_sample_rows(result: dict, limit: int = 12) -> list[dict]:
    closed = result["portfolio"].closed_positions
    if not closed:
        return []

    # Recent closed trades, one of each direction if possible.
    ordered = sorted(closed, key=lambda p: p.exit_date, reverse=True)
    picks = []
    for trade in ordered:
        if not any(p.ticker == trade.ticker and p.entry_date == trade.entry_date for p in picks):
            picks.append(trade)
        if len(picks) >= limit:
            break

    rows = []
    for p in picks:
        rows.append({
            "ticker": p.ticker,
            "direction": p.direction,
            "event_date": p.event_date.strftime("%Y-%m-%d") if pd.notna(p.event_date) else "",
            "entry_date": p.entry_date.strftime("%Y-%m-%d"),
            "exit_date": p.exit_date.strftime("%Y-%m-%d"),
            "entry_price": round(p.entry_price, 2),
            "exit_price": round(p.exit_price, 2),
            "eps_surprise": round(p.eps_surprise, 2),
            "volatility": round(p.volatility, 4),
            "net_return": round(p.net_return, 2),
            "exit_reason": p.exit_reason,
        })
    return rows


def build_event_examples(events: pd.DataFrame, baseline: dict) -> list[dict]:
    signal_keys = {(s.ticker, s.event_date) for s in baseline["signals"]}

    # Show one full calendar year of events with their outcomes.
    sample_year = 2024
    year_events = events[events["earnings_day"].dt.year == sample_year].copy()
    if year_events.empty:
        sample_year = int(events["earnings_day"].dt.year.max())
        year_events = events[events["earnings_day"].dt.year == sample_year].copy()

    year_events = year_events.sort_values(["earnings_day", "ticker"]).head(12)

    rows = []
    for _, event in year_events.iterrows():
        surprise = float(event["surprise_percent"])
        confirmation = float(event["confirmation_return"])

        if surprise > 0 and confirmation > 0 and (event["ticker"], event["earnings_day"]) in signal_keys:
            outcome = "LONG"
        elif surprise < 0 and confirmation < 0 and (event["ticker"], event["earnings_day"]) in signal_keys:
            outcome = "SHORT"
        elif surprise == 0:
            outcome = "NO TRADE"
        elif (surprise > 0 and confirmation <= 0) or (surprise < 0 and confirmation >= 0):
            outcome = "NO TRADE"
        else:
            outcome = "NO TRADE"

        rows.append({
            "ticker": event["ticker"],
            "earnings_date": event["earnings_date"].strftime("%Y-%m-%d %H:%M"),
            "market_timing": event["market_timing"],
            "eps_estimate": round(float(event["eps_estimate"]), 3),
            "eps_actual": round(float(event["eps_actual"]), 3),
            "eps_surprise": round(surprise, 2),
            "previous_date": event["previous_date"].strftime("%Y-%m-%d"),
            "previous_close": round(float(event["previous_close"]), 2),
            "next_date": event["next_date"].strftime("%Y-%m-%d"),
            "next_close": round(float(event["next_close"]), 2),
            "confirmation_return": round(confirmation * 100, 2),
            "outcome": outcome,
        })
    return rows


def build_curve(variant: dict, spy_equity: pd.Series, ew_equity: pd.Series) -> list[dict]:
    history = variant["history"].copy()
    history["spy"] = spy_equity.values
    history["equal_weight"] = ew_equity.values
    history["drawdown"] = drawdown_series(history["equity"]).values

    weekly = history.set_index("date").resample("W-FRI").last().dropna(how="all").reset_index()

    curve = []
    for _, row in weekly.iterrows():
        curve.append({
            "date": row["date"].strftime("%Y-%m-%d"),
            "equity": round(float(row["equity"]), 2),
            "spy": round(float(row["spy"]), 2),
            "equal_weight": round(float(row["equal_weight"]), 2),
            "drawdown": round(float(row["drawdown"]), 4),
            "exposure": round(float(row["exposure"]), 4),
            "open_positions": int(row["open_positions"]),
        })
    return curve


def signal_analysis(events: pd.DataFrame, baseline: dict) -> dict:
    signals = baseline["signals"]
    longs = sum(1 for s in signals if s.direction == "LONG")
    shorts = sum(1 for s in signals if s.direction == "SHORT")

    # Histogram of surprise magnitudes in 5-point bins from 0 to 50+.
    surprises = events["surprise_percent"].abs().dropna()
    bins = [0, 2, 5, 10, 20, 30, 50, float("inf")]
    labels = ["0-2%", "2-5%", "5-10%", "10-20%", "20-30%", "30-50%", "50%+"]
    counts = pd.cut(surprises, bins=bins, labels=labels, right=False).value_counts()
    histogram = [
        {"bin": label, "count": int(counts.get(label, 0))} for label in labels
    ]

    by_year = {}
    for signal in signals:
        year = str(signal.event_date.year)
        entry = by_year.setdefault(year, {"year": year, "long": 0, "short": 0})
        entry["long" if signal.direction == "LONG" else "short"] += 1

    timing = {"before": 0, "during": 0, "after": 0}
    for signal in signals:
        timing[signal.market_timing] = timing.get(signal.market_timing, 0) + 1

    return {
        "events": int(len(events)),
        "signals": len(signals),
        "long": longs,
        "short": shorts,
        "rejections": baseline["rejections"],
        "histogram": histogram,
        "by_year": [by_year[y] for y in sorted(by_year)],
        "timing": timing,
        "avg_abs_surprise": round(float(surprises.mean()), 2),
        "median_abs_surprise": round(float(surprises.median()), 2),
    }


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main() -> None:
    market = MarketData(data_config)
    loaded = market.load_all()

    prices = loaded["prices"]
    earnings = loaded["earnings"]
    benchmarks = loaded["benchmarks"]
    common_start = loaded["common_start"]
    common_end = loaded["common_end"]

    print("=" * 70)
    print("PEAD BACKTEST")
    print("=" * 70)
    print(f"Universe:        {len(data_config.stocks)} stocks")
    print(f"Prices:          {len(prices):,} rows ({prices['date'].min().date()} to {prices['date'].max().date()})")
    print(f"Earnings:        {len(earnings):,} rows ({earnings['earnings_day'].min().date()} to {earnings['earnings_day'].max().date()})")
    print(f"Common window:   {common_start.date()} to {common_end.date()}")

    event_data = EventData(prices, earnings)
    events = event_data.build()
    print(f"Events:          {len(events):,} earnings events with prices on both sides")

    results = []
    for experiment in EXPERIMENTS:
        result = run_experiment(experiment, prices, events)
        results.append(result)

    # Benchmarks over the same calendar as the strategy history.
    history = results[0]["history"]
    spy_series = benchmark_equity(
        history["date"], benchmarks, "SPY", STARTING_CAPITAL
    )
    ew_series = equal_weight_equity(
        history["date"], prices, STARTING_CAPITAL
    )

    spy_metrics = equity_metrics(history["date"], spy_series, STARTING_CAPITAL)
    ew_metrics = equity_metrics(history["date"], ew_series, STARTING_CAPITAL)

    # ------------------------------------------------------------------ print
    header = f"{'Model':<28}{'End equity':>12}{'CAGR':>9}{'Sharpe':>8}{'Max DD':>9}{'Trades':>8}{'Win %':>8}"
    print("\n" + header)
    print("-" * len(header))
    for r in results:
        e = r["equity"]
        t = r["trade_stats"]
        print(
            f"{r['name']:<28}${e['final_equity']:>11,.0f}{e['cagr']*100:>8.2f}%"
            f"{e['sharpe']:>8.2f}{e['max_drawdown']*100:>8.2f}%"
            f"{t['trades']:>8}{t['win_rate']*100:>7.1f}%"
        )
    for name, m in (("SPY buy & hold", spy_metrics), ("Equal-weight universe", ew_metrics)):
        print(
            f"{name:<28}${m['final_equity']:>11,.0f}{m['cagr']*100:>8.2f}%"
            f"{m['sharpe']:>8.2f}{m['max_drawdown']*100:>8.2f}%"
            f"{'-':>8}{'-':>8}"
        )

    # ------------------------------------------------------------------- JSON
    baseline = results[0]
    full = results[-1]

    spy_at_dates = benchmark_equity(history["date"], benchmarks, "SPY", STARTING_CAPITAL)
    ew_at_dates = equal_weight_equity(history["date"], prices, STARTING_CAPITAL)

    variants_json = []
    for r in results:
        curve = build_curve(r, spy_at_dates, ew_at_dates)
        variants_json.append({
            "id": r["id"],
            "name": r["name"],
            "tagline": r["tagline"],
            "description": r["description"],
            "enhancements": r["enhancements"],
            "params": r["params"],
            "counts": {
                "signals": len(r["signals"]),
                "trades": len(r["trades"]),
                "closed_trades": r["trade_stats"]["trades"],
                "open_at_end": r["open_positions_at_end"],
                "events": len(events),
            },
            "metrics": {
                **r["equity"],
                **r["trade_stats"],
                "exposure_avg": r["exposure_avg"],
                "max_open_positions": r["max_open_positions"],
            },
            "rejections": r["rejections"],
            "curve": curve,
            "trades_sample": trade_sample_rows(r),
        })

    walkthrough = sample_trade_payload(full, prices)

    payload = {
        "meta": {
            "title": "Post-Earnings Announcement Drift",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "universe_size": len(data_config.stocks),
            "starting_capital": STARTING_CAPITAL,
            "costs": {
                "slippage": COSTS.slippage,
                "commission": COSTS.commission,
            },
            "holding_period": HOLDING_PERIOD,
            "threshold": MIN_SURPRISE_THRESHOLD,
            "trailing_stop": TRAILING_STOP,
            "common_start": common_start.strftime("%Y-%m-%d"),
            "common_end": common_end.strftime("%Y-%m-%d"),
        },
        "data": {
            "stocks_requested": len(data_config.stocks),
            "stocks_with_earnings": int(earnings["ticker"].nunique()),
            "stocks_with_prices": int(prices["ticker"].nunique()),
            "price_rows": int(len(prices)),
            "price_start": prices["date"].min().strftime("%Y-%m-%d"),
            "price_end": prices["date"].max().strftime("%Y-%m-%d"),
            "earnings_rows": int(len(earnings)),
            "earnings_start": earnings["earnings_day"].min().strftime("%Y-%m-%d"),
            "earnings_end": earnings["earnings_day"].max().strftime("%Y-%m-%d"),
            "events_rows": int(len(events)),
            "price_source": "Stooq daily files",
            "earnings_source": "Yahoo Finance via yfinance",
            "universe": sorted(set(prices["ticker"])),
        },
        "signals": signal_analysis(events, baseline),
        "events_sample": build_event_examples(events, baseline),
        "walkthrough_trade": walkthrough,
        "benchmarks": {
            "spy": spy_metrics,
            "equal_weight": ew_metrics,
        },
        "variants": variants_json,
        "headline": {
            "baseline_cagr": baseline["equity"]["cagr"],
            "full_cagr": full["equity"]["cagr"],
            "spy_cagr": spy_metrics["cagr"],
            "baseline_sharpe": baseline["equity"]["sharpe"],
            "full_sharpe": full["equity"]["sharpe"],
            "spy_sharpe": spy_metrics["sharpe"],
            "baseline_final": baseline["equity"]["final_equity"],
            "full_final": full["equity"]["final_equity"],
            "spy_final": spy_metrics["final_equity"],
        },
    }

    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_JSON, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, separators=(",", ":"))

    print(f"\nWrote {RESULTS_JSON.relative_to(PROJECT_DIR)} ({RESULTS_JSON.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
