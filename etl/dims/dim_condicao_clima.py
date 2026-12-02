import duckdb

from ..utils import BaseProcessor

DESCRICOES_WMO: dict[int, str] = {
    0: "Céu limpo", 1: "Principalmente limpo", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Neblina", 48: "Neblina com geada",
    51: "Garoa leve", 53: "Garoa moderada", 55: "Garoa densa",
    61: "Chuva leve", 63: "Chuva moderada", 65: "Chuva forte",
    71: "Neve leve", 73: "Neve moderada", 75: "Neve forte", 77: "Grãos de neve",
    80: "Chuva passageira leve", 81: "Chuva passageira moderada", 82: "Chuva passageira forte",
    85: "Neve passageira leve", 86: "Neve passageira forte",
    95: "Trovoada", 96: "Trovoada com granizo leve", 99: "Trovoada com granizo forte",
}

# Derivados dos intervalos WMO: https://www.nodc.noaa.gov/archive/arc0021/0002199/1.1/data/0-data/HTML/WMO-CODE/WMO4677.HTM
_GRUPO_WMO: dict[int, str] = {
    0: "Claro", 1: "Claro", 2: "Nublado", 3: "Nublado",
    45: "Neblina", 48: "Neblina",
    51: "Chuva", 53: "Chuva", 55: "Chuva",
    61: "Chuva", 63: "Chuva", 65: "Chuva",
    71: "Neve", 73: "Neve", 75: "Neve", 77: "Neve",
    80: "Chuva", 81: "Chuva", 82: "Chuva",
    85: "Neve", 86: "Neve",
    95: "Tempestade", 96: "Tempestade", 99: "Tempestade",
}

_SEVERIDADE_WMO: dict[int, str] = {
    0: "Normal", 1: "Normal", 2: "Normal", 3: "Normal",
    45: "Leve", 48: "Moderado",
    51: "Leve", 53: "Leve", 55: "Moderado",
    61: "Leve", 63: "Moderado", 65: "Severo",
    71: "Leve", 73: "Moderado", 75: "Severo", 77: "Leve",
    80: "Leve", 81: "Moderado", 82: "Severo",
    85: "Leve", 86: "Severo",
    95: "Severo", 96: "Severo", 99: "Extremo",
}


class DimCondicaoClimaProcessor(BaseProcessor):
    def __init__(self, con: duckdb.DuckDBPyConnection, descricoes_wmo: dict[int, str] = DESCRICOES_WMO):
        super().__init__(con)
        self._descricoes_wmo = descricoes_wmo

    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_condicao_clima (
            condicao_sk       BIGINT  PRIMARY KEY,
            codigo_wmo        INTEGER NOT NULL UNIQUE,
            descricao_clima   TEXT    NOT NULL,
            grupo_climatico   TEXT    NOT NULL,
            severidade_climatica TEXT NOT NULL
        )
        """

    def execute(self) -> None:
        self._con.execute(self.query)
        all_items = [(-1, "Não informado")] + list(self._descricoes_wmo.items())
        rows = [
            (
                sk,
                code,
                desc,
                _GRUPO_WMO.get(code, "Não informado") if code is not None else "Não informado",
                _SEVERIDADE_WMO.get(code, "Não informado") if code is not None else "Não informado",
            )
            for sk, (code, desc) in enumerate(all_items, start=1)
        ]
        self._con.executemany("INSERT INTO dim_condicao_clima VALUES (?, ?, ?, ?, ?)", rows)
        self._registrar("dim_condicao_clima")
