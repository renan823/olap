import streamlit as st
from components.charts.line_delay import serie_nivel
from services.queries.cube import (
    rollup_calendario,
    rollup_geo,
    rollup_relogio,
)
from services.ui import trilha

_MEDIDAS = {
    "Atraso médio": ("atraso_medio_min", "Atraso médio (min)"),
    "ICO": ("ico", "ICO (%)"),
    "TRPP": ("trpp", "TRPP (%)"),
}


class DelayGlobalComponent:
    @staticmethod
    def render():
        st.subheader("Pontualidade - Geral")

        medida_label = st.radio(
            "Medida",
            list(_MEDIDAS),
            horizontal=True,
            key="rollup_medida",
        )
        coluna, titulo_y = _MEDIDAS[medida_label]

        geo_niveis = ["Setor censitário", "Região", "Município"]
        relogio_niveis = ["15 minutos", "Hora", "Período do dia"]
        cal_niveis = ["Dia", "Dia da semana", "Tipo de dia"]

        esquerda, direita = st.columns(2, border=True)
        with esquerda:
            st.subheader("Geografia")
            nivel_geo = st.select_slider(
                "Nível geográfico", options=geo_niveis, value="Região"
            )
            trilha(geo_niveis, nivel_geo)
            geo = rollup_geo(nivel_geo)
            if nivel_geo == "Setor censitário":
                st.caption(
                    "Grão fino limitado aos 20 setores com maior atraso e pelo menos 30 capturas. "
                    "Região e município agregam todas as capturas, não só esses 20."
                )
            else:
                st.caption(f"{len(geo.dados)} grupos neste nível.")
            serie_nivel(geo.dados, f"{medida_label} · {nivel_geo}", coluna, titulo_y)

        with direita:
            st.subheader("Relógio")
            nivel_hora = st.select_slider(
                "Nível do dia", options=relogio_niveis, value="Hora"
            )
            trilha(relogio_niveis, nivel_hora)
            relogio = rollup_relogio(nivel_hora)
            st.caption(f"{len(relogio.dados)} grupos neste nível.")
            serie_nivel(relogio.dados, f"{medida_label} · {nivel_hora}", coluna, titulo_y)

        with st.container(border=True):
            st.subheader("Calendário")
            nivel_cal = st.select_slider(
                "Nível do calendário", options=cal_niveis, value="Dia da semana"
            )
            trilha(cal_niveis, nivel_cal)
            calendario = rollup_calendario(nivel_cal)
            serie_nivel(calendario.dados, f"{medida_label} · {nivel_cal}", coluna, titulo_y)
