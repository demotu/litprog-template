import pandas as pd
import pytest
from matplotlib.figure import Figure

from my_project.literate import (
    Table,
    configure_matplotlib,
    fmt,
    table_markdown,
    write_figure,
    write_table,
)


def test_fmt():
    assert fmt(8504) == "8,504"
    assert fmt(15.6789, 1) == "15.7"
    assert fmt(1234.5, 1, thousands=False) == "1234.5"
    assert fmt(-0.04, 1) == "0.0"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_fmt_rejects_non_finite(bad):
    with pytest.raises(ValueError):
        fmt(bad, 1)


def test_fmt_rejects_bool():
    with pytest.raises(TypeError):
        fmt(True)


def test_table_markdown():
    df = pd.DataFrame({"site": ["north", "a|b"], "mean": [1.234, 5.0]})
    text = table_markdown(Table(df, "Mean temperature."), "tbl-summary")
    assert text.splitlines() == [
        "| site | mean |",
        "|---|---:|",
        "| north | 1.2 |",
        "| a\\|b | 5.0 |",
        "",
        ": Mean temperature. {#tbl-summary}",
    ]


def test_table_missing_values_and_sanitization():
    df = pd.DataFrame(
        {
            "Site | Name": ["a\nb", None],
            "Days": pd.array([10, pd.NA], dtype="Int64"),
            "Mean": [1.5, float("nan")],
            "Date": pd.to_datetime(["2026-01-01", pd.NaT]),
        }
    )
    text = table_markdown(Table(df, "Line 1\nLine 2."), "tbl-na")
    lines = text.splitlines()
    assert lines[0] == "| Site \\| Name | Days | Mean | Date |"
    assert lines[2].startswith("| a b | 10 | 1.5 |")
    assert lines[3] == "|  |  |  |  |"
    assert lines[-1] == ": Line 1 Line 2. {#tbl-na}"


def test_table_thousands_option():
    df = pd.DataFrame({"Year": [2026], "Count": [8504]})
    text = table_markdown(Table(df, "Cap.", thousands={"Year": False}), "tbl-year")
    assert "| 2026 | 8,504 |" in text.splitlines()
    plain = table_markdown(Table(df, "Cap.", thousands=False), "tbl-plain")
    assert "| 2026 | 8504 |" in plain.splitlines()


def test_table_decimals_per_column():
    df = pd.DataFrame({"days": [90], "mean": [9.876]})
    text = table_markdown(Table(df, "Cap.", decimals={"days": 0, "mean": 2}), "tbl-x")
    assert "| 90 | 9.88 |" in text.splitlines()


def test_write_table_header_and_utf8(tmp_path):
    df = pd.DataFrame({"site": ["São Paulo"], "t": [1.0]})
    path = write_table(
        Table(df, "Temperature (°C)."), tmp_path / "tbl_x.qmd", "tbl-x", "GEN test"
    )
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    assert raw.decode("utf-8").startswith("<!-- GEN test -->")
    assert "São Paulo" in raw.decode("utf-8")


def test_write_figure_is_byte_identical(tmp_path):
    configure_matplotlib()

    def make():
        fig = Figure()
        fig.add_subplot().plot([1, 2, 3], label="série")
        return fig

    a = write_figure(make(), tmp_path / "a")
    b = write_figure(make(), tmp_path / "b")
    assert [p.suffix for p in a] == [".svg", ".pdf", ".png"]
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b, strict=True))


def test_write_figure_ignores_earlier_draws(tmp_path):
    """A figure shown in the marimo editor (drawn first) saves the same bytes."""
    import io

    configure_matplotlib()
    dates = pd.date_range("2026-01-01", periods=90)

    def make():
        fig = Figure(figsize=(8, 4), layout="constrained")
        ax = fig.add_subplot()
        ax.plot(dates, range(90), label="site")
        ax.legend(title="Site")
        return fig

    shown = make()
    shown.savefig(io.BytesIO(), format="png", dpi=200)  # what a display does
    a = write_figure(shown, tmp_path / "a")
    b = write_figure(make(), tmp_path / "b")
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b, strict=True))


def test_write_figure_keeps_manual_positions(tmp_path):
    fig = Figure()
    ax = fig.add_subplot()
    ax.set_position([0.3, 0.3, 0.4, 0.4])
    write_figure(fig, tmp_path / "m")
    assert ax.get_position().bounds == pytest.approx((0.3, 0.3, 0.4, 0.4))


def test_write_figure_colorbar_ignores_earlier_draws(tmp_path):
    import io

    configure_matplotlib()

    def make():
        fig = Figure(figsize=(6, 4), layout="constrained")
        ax = fig.add_subplot()
        im = ax.imshow([[1, 2], [3, 4]])
        fig.colorbar(im, ax=ax)
        return fig

    shown = make()
    shown.savefig(io.BytesIO(), format="png", dpi=200)
    a = write_figure(shown, tmp_path / "c1")
    b = write_figure(make(), tmp_path / "c2")
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b, strict=True))


def test_large_integers_are_exact():
    import numpy as np

    n = 9007199254740993
    assert fmt(n) == "9,007,199,254,740,993"
    assert fmt(np.int64(n), 2, thousands=False) == "9007199254740993.00"
    df = pd.DataFrame({"id": [n]})
    assert fmt(n) in table_markdown(Table(df, "IDs"), "tbl-ids")


def test_table_rejects_labels_in_the_index():
    df = pd.DataFrame({"site": ["a", "b", "b"], "t": [1.0, 2.0, 3.0]})
    filtered = df[df["t"] > 1]
    ids = pd.DataFrame({"mean": [1.2, 3.4]}, index=[101, 205])
    for labelled in (df.groupby("site").mean(), df[["t"]].describe(), filtered, ids):
        with pytest.raises(ValueError, match="reset_index"):
            table_markdown(Table(labelled, "Cap."), "tbl-x")
    assert "| b | 3.0 |" in table_markdown(
        Table(filtered.reset_index(drop=True), "Cap."), "tbl-x"
    )
    assert "| 101 | 1.2 |" in table_markdown(Table(ids.reset_index(), "Cap."), "tbl-x")
