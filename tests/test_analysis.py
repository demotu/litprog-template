import pandas as pd

from my_project.analysis import (
    load_measurements,
    monthly_means,
    summarize_by_site,
)
from my_project.plots import plot_distribution, plot_timeseries


def test_load_measurements_has_expected_columns():
    df = load_measurements()
    assert list(df.columns) == ["date", "site", "temperature_c"]
    assert pd.api.types.is_datetime64_any_dtype(df["date"])


def test_summarize_by_site():
    df = pd.DataFrame(
        {
            "site": ["a", "a", "b"],
            "temperature_c": [10.0, 20.0, 5.0],
        }
    )
    summary = summarize_by_site(df).set_index("site")
    assert summary.loc["a", "days"] == 2
    assert summary.loc["a", "mean"] == 15.0
    assert summary.loc["b", "max"] == 5.0


def test_plot_timeseries_draws_one_line_per_site():
    df = load_measurements()
    fig = plot_timeseries(df)
    assert len(fig.axes[0].lines) == df["site"].nunique()


def test_plot_timeseries_sorts_dates():
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-01-03", "2026-01-01", "2026-01-02"]),
            "site": ["a", "a", "a"],
            "temperature_c": [3.0, 1.0, 2.0],
        }
    )
    fig = plot_timeseries(df)
    assert list(fig.axes[0].lines[0].get_ydata()) == [1.0, 2.0, 3.0]


def test_monthly_means_shape_and_order():
    m = monthly_means(load_measurements())
    assert list(m.columns) == ["site", "month", "mean"]
    assert len(m) == 9
    assert list(m["month"].iloc[:3]) == ["Jan", "Feb", "Mar"]
    assert list(m["site"].iloc[::3]) == sorted(m["site"].unique())


def test_monthly_means_values():
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-02-01"]),
            "site": ["a", "a", "a"],
            "temperature_c": [1.0, 3.0, 10.0],
        }
    )
    assert list(monthly_means(df)["mean"]) == [2.0, 10.0]


def test_plot_distribution_one_box_per_site():
    df = load_measurements()
    labels = plot_distribution(df).axes[0].get_xticklabels()
    assert len(labels) == df["site"].nunique()
