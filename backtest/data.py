# Market data layer for the PEAD backtest.
#
# Prices come from the Stooq daily files checked into backtest/data/stooq.
# Earnings dates, EPS estimates, reported EPS and surprise % come from
# yfinance and are cached in backtest/data/earnings_cache so the backtest is
# reproducible offline after the first run.
#
# Known limitation: the Stooq files carry no adjusted close. Prices are raw
# (unadjusted for splits and dividends). See LIMITATIONS.md.

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import time

import pandas as pd
import yfinance as yf


PROJECT_DIR = Path(__file__).resolve().parent.parent
STOOQ_DIR = Path(__file__).resolve().parent / "data" / "stooq"
EARNINGS_CACHE_DIR = Path(__file__).resolve().parent / "data" / "earnings_cache"

STOCKS = [
    "AAON", "ABG", "ACIW", "ADC", "ADEA",
    "AIT", "ALRM", "AMN", "ANF", "APOG",
    "ARCB", "ARLO", "EFOR", "BCPC",
    "BCO", "BDC", "BGS", "BKH", "BOOT",
    "CALM", "CARG", "CCOI", "CENTA", "CHEF",
    "CNXN", "CVCO", "CVLT", "DCI", "DIOD",
    "DNOW", "EAT", "EEFT", "ENSG", "EPR",
    "EXPO", "FCFS", "FSS", "GATX", "GBCI",
    "GEO", "GHC", "HCC", "HNI",
    "IBOC", "KFY", "MGEE", "MRCY", "UFPI",
]

BENCHMARK_TICKERS = ["SPY"]

START_DATE = date(1980, 1, 1)
END_DATE = date(2026, 12, 31)
LOOKBACK_DAYS = 10
# Padding after the common earnings window. A signal needs ~2 days to confirm
# plus a 60-trading-day holding period, so we keep enough prices after the
# last earnings event to let late signals finish their hold.
LOOKFORWARD_DAYS = 90
EARNINGS_FETCH_RETRIES = 3
EARNINGS_FETCH_DELAY = 2
EARNINGS_PAGE_SIZE = 100


## Building an index of the Stooq files once makes ticker lookups instant. ##

def build_file_index(root: Path) -> dict[str, Path]:
    index: dict[str, Path] = {}

    for path in root.rglob("*.us.txt"):
        ticker = path.name.removesuffix(".us.txt").upper()
        index[ticker] = path

    return index


@dataclass
class DataConfig:
    stocks: list[str]
    start_date: date
    end_date: date
    lookback_days: int
    lookforward_days: int


config = DataConfig(
    stocks=STOCKS,
    start_date=START_DATE,
    end_date=END_DATE,
    lookback_days=LOOKBACK_DAYS,
    lookforward_days=LOOKFORWARD_DAYS,
)


