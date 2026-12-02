from ..utils import BaseProcessor

_CONFORMIDADE = {
    "No horário":      "Em conformidade",
    "Atraso leve":     "Em conformidade",
    "Adiantado":       "Alerta",
    "Atraso moderado": "Fora de conformidade",
    "Atraso severo":   "Fora de conformidade",
    "Não informado":   "Não avaliado",
}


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
            f"({sk}, '{cat}', {str(cheg).upper()}, '{card}', '{_CONFORMIDADE[cat]}')"
            for sk, (cat, cheg, card) in enumerate(combos, start=1)
        )
        self._con.execute(f"""
        CREATE TABLE dim_situacao_operacional AS
        SELECT * FROM (VALUES {valores})
        AS t(situacao_sk, categoria_atraso, eh_chegando, direcao_cardinal, conformidade_contrato)
        """)
        self._con.execute(
            "CREATE INDEX idx_dim_situacao_operacional_lookup ON dim_situacao_operacional (categoria_atraso, eh_chegando, direcao_cardinal)"
        )
        self._registrar("dim_situacao_operacional")
