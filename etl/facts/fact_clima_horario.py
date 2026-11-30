from sqlalchemy import text
from ..utils import BaseProcessor


class FactClimaHorarioProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fact_clima_horario AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY c.regiao_sk, c.valido_em) AS clima_sk,
            (
                EXTRACT(YEAR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100000000
                + EXTRACT(MONTH FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 1000000
                + EXTRACT(DAY   FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 10000
                + EXTRACT(HOUR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100
            ) AS tempo_sk,
            c.regiao_sk,
            COALESCE(cond.condicao_sk, 0)             AS condicao_sk,
            to_timestamp(c.valido_em)                 AS valido_em_ts,
            c.coletado_em,
            c.temperatura_2m,
            c.umidade_relativa_pct,
            c.temperatura_aparente,
            c.precipitacao_mm,
            c.chuva_mm,
            c.codigo_wmo,
            c.velocidade_vento_kmh,
            c.direcao_vento_graus
        FROM stg_clima_horaria c
        LEFT JOIN dim_condicao_clima cond ON cond.codigo_wmo = c.codigo_wmo
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE fact_clima_horario ADD PRIMARY KEY (clima_sk)"))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (regiao_sk) REFERENCES dim_regiao_clima(regiao_sk)"
        ))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (condicao_sk) REFERENCES dim_condicao_clima(condicao_sk)"
        ))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (tempo_sk) REFERENCES dim_tempo(tempo_sk)"
        ))
        self._con.execute(text(
            "CREATE INDEX ON fact_clima_horario (regiao_sk, valido_em_ts)"
        ))
        self._registrar("fact_clima_horario")
