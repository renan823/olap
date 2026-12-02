from ..utils import BaseProcessor


class DimBucket15minProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_bucket_15min AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY bucket_id)  AS bucket_sk,
            bucket_id                               AS bucket_15min_id,
            hora_i                                  AS hora_inicio,
            min_i                                   AS minuto_inicio,
            lpad(hora_i::TEXT, 2, '0') || ':' || lpad(min_i::TEXT, 2, '0')
                || '–' ||
            lpad(hora_i::TEXT, 2, '0') || ':' || lpad((min_i + 14)::TEXT, 2, '0')
                                                    AS bucket_rotulo,
            CASE
                WHEN hora_i <  6 THEN 'Madrugada'
                WHEN hora_i < 12 THEN 'Manhã'
                WHEN hora_i < 18 THEN 'Tarde'
                ELSE                   'Noite'
            END                                     AS periodo_dia,
            CASE
                WHEN hora_i BETWEEN 6 AND 8          THEN 'Pico manhã'
                WHEN hora_i BETWEEN 17 AND 18        THEN 'Pico tarde'
                WHEN hora_i = 19 AND min_i <= 15     THEN 'Pico tarde'
                ELSE                                      'Fora do pico'
            END                                     AS faixa_pico,
            hora_i BETWEEN 6 AND 8
                OR hora_i BETWEEN 17 AND 18
                OR (hora_i = 19 AND min_i <= 15)    AS eh_pico
        FROM (
            SELECT
                gs              AS bucket_id,
                gs // 4         AS hora_i,
                (gs % 4) * 15   AS min_i
            FROM generate_series(0, 95) AS t(gs)
        ) buckets
        """

    def execute(self) -> None:
        self._con.execute(self.query)
        self._con.execute("ALTER TABLE dim_bucket_15min ADD PRIMARY KEY (bucket_sk)")
        self._con.execute("CREATE UNIQUE INDEX idx_bucket_id ON dim_bucket_15min (bucket_15min_id)")
        self._con.execute("CREATE UNIQUE INDEX idx_bucket_hm ON dim_bucket_15min (hora_inicio, minuto_inicio)")
        self._registrar("dim_bucket_15min")
