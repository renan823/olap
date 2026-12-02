import streamlit as st
from components.charts.bar_member import member_bar_chart
from components.charts.line_slice import slice_line_chart
from services.queries.cube import (
    SLICE_DIMENSOES,
    membros,
    slice_membros,
    slice_por_hora,
    slice_resumo,
)
from utils.format import fmt_num


class DelayByAttributes:
    @staticmethod
    def render():
        st.subheader("Pontualidade por dimensão")

        with st.container(border=True):
            dimensao = st.selectbox("Dimensão fatiada", list(SLICE_DIMENSOES))
            opcoes = membros(dimensao)
            if not opcoes:
                st.warning(f"A dimensão {dimensao} não tem membros.")
                st.stop()
            membro = st.selectbox("Membro", opcoes, index=min(0, len(opcoes) - 1))

        resumo = slice_resumo(dimensao, membro)
        hora = slice_por_hora(dimensao, membro)
        barras = slice_membros(dimensao)
        linha = resumo.dados.iloc[0]

        a, b, c, d = st.columns(4)
        a.metric("Capturas na fatia", fmt_num(linha["capturas_fatia"]), border=True)
        b.metric(
            "Capturas fora da fatia", fmt_num(linha["capturas_resto"]), border=True
        )
        c.metric(
            "Atraso na fatia", fmt_num(linha["atraso_fatia"], "{:.2f} min"), border=True
        )
        d.metric(
            "Atraso no restante",
            fmt_num(linha["atraso_resto"], "{:.2f} min"),
            border=True,
        )

        with st.container(border=True):
            slice_line_chart(hora.dados, membro)

        with st.container(border=True):
            member_bar_chart(
                barras.dados,
                membro,
                f"Membros de {dimensao} — a fatia está em destaque",
            )
