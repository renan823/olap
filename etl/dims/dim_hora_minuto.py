from ..utils import BaseProcessor


class DimHoraMinutoProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_hora_minuto AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY h, m)                        AS hora_sk,
            h                                                        AS hora,
            m                                                        AS minuto,
            lpad(h::text, 2, '0') || ':' || lpad(m::text, 2, '0')   AS hora_minuto,
            h * 4 + m / 15                                           AS bucket_15min_id,
            lpad(h::text, 2, '0') || ':' || lpad(((m / 15) * 15)::text, 2, '0')
                || '-' ||
            lpad(h::text, 2, '0') || ':' || lpad(((m / 15) * 15 + 14)::text, 2, '0')
                                                                     AS bucket_15min_rotulo,
            CASE
                WHEN h < 6  THEN 'Madrugada'
                WHEN h < 12 THEN 'Manhã'
                WHEN h < 18 THEN 'Tarde'
                ELSE             'Noite'
            END                                                      AS periodo_dia,
            CASE
                WHEN h BETWEEN 6 AND 8                       THEN 'Pico manhã'
                WHEN h BETWEEN 17 AND 18                     THEN 'Pico tarde'
                WHEN h = 19 AND m <= 29                      THEN 'Pico tarde'
                ELSE                                              'Fora do pico'
            END                                                      AS faixa_pico,
            h BETWEEN 6 AND 8
                OR h BETWEEN 17 AND 18
                OR (h = 19 AND m <= 29)                              AS eh_pico
        FROM generate_series(0, 23) AS s_hora(h)
        CROSS JOIN generate_series(0, 59) AS s_minuto(m)
        """

    def execute(self) -> None:
        self._con.execute(self.query)
        self._con.execute("""
            ALTER TABLE dim_hora_minuto
            ADD COLUMN bucket_sk BIGINT REFERENCES dim_bucket_15min(bucket_sk)
        """)
        self._con.execute("""
            UPDATE dim_hora_minuto h
            SET bucket_sk = b.bucket_sk
            FROM dim_bucket_15min b
            WHERE b.hora_inicio = h.hora
              AND b.minuto_inicio = (h.minuto / 15) * 15
        """)
        self._con.execute("CREATE UNIQUE INDEX idx_dim_hora_minuto_hm ON dim_hora_minuto (hora, minuto)")
        self._registrar("dim_hora_minuto")
