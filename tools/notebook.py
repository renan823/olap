import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import duckdb

    return duckdb, mo


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Carregar tabelas do data warehouse
    """)
    return


@app.cell
def _(duckdb):
    conn = duckdb.connect(":memory:")

    conn.execute("CREATE TABLE dim_date AS SELECT * FROM read_parquet('results/dim_date.parquet')")
    conn.execute("CREATE TABLE dim_time AS SELECT * FROM read_parquet('results/dim_time.parquet')")
    conn.execute("CREATE TABLE dim_delay_type AS SELECT * FROM read_parquet('results/dim_delay_type.parquet')")
    conn.execute("CREATE TABLE dim_heading AS SELECT * FROM read_parquet('results/dim_heading.parquet')")
    conn.execute("CREATE TABLE dim_vehicle AS SELECT * FROM read_parquet('results/dim_vehicle.parquet')")
    conn.execute("CREATE TABLE fact_bus_position AS SELECT * FROM read_parquet('results/fact_bus_position.parquet')")
    return (conn,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Consultas pontualidade
    """)
    return


@app.cell
def _(conn, mo):
    _df = mo.sql(
        f"""
        -- Distribuição dos atrasos
        SELECT b.name AS faixa,
               count(*) AS leituras,
               round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS pct
        FROM fact_bus_position f
        JOIN dim_delay_type b USING (delay_type_sk)
        GROUP BY b.name, b.sort_order
        ORDER BY b.sort_order;
        """,
        engine=conn
    )
    return


@app.cell
def _(conn, mo):
    _df = mo.sql(
        f"""
        -- Atraso por hora x dia da semana
        PIVOT (
            SELECT t.hour, d.day_of_week, f.delay_min
            FROM fact_bus_position f
            JOIN dim_date d USING (date_sk)
            JOIN dim_time t USING (time_sk)
        )
        ON day_of_week
        USING round(avg(delay_min), 1)
        GROUP BY hour
        ORDER BY hour;
        """,
        engine=conn
    )
    return


if __name__ == "__main__":
    app.run()
