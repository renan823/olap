from sqlalchemy import text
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


class DimCondicaoClimaProcessor(BaseProcessor):
    def __init__(self, con, descricoes_wmo: dict[int, str] = DESCRICOES_WMO):
        super().__init__(con)
        self._descricoes_wmo = descricoes_wmo

    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_condicao_clima (
            condicao_sk BIGINT  PRIMARY KEY,
            codigo_wmo  INTEGER UNIQUE,
            descricao   TEXT    NOT NULL
        )
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        all_items = [(None, "Não informado")] + list(self._descricoes_wmo.items())
        linhas = [
            {"sk": sk, "code": code, "desc": desc}
            for sk, (code, desc) in enumerate(all_items, start=1)
        ]
        self._con.execute(text("INSERT INTO dim_condicao_clima VALUES (:sk, :code, :desc)"), linhas)
        self._registrar("dim_condicao_clima")
