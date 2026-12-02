from ..utils import BaseProcessor


class DimParadaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_parada AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY stop_id) AS parada_sk,
            stop_id  AS id_parada,
            name     AS endereco,
            lat      AS latitude,
            lng      AS longitude
        FROM stg_paradas
        ORDER BY stop_id
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_paradas"):
            print("  dim_parada: stg_paradas ausente, pulando")
            return
        self._con.execute(self.query)
        self._registrar("dim_parada")
