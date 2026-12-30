# Portfolio construction and daily mark-to-market simulation.
#
# The portfolio starts with cash only. Signals that enter on the same day form
# a batch. Each batch gets a fixed capital budget (per_trade_budget of equity
# per signal). How that budget is split depends on the sizing mode:
#
#   equal         : every signal in the batch gets the same allocation
#   surprise      : split in proportion to |EPS surprise|
#   surprise_vol  : split in proportion to |EPS surprise| / volatility
#
# Every position is capped at max_weight of equity. Total exposure is capped
# at max_exposure. Open positions are capped at max_positions. A trailing
# stop, when enabled, exits a position when the close moves against it by
# trailing_stop from the best close seen since entry.
#
# Costs mirror execution.py. build() is pure: calling it twice gives the same
# result because all state is reset at the start.

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from execution import (
    Costs,
    Trade,
    entry_fill_price,
    exit_fill_price,
    gross_return_fraction,
)

STARTING_CAPITAL = 100_000
POSITION_SIZE = 0.02  # 2% of equity per trade in the equal-weight baseline
MAX_POSITION_WEIGHT = 0.06  # 6% of equity
MAX_PORTFOLIO_EXPOSURE = 1.00
MAX_OPEN_POSITIONS = 30
MIN_VOLATILITY = 0.05  # floor so 1 / volatility never explodes


@dataclass
class PortfolioConfig:
    starting_capital: float = STARTING_CAPITAL
    sizing: str = "equal"  # "equal", "surprise", "surprise_vol"
    per_trade_budget: float = POSITION_SIZE
    max_weight: float = MAX_POSITION_WEIGHT
    max_exposure: float = MAX_PORTFOLIO_EXPOSURE
    max_positions: int = MAX_OPEN_POSITIONS
    trailing_stop: float = 0.0  # fraction, e.g. 0.10; 0 disables
    costs: Costs = field(default_factory=Costs)


@dataclass
class Position:
    ticker: str
    direction: str
    entry_date: pd.Timestamp
    planned_exit_date: pd.Timestamp
    entry_price: float
    entry_fill: float
    capital_allocated: float
    entry_commission: float
    eps_surprise: float
    volatility: float
    last_price: float
    extreme_price: float
    current_value: float = 0.0


@dataclass
class ClosedPosition:
    ticker: str
    direction: str
    event_date: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    planned_exit_date: pd.Timestamp
    entry_price: float
    exit_price: float
    capital_allocated: float
    eps_surprise: float
    volatility: float
    gross_return: float  # percent
    net_return: float  # percent, on allocated capital
    exit_reason: str  # "scheduled" or "trailing_stop"


