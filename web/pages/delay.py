import pandas as pd
import streamlit as st
from components.delay_attrs import DelayByAttributes
from components.delay_dice import DelayDiceComponent
from components.delay_global import DelayGlobalComponent
from components.delay_pivot import DelayPivotComponent
from components.delay_region import DelayByRegionComponent
from services.queries.cube import kpis
from services.ui import pagina
from utils.format import fmt_num

pagina("Pontualidade de veículos")

st.markdown(
    """
### ICO e TRPP — Indicadores de Conformidade e Risco

O **Índice de Conformidade Operacional (ICO)** mede a proporção de capturas em que o veículo
estava dentro da janela de tolerância de ±60 segundos em relação ao horário previsto:

> **ICO = capturas com −60 ≤ atraso ≤ 60 s / total de capturas com atraso informado × 100**

A **Taxa de Risco de Perda pelo Passageiro (TRPP)** mede a proporção de capturas com
**adiantamento superior a 60 s** — situação em que o passageiro pode perder o ônibus mesmo
chegando à parada no horário previsto:

> **TRPP = capturas com atraso < −60 s / total de capturas com atraso informado × 100**
"""
)

cubo = kpis().dados.iloc[0]

m1, m2, m3, m4 = st.columns(4)
m1.metric("ICO", "—" if pd.isna(cubo["ico"]) else f"{float(cubo['ico']):.1f}%", border=True)
m2.metric("TRPP", "—" if pd.isna(cubo["trpp"]) else f"{float(cubo['trpp']):.1f}%",border=True)
m3.metric(
    "Atraso médio",
    "—" if pd.isna(cubo["atraso_medio"]) else f"{float(cubo['atraso_medio']):.2f} min",
    border=True
)
m4.metric("Capturas", fmt_num(cubo["capturas"]), border=True)

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "Pontualidade geral",
        "Pontualidade por região",
        "Pontualidade por dimensão",
        "Pontualidade - Slice + Dice",
        "Pontualidade - Pivot",
    ]
)

with tab1:
    DelayGlobalComponent.render()

with tab2:
    DelayByRegionComponent.render()

with tab3:
    DelayByAttributes.render()

with tab4:
    DelayDiceComponent.render()

with tab5:
    DelayPivotComponent.render()