class MarketData:
    def __init__(self, data_config: DataConfig):
        self.file_index = build_file_index(STOOQ_DIR)
        self.config = data_config
        self.stocks = data_config.stocks

    def _read_price_file(self, ticker: str) -> pd.DataFrame:
        path = self.file_index[ticker]
        return pd.read_csv(path)

    def _clean_prices(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.rename(columns={
            "<TICKER>": "ticker",
            "<PER>": "period",
            "<DATE>": "date",
            "<TIME>": "time",
            "<OPEN>": "open",
            "<HIGH>": "high",
            "<LOW>": "low",
            "<CLOSE>": "close",
            "<VOL>": "volume",
            "<OPENINT>": "open_interest",
        })

        df = df[["ticker", "date", "open", "high", "low", "close", "volume"]].copy()
        # Stooq writes "AAON.US"; keep a clean ticker so joins are exact.
        df["ticker"] = df["ticker"].str.upper().str.removesuffix(".US")
        df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")

        numeric_columns = ["open", "high", "low", "close", "volume"]
        for column in numeric_columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")

        df = df.dropna()
        df = df.sort_values("date")
        df = df.reset_index(drop=True)
        return df

    def prices(self) -> pd.DataFrame:
        frames = []

        for ticker in self.stocks:
            df = self._read_price_file(ticker)
            df = self._clean_prices(df)
            frames.append(df)

        return pd.concat(frames, ignore_index=True)

    def benchmark_prices(self, tickers: list[str] | None = None) -> pd.DataFrame:
        if tickers is None:
            tickers = BENCHMARK_TICKERS

        frames = []

        for ticker in tickers:
            if ticker not in self.file_index:
                print(f"WARNING: benchmark {ticker} is not in the Stooq data.")
                continue

            df = self._clean_prices(self._read_price_file(ticker))
            df = df[["ticker", "date", "close"]]
            frames.append(df)

        if not frames:
            return pd.DataFrame(columns=["ticker", "date", "close"])

        return pd.concat(frames, ignore_index=True)

    def _clean_earnings(self, df: pd.DataFrame, ticker: str) -> pd.DataFrame:
        df = df.copy()
        df.index.name = "earnings_date"
        df = df.reset_index()

        df = df.rename(columns={
            "EPS Estimate": "eps_estimate",
            "Reported EPS": "eps_actual",
            "Surprise(%)": "surprise_percent",
        })

        df["ticker"] = ticker
        # Keep the timestamp's wall-clock time (UTC from Yahoo), then convert
        # to New York below so market timing ("before"/"during"/"after") is right.
        df["earnings_date"] = pd.to_datetime(df["earnings_date"], utc=True)

        df = df[[
            "ticker",
            "earnings_date",
            "eps_estimate",
            "eps_actual",
            "surprise_percent",
        ]]

        df = df.dropna(subset=[
            "eps_estimate",
            "eps_actual",
            "surprise_percent",
        ])

        df = df.sort_values("earnings_date")
        return df

    def _fetch_earnings_page(self, yf_ticker: yf.Ticker, offset: int) -> pd.DataFrame | None:
        df = None

        for attempt in range(EARNINGS_FETCH_RETRIES):
            try:
                df = yf_ticker.get_earnings_dates(limit=EARNINGS_PAGE_SIZE, offset=offset)
            except Exception as error:  # network / scraping errors are retried
                print(f"Earnings fetch error for {yf_ticker.ticker}, offset={offset}: {error}")
                df = None

            if df is not None and not df.empty:
                return df

            # Past the last page Yahoo returns an empty frame. That is a normal
            # end-of-history signal, not an error, so do not retry it.
            if df is not None and df.empty and offset > 0:
                return df

            print(
                f"Retrying {yf_ticker.ticker}, offset={offset} "
                f"(attempt {attempt + 1}/{EARNINGS_FETCH_RETRIES})..."
            )
            time.sleep(EARNINGS_FETCH_DELAY * (attempt + 1))

        return df

    def _get_earnings(self, ticker: str) -> pd.DataFrame:
        cache_path = EARNINGS_CACHE_DIR / f"{ticker}.csv"

        if cache_path.exists():
            return pd.read_csv(cache_path, index_col=0, parse_dates=True)

        yf_ticker = yf.Ticker(ticker)
        frames = []
        offset = 0
        previous_earliest = None

        while True:
            df = self._fetch_earnings_page(yf_ticker, offset)

            if df is None:
                print(f"WARNING: Yahoo returned None for {ticker}, offset={offset}.")
                break

            if df.empty:
                break

            earliest_date = df.index.min().date()

            if previous_earliest is not None and earliest_date >= previous_earliest:
                break

            frames.append(df)

            if earliest_date <= self.config.start_date or len(df) < EARNINGS_PAGE_SIZE:
                break

            previous_earliest = earliest_date
            offset += EARNINGS_PAGE_SIZE

        if not frames:
            print(f"WARNING: {ticker} returned NO earnings data.")
            return pd.DataFrame()

        result = pd.concat(frames).drop_duplicates()
        earliest = result.index.min().date()

        if earliest > self.config.start_date:
            print(
                f"NOTE: {ticker} earnings start at {earliest} "
                f"(requested {self.config.start_date})."
            )

        EARNINGS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        result.to_csv(cache_path)
        return result

    def earnings(self) -> pd.DataFrame:
        frames = []

        for ticker in self.stocks:
            df = self._get_earnings(ticker)

            if df.empty:
                print(f"WARNING: {ticker} will be excluded from the earnings dataset.")
                continue

            df = self._clean_earnings(df, ticker)
            frames.append(df)

        earnings = pd.concat(frames, ignore_index=True)
        earnings = self._get_market_timing(earnings)
        return earnings

    def _get_market_timing(self, earnings: pd.DataFrame) -> pd.DataFrame:
        earnings = earnings.copy()

        # Timestamps from Yahoo are UTC; convert to U.S. Eastern Time before
        # classifying them against the 09:30-16:00 session.
        earnings["earnings_date"] = (
            earnings["earnings_date"]
            .dt.tz_convert("America/New_York")
            .dt.tz_localize(None)
        )

        market_open = pd.Timestamp("09:30:00").time()
        market_close = pd.Timestamp("16:00:00").time()

        def classify_time(timestamp: pd.Timestamp) -> str:
            time_of_day = timestamp.time()

            if time_of_day < market_open:
                return "before"
            if time_of_day <= market_close:
                return "during"
            return "after"

        earnings["market_timing"] = earnings["earnings_date"].apply(classify_time)
        # Day-level date used to join earnings to daily prices.
        earnings["earnings_day"] = earnings["earnings_date"].dt.normalize()
        return earnings

    def _get_common_period(
        self, prices: pd.DataFrame, earnings: pd.DataFrame
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        first_earnings = earnings.groupby("ticker")["earnings_day"].min()
        last_earnings = earnings.groupby("ticker")["earnings_day"].max()

        common_start = max(
            first_earnings.max(),
            pd.Timestamp(self.config.start_date),
        )
        common_end = min(
            last_earnings.min(),
            pd.Timestamp(self.config.end_date),
        )
        return common_start, common_end

    def _get_price_period(
        self, prices: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        trading_dates = (
            prices["date"].drop_duplicates().sort_values().reset_index(drop=True)
        )

        start_position = trading_dates.searchsorted(start)
        end_position = trading_dates.searchsorted(end, side="right") - 1

        padded_start_position = max(0, start_position - self.config.lookback_days)
        padded_end_position = min(
            len(trading_dates) - 1,
            end_position + self.config.lookforward_days,
        )

        return (
            trading_dates.iloc[padded_start_position],
            trading_dates.iloc[padded_end_position],
        )

    def _align_data(
        self, prices: pd.DataFrame, earnings: pd.DataFrame
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp, pd.Timestamp]:
        common_start, common_end = self._get_common_period(prices, earnings)
        price_start, price_end = self._get_price_period(prices, common_start, common_end)

        prices = prices[
            (prices["date"] >= price_start) & (prices["date"] <= price_end)
        ].copy()

        earnings = earnings[
            (earnings["earnings_day"] >= common_start)
            & (earnings["earnings_day"] <= common_end)
        ].copy()

        return prices, earnings, common_start, common_end

    def load(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        prices = self.prices()
        earnings = self.earnings()
        prices, earnings, _, _ = self._align_data(prices, earnings)
        return prices, earnings

    def load_all(self) -> dict:
        prices = self.prices()
        earnings = self.earnings()
        prices, earnings, common_start, common_end = self._align_data(prices, earnings)
        benchmarks = self.benchmark_prices()
        return {
            "prices": prices,
            "earnings": earnings,
            "benchmarks": benchmarks,
            "common_start": common_start,
            "common_end": common_end,
        }


data = MarketData(config)


if __name__ == "__main__":
    loaded = data.load_all()
    print(loaded["prices"].head())
    print(loaded["earnings"].head())
    print(f"Prices: {len(loaded['prices']):,} rows")
    print(f"Earnings: {len(loaded['earnings']):,} rows")
    print(f"Common window: {loaded['common_start'].date()} to {loaded['common_end'].date()}")