class Portfolio:
    def __init__(
        self,
        prices: pd.DataFrame,
        trades: list[Trade],
        config: PortfolioConfig | None = None,
        starting_capital: float | None = None,
    ):
        self.config = config or PortfolioConfig()
        if starting_capital is not None:
            self.config.starting_capital = starting_capital
        self.starting_capital = self.config.starting_capital
        self.costs = self.config.costs
        self.prices = prices
        self.trades = trades
        self.positions: list[Position] = []
        self.closed_positions: list[ClosedPosition] = []
        self.cash = self.starting_capital
        self.close_pivot = prices.pivot_table(
            index="date", columns="ticker", values="close", aggfunc="last"
        )

    # ------------------------------------------------------------------ sizes
    def _raw_scores(self, batch: list[Trade]) -> list[float]:
        if self.config.sizing == "equal":
            return [1.0 for _ in batch]
        if self.config.sizing == "surprise":
            return [abs(trade.eps_surprise) for trade in batch]
        if self.config.sizing == "surprise_vol":
            return [
                abs(trade.eps_surprise) / max(trade.volatility, MIN_VOLATILITY)
                for trade in batch
            ]
        raise ValueError(f"Unknown sizing mode: {self.config.sizing}")

    def _targets(self, batch: list[Trade], equity: float) -> dict[str, float]:
        scores = self._raw_scores(batch)
        mean_score = sum(scores) / len(scores) if scores else 1.0

        targets = {}
        for trade, score in zip(batch, scores):
            desired = equity * self.config.per_trade_budget * (score / mean_score)
            targets[trade.ticker] = min(desired, equity * self.config.max_weight)
        return targets

    # ------------------------------------------------------------------ prices
    def _raw_price(self, ticker: str, day: pd.Timestamp) -> float | None:
        try:
            price = self.close_pivot.at[day, ticker]
        except KeyError:
            return None
        if pd.isna(price):
            return None
        return float(price)

    def _position_value(self, position: Position, price: float) -> float:
        gross = gross_return_fraction(position.entry_fill, price, position.direction)
        return position.capital_allocated * (1 + gross)

    # ------------------------------------------------------------- open/close
    def _close_position(
        self, position: Position, day: pd.Timestamp, close: float, reason: str
    ) -> None:
        exit_fill = exit_fill_price(close, position.direction, self.costs)
        gross = gross_return_fraction(position.entry_fill, exit_fill, position.direction)
        exit_notional = position.capital_allocated * (1 + gross)
        exit_commission = exit_notional * self.costs.commission
        proceeds = exit_notional - exit_commission

        self.cash += proceeds

        net_fraction = (
            proceeds - position.capital_allocated - position.entry_commission
        ) / position.capital_allocated

        self.closed_positions.append(ClosedPosition(
            ticker=position.ticker,
            direction=position.direction,
            event_date=pd.NaT,
            entry_date=position.entry_date,
            exit_date=day,
            planned_exit_date=position.planned_exit_date,
            entry_price=position.entry_price,
            exit_price=close,
            capital_allocated=position.capital_allocated,
            eps_surprise=position.eps_surprise,
            volatility=position.volatility,
            gross_return=gross * 100,
            net_return=net_fraction * 100,
            exit_reason=reason,
        ))

    def _open_position(
        self,
        trade: Trade,
        day: pd.Timestamp,
        close: float,
        notional: float,
    ) -> None:
        entry_fill = entry_fill_price(close, trade.direction, self.costs)
        entry_commission = notional * self.costs.commission

        self.cash -= notional + entry_commission

        position = Position(
            ticker=trade.ticker,
            direction=trade.direction,
            entry_date=day,
            planned_exit_date=trade.exit_date,
            entry_price=close,
            entry_fill=entry_fill,
            capital_allocated=notional,
            entry_commission=entry_commission,
            eps_surprise=trade.eps_surprise,
            volatility=trade.volatility,
            last_price=close,
            extreme_price=close,
            current_value=notional,
        )
        self.positions.append(position)

    # ------------------------------------------------------------------- build
    def build(self) -> pd.DataFrame:
        self.positions = []
        self.closed_positions = []
        self.cash = self.starting_capital

        trading_dates = (
            self.prices["date"].drop_duplicates().sort_values().reset_index(drop=True)
        )

        trades_by_date: dict[pd.Timestamp, list[Trade]] = {}
        for trade in self.trades:
            trades_by_date.setdefault(trade.entry_date, []).append(trade)

        # When capital or slots are limited, stronger surprises go first.
        for batch in trades_by_date.values():
            batch.sort(key=lambda t: (-abs(t.eps_surprise), t.ticker))

        history = []
        previous_equity = self.starting_capital

        for day in trading_dates:
            # 1. Update marks for open positions.
            for position in self.positions:
                price = self._raw_price(position.ticker, day)
                if price is not None:
                    position.last_price = price
                    position.current_value = self._position_value(position, price)

            # 2. Exits: scheduled exit date, or trailing stop on the close.
            remaining = []
            for position in self.positions:
                price = self._raw_price(position.ticker, day)
                if price is None:
                    remaining.append(position)
                    continue

                if day >= position.planned_exit_date:
                    self._close_position(position, day, price, "scheduled")
                    continue

                if self.config.trailing_stop > 0 and day > position.entry_date:
                    if position.direction == "LONG":
                        stop_level = position.extreme_price * (1 - self.config.trailing_stop)
                        triggered = price <= stop_level
                    else:
                        stop_level = position.extreme_price * (1 + self.config.trailing_stop)
                        triggered = price >= stop_level

                    if triggered:
                        self._close_position(position, day, price, "trailing_stop")
                        continue

                    if position.direction == "LONG":
                        position.extreme_price = max(position.extreme_price, price)
                    else:
                        position.extreme_price = min(position.extreme_price, price)

                remaining.append(position)

            self.positions = remaining

            # 3. Entries for today, sized from equity before new positions.
            invested_before = sum(p.current_value for p in self.positions)
            equity_before = self.cash + invested_before
            exposure_room = (
                equity_before * self.config.max_exposure - invested_before
            )
            cash_room = self.cash

            batch = trades_by_date.get(day, [])
            if batch:
                targets = self._targets(batch, equity_before)

                for trade in batch:
                    if len(self.positions) >= self.config.max_positions:
                        break

                    close = self._raw_price(trade.ticker, day)
                    if close is None:
                        continue

                    room = min(exposure_room, cash_room)
                    notional = min(targets[trade.ticker], room)

                    if notional <= 1.0:
                        continue

                    self._open_position(trade, day, close, notional)
                    exposure_room -= notional
                    cash_room -= notional * (1 + self.costs.commission)

            # 4. End-of-day accounting.
            invested = sum(p.current_value for p in self.positions)
            equity = self.cash + invested
            daily_return = (
                (equity - previous_equity) / previous_equity
                if previous_equity != 0
                else 0.0
            )

            history.append({
                "date": day,
                "cash": self.cash,
                "invested": invested,
                "equity": equity,
                "daily_return": daily_return,
                "net_return": (equity - self.starting_capital) / self.starting_capital,
                "open_positions": len(self.positions),
                "exposure": invested / equity if equity > 0 else 0.0,
            })

            previous_equity = equity

        # Copy event dates into closed positions so trade records are complete.
        trades_by_entry = {
            (t.ticker, t.entry_date): t for t in self.trades
        }
        for closed in self.closed_positions:
            trade = trades_by_entry.get((closed.ticker, closed.entry_date))
            if trade is not None:
                closed.event_date = trade.event_date

        return pd.DataFrame(history)
