from sqlalchemy import text
from ..utils import BaseProcessor


class DimProgramacaoOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_programacao AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY route_id, direction_id, service_id, dep_time) AS programacao_sk,
            route_id     AS id_rota,
            direction_id AS id_direcao,
            service_id   AS id_servico,
            service_desc AS descricao_servico,
            valid_from::DATE AS vigente_de,
            valid_to::DATE   AS vigente_ate,
            sun AS domingo, mon AS segunda, tue AS terca,
            wed AS quarta,  thu AS quinta,  fri AS sexta, sat AS sabado,
            dep_time AS horario_partida,
            arr_time AS horario_chegada,
            extra    AS viagem_extra
        FROM stg_horarios
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_horarios"):
            print("  dim_programacao: stg_horarios ausente, pulando")
            return
        self._con.execute(text(self.query))
        self._registrar("dim_programacao")
