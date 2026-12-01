from sqlalchemy import text
from ..utils import BaseProcessor


class DimSetorCensitarioProcessor(BaseProcessor):
    @property
    def query_vazio(self) -> str:
        return """
        CREATE TABLE dim_setor_censitario (
            setor_sk            BIGINT PRIMARY KEY,
            cd_setor            VARCHAR(20),
            cd_mun              VARCHAR(10),
            nome_municipio      VARCHAR(100),
            cd_dist             VARCHAR(10),
            nome_distrito       VARCHAR(100),
            cd_subdist          VARCHAR(10),
            nome_subdist        VARCHAR(100),
            nome_setor          VARCHAR(100),
            situacao            VARCHAR(10),
            tipo_situacao       VARCHAR(30),
            tipo_setor          VARCHAR(30),
            area_km2            DOUBLE PRECISION,
            nucleo_urbano       VARCHAR(100),
            regiao_sk           BIGINT REFERENCES dim_regiao_cidade(regiao_sk),
            latitude_centroide  DOUBLE PRECISION,
            longitude_centroide DOUBLE PRECISION,
            geometria_wkt       TEXT
        )
        """

    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_setor_censitario AS
        SELECT
            s.setor_sk,
            s.cd_setor,
            s.cd_mun,
            s.nome_municipio,
            s.cd_dist,
            s.nome_distrito,
            s.cd_subdist,
            s.nome_subdist,
            s.nome_distrito || ' · ' || RIGHT(s.cd_setor::VARCHAR, 6) AS nome_setor,
            s.situacao,
            s.tipo_situacao,
            s.tipo_setor,
            s.area_km2,
            s.nucleo_urbano,
            r.regiao_sk,
            s.latitude_centroide,
            s.longitude_centroide,
            s.geometria_wkt
        FROM stg_setor_censitario s
        CROSS JOIN LATERAL (
            SELECT regiao_sk
            FROM dim_regiao_cidade rc
            ORDER BY (power(rc.latitude - s.latitude_centroide, 2)
                    + power(rc.longitude - s.longitude_centroide, 2)) ASC
            LIMIT 1
        ) r
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_setor_censitario"):
            self._con.execute(text(self.query_vazio))
            print("  dim_setor_censitario           (tabela criada vazia — aguardando dados)")
            return

        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE dim_setor_censitario ADD PRIMARY KEY (setor_sk)"))
        self._con.execute(text(
            "ALTER TABLE dim_setor_censitario"
            " ADD FOREIGN KEY (regiao_sk) REFERENCES dim_regiao_cidade(regiao_sk)"
        ))
        self._registrar("dim_setor_censitario")
