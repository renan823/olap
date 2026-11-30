from sqlalchemy import text
from ..utils import BaseProcessor


class DimVeiculoProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_veiculo AS
        SELECT ROW_NUMBER() OVER (ORDER BY id_veiculo) AS veiculo_sk, id_veiculo
        FROM (SELECT DISTINCT id_veiculo FROM stg_posicao) t
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE dim_veiculo ADD PRIMARY KEY (veiculo_sk)"))
        self._registrar("dim_veiculo")
