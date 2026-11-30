from sqlalchemy import text
from ..utils import BaseProcessor


class DimCondicaoClimaProcessor(BaseProcessor):
    def __init__(self, con, descricoes_wmo: dict[int, str]):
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
        linhas = [{"sk": 0, "code": None, "desc": "Não informado"}]
        linhas.extend(
            {"sk": code + 1, "code": code, "desc": desc}
            for code, desc in self._descricoes_wmo.items()
        )
        self._con.execute(text("INSERT INTO dim_condicao_clima VALUES (:sk, :code, :desc)"), linhas)
        self._registrar("dim_condicao_clima")
