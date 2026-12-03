from ..utils import BaseProcessor


class FactPartidaProgramadaProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fato_partida_programada AS
        WITH horarios_datas AS (
            SELECT
                h.programacao_sk,
                h.id_rota,
                d.dia_sk,
                SPLIT_PART(h.horario_partida, ':', 1)::INT AS hora_dep,
                SPLIT_PART(h.horario_partida, ':', 2)::INT AS minuto_dep,
                (SPLIT_PART(h.horario_chegada, ':', 1)::INT * 60
                    + SPLIT_PART(h.horario_chegada, ':', 2)::INT)
                - (SPLIT_PART(h.horario_partida, ':', 1)::INT * 60
                    + SPLIT_PART(h.horario_partida, ':', 2)::INT)
                    AS duracao_prevista_min
            FROM dim_programacao h
            CROSS JOIN dim_dia_mes_ano d
            WHERE d.data_completa BETWEEN h.vigente_de AND h.vigente_ate
              AND (
                -- Feriados operam com grade de domingo
                (d.tipo_dia = 'Feriado' AND h.domingo)
                OR
                (d.tipo_dia != 'Feriado' AND (
                    (d.dia_semana_num = 0 AND h.domingo)
                    OR (d.dia_semana_num = 1 AND h.segunda)
                    OR (d.dia_semana_num = 2 AND h.terca)
                    OR (d.dia_semana_num = 3 AND h.quarta)
                    OR (d.dia_semana_num = 4 AND h.quinta)
                    OR (d.dia_semana_num = 5 AND h.sexta)
                    OR (d.dia_semana_num = 6 AND h.sabado)
                ))
              )
        )
        SELECT
            hd.dia_sk,
            dt.hora_sk,
            r.rota_sk,
            hd.programacao_sk,
            1                              AS quantidade_partidas,
            hd.duracao_prevista_min
        FROM horarios_datas hd
        JOIN dim_hora_minuto dt
            ON dt.hora   = hd.hora_dep
           AND dt.minuto = hd.minuto_dep
        LEFT JOIN (
            SELECT DISTINCT ON (id_rota) rota_sk, id_rota
            FROM dim_rota ORDER BY id_rota, rota_sk
        ) r ON r.id_rota = hd.id_rota
        """

    def execute(self) -> None:
        if not self._tabela_existe("dim_programacao"):
            print("  fato_partida_programada: dim_programacao ausente, pulando")
            return
        self._con.execute(self.query)
        self._registrar("fato_partida_programada")
