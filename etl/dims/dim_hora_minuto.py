from sqlalchemy import text

from ..utils import BaseProcessor


class DimHoraMinutoProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_hora_minuto AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY h, m)                AS hora_sk,
            h                                                AS hora,
            m                                                AS minuto,
            h * 4 + m / 15                                   AS bucket_15min_id,
            lpad(h::text, 2, '0') || ':' ||
                lpad(((m / 15) * 15)::text, 2, '0')          AS bucket_15min_rotulo,
            CASE
                WHEN h < 6  THEN 'Madrugada'
                WHEN h < 12 THEN 'Manhã'
                WHEN h < 18 THEN 'Tarde'
                ELSE             'Noite'
            END                                              AS periodo_dia,
            h IN (7, 8, 17, 18)                              AS eh_pico,
            CASE
                WHEN h IN (7, 8)    THEN '07:00–09:00'
                WHEN h IN (17, 18)  THEN '17:00–19:00'
            END                                              AS faixa_pico
        FROM generate_series(0, 23) AS s_hora(h)
        CROSS JOIN generate_series(0, 59) AS s_minuto(m)
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE dim_hora_minuto ADD PRIMARY KEY (hora_sk)"))
        self._con.execute(text("CREATE UNIQUE INDEX ON dim_hora_minuto (hora, minuto)"))
        self._registrar("dim_hora_minuto")
