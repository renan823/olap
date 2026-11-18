from duckdb import DuckDBPyConnection


class FactBusPositionProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self):
        return """
            CREATE TABLE IF NOT EXISTS fact_bus_position (
                vehicle_sk INTEGER NOT NULL,
                date_sk INTEGER NOT NULL,
                time_sk INTEGER NOT NULL,
                delay_type_sk INTEGER NOT NULL,
                heading_sk INTEGER NOT NULL,
                position_ts TIMESTAMP NOT NULL,
                captured_at TIMESTAMP NOT NULL,
                delay_sec INTEGER,
                delay_min INTEGER,
                heading_degrees SMALLINT,
                perc_travelled INTEGER,
                lat DOUBLE,
                lng DOUBLE,
                PRIMARY KEY (vehicle_sk, position_ts)
            )
        """

    @property
    def resolve_query(self):
        return """
            CREATE OR REPLACE TEMP TABLE _position_resolved AS
            -- Leitura dos arquivos
            WITH raw AS (
                SELECT
                    CAST(vehicle_id AS VARCHAR)       AS vehicle_id,
                    TRY_CAST(position_time AS TIME)   AS position_time,
                    TRY_CAST(lat AS DOUBLE)          AS lat,
                    TRY_CAST(lng AS DOUBLE)          AS lng,
                    TRY_CAST(heading AS INTEGER)     AS heading,
                    TRY_CAST(delay AS INTEGER)       AS delay,
                    TRY_CAST(perc_travelled AS INTEGER) AS perc_travelled,
                    filename,
                    TRY_STRPTIME(
                        regexp_extract(filename, '([0-9]{8}_[0-9]{6})', 1),
                        '%Y%m%d_%H%M%S'
                    ) AS file_ts
                FROM read_parquet($path, filename = true, union_by_name = true)
            ),
            base AS (
                SELECT *,
                        file_ts - to_hours($filename_tz_offset) AS captured_at,
                        file_ts - to_hours($filename_tz_offset)
                            + to_hours($tz_offset) AS captured_local
                FROM raw
                WHERE vehicle_id IS NOT NULL AND position_time IS NOT NULL
            ),
            resolved AS (
                SELECT *,
                    CAST(captured_local AS DATE) + position_time AS candidate_ts
                FROM base
            ),
            fixed AS (
                SELECT *,
                        -- Coleta logo após a meia-noite local com hora do fim do dia anterior
                        CASE WHEN candidate_ts > captured_local + INTERVAL 1 HOUR
                            THEN candidate_ts - INTERVAL 1 DAY
                            ELSE candidate_ts END AS position_ts
                FROM resolved
            )
            SELECT filename, vehicle_id, captured_at, position_ts,
                   CASE WHEN lat BETWEEN -90  AND 90  THEN lat END AS lat,
                   CASE WHEN lng BETWEEN -180 AND 180 THEN lng END AS lng,
                   heading, delay, perc_travelled
            FROM fixed
            -- Trata leitura repetida da Api
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY vehicle_id, position_ts ORDER BY captured_at
            ) = 1
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO fact_bus_position
            SELECT
                COALESCE(v.vehicle_sk, -1),
                d.date_sk,
                hour(r.position_ts) * 100 + minute(r.position_ts),
                COALESCE(b.delay_type_sk, -1),
                COALESCE(h.heading_sk, -1),
                r.position_ts,
                r.captured_at,
                r.delay,
                r.delay / 60.0,
                r.heading,
                r.perc_travelled,
                r.lat,
                r.lng
            FROM _position_resolved r
            JOIN dim_date d ON d.date_value = CAST(r.position_ts AS DATE)
            LEFT JOIN dim_vehicle v ON v.vehicle_id = r.vehicle_id
            LEFT JOIN dim_delay_type b
                    ON b.delay_type_sk <> -1
                    AND r.delay >= COALESCE(b.lower_seconds, -2147483648)
                    AND r.delay <  COALESCE(b.upper_seconds,  2147483647)
            LEFT JOIN dim_heading h
                    ON h.heading_sk =
                        CAST(floor(((r.heading % 360 + 360) % 360 + 22.5) / 45) AS INTEGER) % 8 + 1
            ON CONFLICT DO NOTHING
        """

    def execute(self, path: str):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS fact_bus_position")
            self._conn.execute(self.query)
            self._conn.execute(
                self.resolve_query,
                {
                    "path": path,
                    "tz_offset": -3,
                    "filename_tz_offset": -3,
                },
            )
            self._conn.execute(self.insert_query)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
