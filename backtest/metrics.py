# Performance statistics for the strategy and its benchmarks.

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252


def drawdown_series(equity: pd.Series) -> pd.Series:
    running_peak = equity.cummax()
    return equity / running_peak - 1


def equity_metrics(
    dates: pd.Series,
    equity: pd.Series,
    starting_capital: float,
) -> dict:
    dates = pd.to_datetime(pd.Series(dates)).reset_index(drop=True)
    equity = pd.Series(equity).astype(float).reset_index(drop=True)
    returns = equity.pct_change().fillna(0.0)

    total_return = equity.iloc[-1] / starting_capital - 1
    years = max((dates.iloc[-1] - dates.iloc[0]).days / 365.25, 1e-9)
    cagr = (equity.iloc[-1] / starting_capital) ** (1 / years) - 1

    mean_daily = returns.mean()
    std_daily = returns.std()
    volatility = std_daily * (TRADING_DAYS_PER_YEAR ** 0.5)
    sharpe = (
        mean_daily / std_daily * (TRADING_DAYS_PER_YEAR ** 0.5)
        if std_daily > 0
        else 0.0
    )

    downside = returns[returns < 0]
    downside_std = downside.std()
    sortino = (
        mean_daily / downside_std * (TRADING_DAYS_PER_YEAR ** 0.5)
        if downside_std > 0
        else 0.0
    )

    drawdowns = drawdown_series(equity)
    max_drawdown = float(drawdowns.min())
    calmar = cagr / abs(max_drawdown) if max_drawdown < 0 else 0.0

    return {
        "start_date": dates.iloc[0].strftime("%Y-%m-%d"),
        "end_date": dates.iloc[-1].strftime("%Y-%m-%d"),
        "years": round(years, 2),
        "starting_capital": starting_capital,
        "final_equity": round(float(equity.iloc[-1]), 2),
        "total_return": round(float(total_return), 4),
        "cagr": round(float(cagr), 4),
        "volatility": round(float(volatility), 4),
        "sharpe": round(float(sharpe), 3),
        "sortino": round(float(sortino), 3),
        "max_drawdown": round(max_drawdown, 4),
        "calmar": round(float(calmar), 3),
        "daily_win_rate": round(float((returns > 0).mean()), 4),
    }


def trade_metrics(closed_positions: list) -> dict:
    if not closed_positions:
        return {
            "trades": 0,
            "win_rate": 0.0,
            "avg_trade_return": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "profit_factor": 0.0,
            "best_trade": 0.0,
            "worst_trade": 0.0,
            "avg_holding_days": 0.0,
            "long_trades": 0,
            "short_trades": 0,
            "long_win_rate": 0.0,
            "short_win_rate": 0.0,
            "trailing_stop_exits": 0,
            "scheduled_exits": 0,
            "avg_eps_surprise": 0.0,
        }

    returns = np.array([p.net_return for p in closed_positions])
    wins = returns[returns > 0]
    losses = returns[returns < 0]
    longs = [p for p in closed_positions if p.direction == "LONG"]
    shorts = [p for p in closed_positions if p.direction == "SHORT"]
    holding = [
        max((p.exit_date - p.entry_date).days, 0) for p in closed_positions
    ]

    profit_factor = (
        float(wins.sum() / abs(losses.sum())) if len(losses) and losses.sum() != 0 else 0.0
    )

    return {
        "trades": len(closed_positions),
        "win_rate": round(float((returns > 0).mean()), 4),
        "avg_trade_return": round(float(returns.mean()), 3),
        "avg_win": round(float(wins.mean()), 3) if len(wins) else 0.0,
        "avg_loss": round(float(losses.mean()), 3) if len(losses) else 0.0,
        "profit_factor": round(profit_factor, 3),
        "best_trade": round(float(returns.max()), 2),
        "worst_trade": round(float(returns.min()), 2),
        "avg_holding_days": round(float(np.mean(holding)), 1),
        "long_trades": len(longs),
        "short_trades": len(shorts),
        "long_win_rate": round(
            float(np.mean([p.net_return > 0 for p in longs])), 4
        ) if longs else 0.0,
        "short_win_rate": round(
            float(np.mean([p.net_return > 0 for p in shorts])), 4
        ) if shorts else 0.0,
        "trailing_stop_exits": sum(
            1 for p in closed_positions if p.exit_reason == "trailing_stop"
        ),
        "scheduled_exits": sum(
            1 for p in closed_positions if p.exit_reason == "scheduled"
        ),
        "avg_eps_surprise": round(
            float(np.mean([abs(p.eps_surprise) for p in closed_positions])), 2
        ),
    }


def benchmark_equity(
    dates: pd.Series,
    benchmark_prices: pd.DataFrame,
    ticker: str,
    starting_capital: float,
) -> pd.Series:
    dates = pd.to_datetime(pd.Series(dates)).reset_index(drop=True)
    series = (
        benchmark_prices[benchmark_prices["ticker"] == ticker]
        .set_index("date")["close"]
        .sort_index()
    )
    aligned = series.reindex(series.index.union(dates)).ffill().reindex(dates)
    first_valid = aligned.dropna()
    if first_valid.empty:
        return pd.Series(starting_capital, index=range(len(dates)), dtype=float)
    base = first_valid.iloc[0]
    return (aligned / base * starting_capital).reset_index(drop=True)


def equal_weight_equity(
    dates: pd.Series,
    prices: pd.DataFrame,
    starting_capital: float,
) -> pd.Series:
    dates = pd.to_datetime(pd.Series(dates)).reset_index(drop=True)
    pivot = prices.pivot_table(index="date", columns="ticker", values="close", aggfunc="last")
    aligned = pivot.reindex(pivot.index.union(dates)).ffill().reindex(dates)
    # Keep stocks that already have a price on the first history date so every
    # member enters at the same time with equal weight.
    aligned = aligned.dropna(axis=1, how="any") if aligned.iloc[0].isna().any() else aligned
    normalized = aligned.div(aligned.iloc[0])
    index = normalized.mean(axis=1)
    return (index * starting_capital).reset_index(drop=True)
