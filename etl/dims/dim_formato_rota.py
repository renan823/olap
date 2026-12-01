from sqlalchemy import text
from ..utils import BaseProcessor


class DimFormatoRotaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_formato_rota AS
        SELECT trip_id AS id_viagem, shape_encoded AS geometria_codificada
        FROM stg_formas
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_formas"):
            print("  dim_formato_rota: stg_formas ausente, pulando")
            return
        self._con.execute(text(self.query))
        self._registrar("dim_formato_rota")
