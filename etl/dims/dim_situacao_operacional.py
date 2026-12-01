from sqlalchemy import text
from ..utils import BaseProcessor


class DimSituacaoOperacionalProcessor(BaseProcessor):
    def execute(self) -> None:
        combos = [
            (c, h, d)
            for c in [
                "Não informado", "Adiantado",
                "No horário", "Atraso leve", "Atraso moderado", "Atraso severo",
            ]
            for h in [True, False]
            for d in ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
        ]
        valores = ", ".join(
            f"({sk}, '{cat}', {str(cheg).upper()}, '{card}')"
            for sk, (cat, cheg, card) in enumerate(combos, start=1)
        )
        self._con.execute(text(f"""
        CREATE TABLE dim_situacao_operacional AS
        SELECT * FROM (VALUES {valores})
        AS t(situacao_sk, categoria_atraso, eh_chegando, direcao_cardinal)
        """))
        self._con.execute(text("ALTER TABLE dim_situacao_operacional ADD PRIMARY KEY (situacao_sk)"))
        self._con.execute(text(
            "CREATE INDEX ON dim_situacao_operacional (categoria_atraso, eh_chegando, direcao_cardinal)"
        ))
        self._registrar("dim_situacao_operacional")
