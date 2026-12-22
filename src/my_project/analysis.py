"""Loading and summarising the example measurements.

Replace this module with your own analysis code.
"""

from pathlib import Path

import numpy as np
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
    """Read a complete daily panel with one finite reading per site and day."""
    path = path or DATA_RAW / "measurements.csv"
    df = pd.read_csv(path, dtype={"site": str, "temperature_c": float})
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    if (
        df.empty
        or df[["date", "site"]].isna().any().any()
        or (df["site"].str.strip() == "").any()
    ):
        raise ValueError("Each reading needs a date and a site.")
    if not np.isfinite(df["temperature_c"]).all():
        raise ValueError("Each temperature must be finite.")
    if df.duplicated(["site", "date"]).any():
        raise ValueError("Duplicate reading for the same site and date.")
    days = (df["date"].max() - df["date"].min()).days + 1
    if len(df) != days * df["site"].nunique():
        raise ValueError("Missing daily reading for one or more sites.")
    return df


def summarize_by_site(df: pd.DataFrame) -> pd.DataFrame:
    """Count, mean, minimum and maximum temperature for each site."""
    summary = (
        df.groupby("site")["temperature_c"]
        .agg(days="count", mean="mean", min="min", max="max")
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
    means["month"] = means["period"]
    return (
        means[["site", "month", "temperature_c"]]
        .rename(columns={"temperature_c": "mean"})
        .reset_index(drop=True)
    )
