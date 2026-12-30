# Simulates execution: turns a signal into a trade with realistic fills.
#
# Costs (from thought_process.md):
#   slippage   : 0.20% of price, against us on entry and exit
#   commission : 0.05% of notional, on entry and on exit
#
# Entries and exits are filled at the close of the signal's entry/exit date.

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from strategy import Signal


@dataclass
class Costs:
    slippage: float = 0.0020  # 0.20%
    commission: float = 0.0005  # 0.05%


@dataclass
class Trade:
    ticker: str
    direction: str
    event_date: pd.Timestamp
    market_timing: str
    eps_surprise: float
    volatility: float
    confirmation_return: float

    entry_date: pd.Timestamp
    entry_price: float  # raw close on entry date
    entry_fill: float  # close adjusted for slippage

    exit_date: pd.Timestamp
    exit_price: float  # raw close on exit date
    exit_fill: float  # close adjusted for slippage

    gross_return: float  # percent, before costs
    percent_return: float  # percent, net of slippage and commission


def entry_fill_price(close: float, direction: str, costs: Costs) -> float:
    if direction == "LONG":
        return close * (1 + costs.slippage)
    return close * (1 - costs.slippage)


def exit_fill_price(close: float, direction: str, costs: Costs) -> float:
    if direction == "LONG":
        return close * (1 - costs.slippage)
    return close * (1 + costs.slippage)


def gross_return_fraction(entry_fill: float, exit_fill: float, direction: str) -> float:
    if direction == "LONG":
        return (exit_fill - entry_fill) / entry_fill
    return (entry_fill - exit_fill) / entry_fill


def net_return_fraction(gross: float, costs: Costs) -> float:
    # Entry commission is charged on the allocated capital. Exit commission
    # is charged on the exit notional, which is capital * (1 + gross).
    return (1 + gross) * (1 - costs.commission) - 1 - costs.commission


class Execute:
    def __init__(self, prices: pd.DataFrame, signals: list[Signal], costs: Costs | None = None):
        self.prices = prices
        self.signals = signals
        self.costs = costs or Costs()
        self._closes = {
            ticker: group.set_index("date")["close"].to_dict()
            for ticker, group in self.prices.groupby("ticker")
        }

    def _get_exec_price(self, signal: Signal) -> tuple[float, float] | None:
        closes = self._closes.get(signal.ticker)
        if closes is None:
            return None

        entry_close = closes.get(signal.entry_date)
        exit_close = closes.get(signal.exit_date)

        if entry_close is None or exit_close is None:
            return None

        return float(entry_close), float(exit_close)

    def execute(self, signal: Signal) -> Trade | None:
        prices = self._get_exec_price(signal)
        if prices is None:
            return None

        entry_close, exit_close = prices
        entry_fill = entry_fill_price(entry_close, signal.direction, self.costs)
        exit_fill = exit_fill_price(exit_close, signal.direction, self.costs)

        gross = gross_return_fraction(entry_fill, exit_fill, signal.direction)
        net = net_return_fraction(gross, self.costs)

        return Trade(
            ticker=signal.ticker,
            direction=signal.direction,
            event_date=signal.event_date,
            market_timing=signal.market_timing,
            eps_surprise=signal.eps_surprise,
            volatility=signal.volatility,
            confirmation_return=signal.confirmation_return,
            entry_date=signal.entry_date,
            entry_price=entry_close,
            entry_fill=entry_fill,
            exit_date=signal.exit_date,
            exit_price=exit_close,
            exit_fill=exit_fill,
            gross_return=gross * 100,
            percent_return=net * 100,
        )

    def execute_all(self, signals: list[Signal]) -> list[Trade]:
        trades = []

        for signal in signals:
            trade = self.execute(signal)
            if trade is not None:
                trades.append(trade)

        return trades
