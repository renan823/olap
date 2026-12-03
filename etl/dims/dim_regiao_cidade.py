import duckdb

from ..utils import BaseProcessor

_REGIOES = [
    {"sk": 1, "nome": "Centro", "desc": "Região Central (Catedral / Centro Comercial)",          "lat": -22.0175, "lon": -47.8908},
    {"sk": 2, "nome": "Norte",  "desc": "Região Norte (UFSCar / Jardim Santa Felícia)",         "lat": -21.9840, "lon": -47.8810},
    {"sk": 3, "nome": "Sul",    "desc": "Região Sul (Cidade Aracy / CDHU)",                     "lat": -22.0620, "lon": -47.9150},
    {"sk": 4, "nome": "Leste",  "desc": "Região Leste (Vila Nery / Jockey Club)",               "lat": -22.0080, "lon": -47.8650},
    {"sk": 5, "nome": "Oeste",  "desc": "Região Oeste (Vila Prado / Redenção / Boa Vista)",     "lat": -22.0284, "lon": -47.9150},
]


class DimRegiaoCidadeProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_regiao_cidade (
            regiao_sk        BIGINT,
            nome_regiao      VARCHAR(20)       NOT NULL,
            descricao_regiao VARCHAR(100)      NOT NULL,
            latitude         DOUBLE PRECISION  NOT NULL,
            longitude        DOUBLE PRECISION  NOT NULL
        )
        """

    def execute(self) -> None:
        self._con.execute(self.query)
        rows = [(r["sk"], r["nome"], r["desc"], r["lat"], r["lon"]) for r in _REGIOES]
        self._con.executemany(
            "INSERT INTO dim_regiao_cidade (regiao_sk, nome_regiao, descricao_regiao, latitude, longitude) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        self._registrar("dim_regiao_cidade")
