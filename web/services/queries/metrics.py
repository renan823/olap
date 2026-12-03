"""Definições canônicas dos KPIs de pontualidade.

Aliases obrigatórios nas consultas:

- ``f``  → ``fato_posicao_veiculo``
- ``fl`` → ``dim_situacao_operacional``

A classificação de cada captura continua no ETL (``categoria_atraso``).
Aqui ficam apenas as agregações, para que a mesma regra não seja reescrita
em cada página e para que ICO, TRPP e % de atraso severo usem exatamente a
mesma definição em todo o dashboard.
"""

from __future__ import annotations

EXPR_CAPTURAS = "COUNT(*)"
EXPR_ATRASO_MEDIO_MIN = "AVG(f.atraso_seg) / 60.0"

# ICO: capturas dentro da tolerância contratual de ±60 s.
EXPR_ICO = (
    "100.0 * AVG(CASE WHEN fl.categoria_atraso = 'No horário' "
    "THEN 1.0 ELSE 0.0 END) FILTER (WHERE f.atraso_seg IS NOT NULL)"
)

# TRPP: capturas com adiantamento superior a 60 s.
EXPR_TRPP = (
    "100.0 * AVG(CASE WHEN fl.categoria_atraso = 'Adiantado' "
    "THEN 1.0 ELSE 0.0 END) FILTER (WHERE f.atraso_seg IS NOT NULL)"
)

# % de atraso severo: usa a mesma categoria do ETL (atraso > 300 s).
EXPR_PCT_ATRASO_SEVERO = (
    "100.0 * AVG(CASE WHEN fl.categoria_atraso = 'Atraso severo' "
    "THEN 1.0 ELSE 0.0 END) FILTER (WHERE f.atraso_seg IS NOT NULL)"
)

# "No horário" é o mesmo conceito do ICO; mantido como alias para as páginas
# que já exibem esse rótulo.
EXPR_PCT_NO_HORARIO = EXPR_ICO
