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
