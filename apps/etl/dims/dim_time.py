from duckdb import DuckDBPyConnection


class DimTimeProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self):
        return """
            CREATE TABLE dim_time (
                time_sk INTEGER PRIMARY KEY,
                time_value TIME UNIQUE,
                hour SMALLINT CHECK (hour BETWEEN 0 AND 23),
                minute SMALLINT CHECK (minute BETWEEN 0 AND 59),
                minute_of_day SMALLINT CHECK (minute_of_day BETWEEN 0 AND 1439),
                time_label TEXT NOT NULL,
                period_of_day TEXT NOT NULL,
                is_peak_hour BOOLEAN NOT NULL
            )
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO dim_time (
                time_sk, time_value, hour, minute, minute_of_day,
                time_label, period_of_day, is_peak_hour
            )
            -- Horário inválido + horários validos
            SELECT $unknown_sk, NULL, NULL, NULL, NULL, 'Desconhecido', 'Desconhecido', FALSE
            UNION ALL
            SELECT
                hour * 100 + minute,
                make_time(hour, minute, 0),
                hour,
                minute,
                minute_of_day,
                printf('%02d:%02d', hour, minute),
                CASE
                    WHEN hour < 6  THEN 'Madrugada'
                    WHEN hour < 12 THEN 'Manhã'
                    WHEN hour < 18 THEN 'Tarde'
                    ELSE 'Noite'
                END,
                list_contains($peak_hours, hour)
                FROM (
                    SELECT m AS minute_of_day, m // 60 AS hour, m % 60 AS minute
                    FROM range(0, 1440) t(m)
                )
                ORDER BY 1
        """

    def execute(self, peak_hours: list[int]):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_time")
            self._conn.execute(self.query)
            self._conn.execute(
                self.insert_query,
                {"unknown_sk": -1, "peak_hours": list(peak_hours)},
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
