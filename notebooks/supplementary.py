import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo

    from my_project.analysis import (
        MONTH_NAMES,
        MONTHS,
        load_measurements,
        monthly_means,
    )
    from my_project.literate import (
        Table,
        configure_matplotlib,
        export,
        fmt,
    )
    from my_project.paths import DATA_RAW
    from my_project.plots import plot_distribution

    configure_matplotlib()  # reproducible figure files
    return (
        DATA_RAW,
        MONTHS,
        MONTH_NAMES,
        Table,
        export,
        fmt,
        load_measurements,
        mo,
        monthly_means,
        plot_distribution,
    )


@app.cell
def _(mo):
    mo.md("""
    # Supplementary analysis

    Results for `document/supplementary.qmd`. A project can have several
    notebooks: each one publishes its own group of variables
    (`{{< var supplementary.... >}}`) and its own folder under
    `document/generated/`, without touching the others.
    """)
    return


@app.cell
def _(DATA_RAW, load_measurements):
    data_file = DATA_RAW / "measurements.csv"
    df = load_measurements(data_file)
    return data_file, df


@app.cell
def _(df, monthly_means):
    monthly = monthly_means(df)
    monthly
    return (monthly,)


@app.cell
def _(df, plot_distribution):
    fig_distribution = plot_distribution(df)
    fig_distribution
    return (fig_distribution,)


@app.cell
def _(MONTH_NAMES, fmt, monthly):
    _top = monthly.loc[monthly["mean"].idxmax()]
    _month = _top["month"]
    _name = MONTH_NAMES[_month.month - 1]
    variables = {
        "n_months": fmt(monthly["month"].nunique()),
        "max_month_site": _top["site"],
        "max_month_name": f"{_name} {_month.year}"
        if monthly["month"].dt.year.nunique() > 1
        else _name,
        "max_month_mean": fmt(_top["mean"], 1),
    }
    variables
    return (variables,)


@app.cell
def _(MONTHS, Table, data_file, export, fig_distribution, monthly, variables):
    # One row per site, one column per month, months in calendar order.
    _wide = monthly.pivot(index="site", columns="month", values="mean").sort_index(
        axis=1
    )
    _years = monthly["month"].dt.year.nunique() > 1
    _wide.columns = [
        MONTHS[_p.month - 1] + (f" {_p.year}" if _years else "") for _p in _wide.columns
    ]
    _table = _wide.reset_index().rename(columns={"site": "Site"})
    _table.columns.name = None
    export(
        __file__,
        variables=variables,
        tables={"monthly": Table(_table, "Monthly mean temperature by site (°C).")},
        figures={"distribution": fig_distribution},
        inputs=[data_file],
    )
    return


if __name__ == "__main__":
    app.run()
