# Strategy logic only: decides whether an event becomes a signal and when
# that signal would enter and exit. It does not touch cash or portfolio state.

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

HOLDING_PERIOD = 60  # trading days
VOLATILITY_WINDOW = 60  # trading days used to estimate volatility
TRADING_DAYS_PER_YEAR = 252


@dataclass
class Signal:
    ticker: str
    event_date: pd.Timestamp
    direction: str  # "LONG" or "SHORT"
    eps_surprise: float  # percent, e.g. 12.5 means +12.5%
    market_timing: str  # "before", "during", "after"
    entry_date: pd.Timestamp  # close of the day after confirmation
    exit_date: pd.Timestamp  # planned exit at the close
    confirmation_return: float  # day+1 return used for confirmation
    volatility: float  # annualised volatility before the event
    previous_close: float
    next_close: float


@dataclass
class StrategyConfig:
    min_abs_surprise: float = 0.0  # percent; 0 means no threshold
    holding_period: int = HOLDING_PERIOD
    require_confirmation: bool = True


class Strategy:
    def __init__(
        self,
        prices: pd.DataFrame,
        events: pd.DataFrame,
        config: StrategyConfig | None = None,
    ):
        self.prices = prices
        self.events = events
        self.config = config or StrategyConfig()
        self.rejections = {
            "below_threshold": 0,
            "zero_surprise": 0,
            "no_confirmation": 0,
            "no_exit_dates": 0,
        }
        self._trading_dates = {
            ticker: group.sort_values("date")["date"].reset_index(drop=True)
            for ticker, group in self.prices.groupby("ticker")
        }
        self._volatility = self._precompute_volatility()

    def _precompute_volatility(self) -> dict[str, pd.Series]:
        # Annualised rolling standard deviation of daily returns. The value
        # is read at previous_date, so only pre-event prices are used.
        result = {}

        for ticker, group in self.prices.groupby("ticker"):
            close = group.sort_values("date").set_index("date")["close"]
            daily_returns = close.pct_change()
            rolling = daily_returns.rolling(VOLATILITY_WINDOW).std()
            result[ticker] = rolling * (TRADING_DAYS_PER_YEAR ** 0.5)

        return result

    def _lookup_volatility(self, ticker: str, day: pd.Timestamp) -> float:
        series = self._volatility.get(ticker)
        if series is None:
            return 0.0

        value = series.asof(day)
        if pd.isna(value):
            # Not enough history yet; fall back to a neutral 30% volatility.
            return 0.30
        return float(value)

    def _get_entry_exit(
        self, ticker: str, confirmation_date: pd.Timestamp
    ) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        trading_dates = self._trading_dates.get(ticker)
        if trading_dates is None:
            return None

        confirmation_position = trading_dates.searchsorted(confirmation_date)
        entry_position = confirmation_position + 1  # day after confirmation
        exit_position = entry_position + self.config.holding_period - 1

        if exit_position >= len(trading_dates):
            return None

        return trading_dates.iloc[entry_position], trading_dates.iloc[exit_position]

    def _eval_event(self, event: pd.Series) -> Signal | None:
        eps_surprise = float(event["surprise_percent"])
        previous_close = float(event["previous_close"])
        next_close = float(event["next_close"])
        confirmation_return = (next_close - previous_close) / previous_close

        if eps_surprise == 0:
            self.rejections["zero_surprise"] += 1
            return None

        if abs(eps_surprise) < self.config.min_abs_surprise:
            self.rejections["below_threshold"] += 1
            return None

        if self.config.require_confirmation:
            if eps_surprise > 0 and confirmation_return > 0:
                direction = "LONG"
            elif eps_surprise < 0 and confirmation_return < 0:
                direction = "SHORT"
            else:
                self.rejections["no_confirmation"] += 1
                return None
        else:
            if eps_surprise > 0:
                direction = "LONG"
            else:
                direction = "SHORT"

        dates = self._get_entry_exit(event["ticker"], event["next_date"])
        if dates is None:
            self.rejections["no_exit_dates"] += 1
            return None

        entry_date, exit_date = dates
        volatility = self._lookup_volatility(event["ticker"], event["previous_date"])

        return Signal(
            ticker=event["ticker"],
            event_date=event["earnings_day"],
            direction=direction,
            eps_surprise=eps_surprise,
            market_timing=event["market_timing"],
            entry_date=entry_date,
            exit_date=exit_date,
            confirmation_return=confirmation_return,
            volatility=volatility,
            previous_close=previous_close,
            next_close=next_close,
        )

    def build(self) -> list[Signal]:
        signals = []

        for _, event in self.events.iterrows():
            signal = self._eval_event(event)
            if signal is not None:
                signals.append(signal)

        return signals
