import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo

    from my_project.analysis import (
        MONTH_NAMES,
        load_measurements,
        summarize_by_site,
    )
    from my_project.literate import (
        Table,
        configure_matplotlib,
        export,
        fmt,
    )
    from my_project.paths import DATA_RAW
    from my_project.plots import plot_timeseries

    configure_matplotlib()  # reproducible figure files
    return (
        DATA_RAW,
        MONTH_NAMES,
        Table,
        export,
        fmt,
        load_measurements,
        mo,
        plot_timeseries,
        summarize_by_site,
    )


@app.cell
def _(mo):
    mo.md("""
    # Analysis for the main document

    This notebook computes every number, table and figure that
    `document/index.qmd` shows. Its reusable code lives in `src/my_project/`
    and is tested. The last cell publishes the results with one `export(...)`
    call; Quarto then only typesets them.

    Run it with `uv run doc-compute analysis` (or open it with
    `uv run marimo edit notebooks`; editing also re-exports).
    """)
    return


@app.cell
def _(DATA_RAW, load_measurements):
    data_file = DATA_RAW / "measurements.csv"
    df = load_measurements(data_file)
    df
    return data_file, df


@app.cell
def _(df, summarize_by_site):
    summary = summarize_by_site(df)
    summary
    return (summary,)


@app.cell
def _(df, plot_timeseries):
    fig_timeseries = plot_timeseries(df)
    fig_timeseries
    return (fig_timeseries,)


@app.cell
def _(MONTH_NAMES, df, fmt, summary):
    # Every value is the text to print: the document never formats numbers.
    _start, _end = df["date"].min(), df["date"].max()
    _warmest = summary.loc[summary["mean"].idxmax()]
    _coldest = summary.loc[summary["mean"].idxmin()]
    variables = {
        "n_sites": fmt(df["site"].nunique()),
        "n_days": fmt(df["date"].nunique()),
        "n_records": fmt(len(df)),
        "period_start": f"{_start.day} {MONTH_NAMES[_start.month - 1]} {_start.year}",
        "period_end": f"{_end.day} {MONTH_NAMES[_end.month - 1]} {_end.year}",
        "mean_overall": fmt(df["temperature_c"].mean(), 1),
        "warmest_site": _warmest["site"],
        "warmest_mean": fmt(_warmest["mean"], 1),
        "coldest_site": _coldest["site"],
        "coldest_mean": fmt(_coldest["mean"], 1),
    }
    variables
    return (variables,)


@app.cell
def _(Table, data_file, export, fig_timeseries, summary, variables):
    _table = summary.rename(
        columns={
            "site": "Site",
            "days": "Days",
            "mean": "Mean",
            "min": "Minimum",
            "max": "Maximum",
        }
    )
    export(
        __file__,
        variables=variables,
        tables={"summary": Table(_table, "Daily temperature by site (°C).")},
        figures={"timeseries": fig_timeseries},
        inputs=[data_file],
    )
    return


if __name__ == "__main__":
    app.run()
