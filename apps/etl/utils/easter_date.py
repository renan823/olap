from duckdb import DuckDBPyConnection


class EasterDateProcessor:
    """
    Cálculo da data da páscoa: https://plutphil.github.io/easter/
    """

    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self) -> str:
        return """
            CREATE OR REPLACE TABLE ref_easter AS
            WITH y AS (SELECT unnest(range($start::INTEGER, $end::INTEGER + 1)) AS year),
            s1 AS (SELECT year, year % 19 AS a, year // 100 AS b, year % 100 AS c FROM y),
            s2 AS (SELECT *, b // 4 AS d, b % 4 AS e, (b + 8) // 25 AS f FROM s1),
            s3 AS (SELECT *, (b - f + 1) // 3 AS g, c // 4 AS i, c % 4 AS k FROM s2),
            s4 AS (SELECT *, (19 * a + b - d - g + 15) % 30 AS h FROM s3),
            s5 AS (SELECT *, (32 + 2 * e + 2 * i - h - k) % 7 AS l FROM s4),
            s6 AS (SELECT *, (a + 11 * h + 22 * l) // 451 AS m FROM s5)
            SELECT year::SMALLINT AS year,
                    make_date(year, (h + l - 7 * m + 114) // 31,
                                   (h + l - 7 * m + 114) % 31 + 1) AS easter_date
            FROM s6;
        """

    def execute(self, start: int, end: int):
        self._conn.execute(self.query, {"start": start, "end": end})