"""Plotting functions called by notebooks.

They build figures with matplotlib's object-oriented API (no pyplot global
state), so the same function renders cleanly in marimo and when exported to
SVG, PDF and PNG for Quarto.
"""

import pandas as pd
from matplotlib.figure import Figure


def plot_timeseries(df: pd.DataFrame) -> Figure:
    """Line chart of daily temperature, one line per site."""
    fig = Figure(figsize=(8, 4), layout="constrained")
    ax = fig.add_subplot()
    for site, group in df.groupby("site"):
        ordered = group.sort_values("date")
        ax.plot(ordered["date"], ordered["temperature_c"], label=site)
    ax.set_xlabel("Date")
    ax.set_ylabel("Temperature (°C)")
    ax.legend(title="Site")
    return fig


def plot_distribution(df: pd.DataFrame) -> Figure:
    """Box plot of daily temperature, one box per site."""
    fig = Figure(figsize=(6, 4), layout="constrained")
    ax = fig.add_subplot()
    sites = sorted(df["site"].unique())
    data = [df.loc[df["site"] == site, "temperature_c"] for site in sites]
    ax.boxplot(data, tick_labels=sites)
    ax.set_xlabel("Site")
    ax.set_ylabel("Temperature (°C)")
    return fig
