# Turns each earnings event into a row with the prices around it.
#
# For every earnings date we attach:
#   previous_*  : the last trading day before the earnings date
#   next_*      : the first trading day after the earnings date
# These are the only prices the strategy is allowed to look at when it makes
# a decision. Entry and exit prices are looked up later, by execution.py.

from __future__ import annotations

import pandas as pd


class EventData:
    def __init__(self, prices: pd.DataFrame, earnings: pd.DataFrame):
        self.prices = prices
        self.earnings = earnings
        self._prices_by_ticker = {
            ticker: group.sort_values("date").reset_index(drop=True)
            for ticker, group in self.prices.groupby("ticker")
        }

    def _get_surrounding_price(self, event: pd.Series) -> pd.Series | None:
        ticker = event["ticker"]
        earnings_day = event["earnings_day"]

        ticker_prices = self._prices_by_ticker.get(ticker)
        if ticker_prices is None:
            return None

        dates = ticker_prices["date"]
        previous_position = dates.searchsorted(earnings_day, side="left") - 1
        next_position = dates.searchsorted(earnings_day, side="right")

        if previous_position < 0 or next_position >= len(ticker_prices):
            return None

        previous_day = ticker_prices.iloc[previous_position]
        next_day = ticker_prices.iloc[next_position]

        previous_close = float(previous_day["close"])
        next_close = float(next_day["close"])
        day1_return = (next_close - previous_close) / previous_close

        return pd.Series({
            "previous_date": previous_day["date"],
            "previous_open": float(previous_day["open"]),
            "previous_high": float(previous_day["high"]),
            "previous_low": float(previous_day["low"]),
            "previous_close": previous_close,
            "previous_volume": float(previous_day["volume"]),

            "next_date": next_day["date"],
            "next_open": float(next_day["open"]),
            "next_high": float(next_day["high"]),
            "next_low": float(next_day["low"]),
            "next_close": next_close,
            "next_volume": float(next_day["volume"]),

            "confirmation_return": day1_return,
        })

    def build(self) -> pd.DataFrame:
        rows = []
        surrounding = []

        for _, event in self.earnings.iterrows():
            prices = self._get_surrounding_price(event)

            # Edge case: an earnings date with no trading day on one side
            # (first listing day, delisting) cannot be traded.
            if prices is None:
                continue

            rows.append(event)
            surrounding.append(prices)

        if not rows:
            return pd.DataFrame()

        events = pd.DataFrame(rows).reset_index(drop=True)
        surrounding = pd.DataFrame(surrounding).reset_index(drop=True)
        return pd.concat([events, surrounding], axis=1)
