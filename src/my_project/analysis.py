"""Loading and summarising the example measurements.

Replace this module with your own analysis code.
"""

from pathlib import Path

import pandas as pd

from my_project.paths import DATA_RAW

# Fixed English names, so outputs don't depend on the computer's language.
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
MONTHS = tuple(name[:3] for name in MONTH_NAMES)


def load_measurements(path: Path | None = None) -> pd.DataFrame:
    """Read the measurements CSV, with `date` parsed as a datetime column."""
    path = path or DATA_RAW / "measurements.csv"
    return pd.read_csv(path, parse_dates=["date"])


def summarize_by_site(df: pd.DataFrame) -> pd.DataFrame:
    """Count, mean, minimum and maximum temperature for each site."""
    summary = (
        df.groupby("site")["temperature_c"]
        .agg(days="count", mean="mean", min="min", max="max")
        .round(1)
        .reset_index()
    )
    return summary


def monthly_means(df: pd.DataFrame) -> pd.DataFrame:
    """Mean temperature per site and month, months in calendar order."""
    period = df["date"].dt.to_period("M")
    means = (
        df.assign(period=period)
        .groupby(["site", "period"])["temperature_c"]
        .mean()
        .reset_index()
        .sort_values(["site", "period"])
    )
    means["month"] = [MONTHS[p.month - 1] for p in means["period"]]
    return (
        means[["site", "month", "temperature_c"]]
        .rename(columns={"temperature_c": "mean"})
        .reset_index(drop=True)
    )
