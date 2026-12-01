from sqlalchemy import text
from ..utils import BaseProcessor


class FactClimaHorarioProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fact_clima_horario AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY c.regiao_sk, c.valido_em) AS clima_sk,
            dd.dia_sk,
            dt.hora_sk,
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
        JOIN dim_dia_mes_ano dd ON dd.data_completa =
            (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo')::DATE
        JOIN dim_hora_minuto dt ON dt.hora   =
                EXTRACT(HOUR   FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::INT
                                AND dt.minuto =
                EXTRACT(MINUTE FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::INT
        LEFT JOIN dim_condicao_clima cond ON cond.codigo_wmo = c.codigo_wmo
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE fact_clima_horario ADD PRIMARY KEY (clima_sk)"))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (regiao_sk) REFERENCES dim_regiao_cidade(regiao_sk)"
        ))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (condicao_sk) REFERENCES dim_condicao_clima(condicao_sk)"
        ))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (dia_sk) REFERENCES dim_dia_mes_ano(dia_sk)"
        ))
        self._con.execute(text(
            "ALTER TABLE fact_clima_horario"
            " ADD FOREIGN KEY (hora_sk) REFERENCES dim_hora_minuto(hora_sk)"
        ))
        self._con.execute(text(
            "CREATE INDEX ON fact_clima_horario (regiao_sk, valido_em_ts)"
        ))
        self._registrar("fact_clima_horario")
