import streamlit as st
from services.queries.cube import MEDIDAS, PIVOT_DIMENSOES, pivot
from services.ui import heatmap_pivot


class DelayPivotComponent:
    @staticmethod
    def render():
        st.subheader("Pontualidade - Pivot")

        if "pivot_linha" not in st.session_state:
            st.session_state.pivot_linha = "Dia da semana"
            st.session_state.pivot_coluna = "Hora"

        def _girar() -> None:
            st.session_state.pivot_linha, st.session_state.pivot_coluna = (
                st.session_state.pivot_coluna,
                st.session_state.pivot_linha,
            )

        nomes = list(PIVOT_DIMENSOES)
        c1, c2, c3 = st.columns([2, 2, 1])
        with c1:
            linha = st.selectbox("Linhas", nomes, key="pivot_linha")
        with c2:
            coluna = st.selectbox("Colunas", nomes, key="pivot_coluna")
        with c3:
            st.write("")
            st.write("")
            st.button("Girar eixos", on_click=_girar, width="stretch")

        medida = st.selectbox("Medida", list(MEDIDAS))

        if linha == coluna:
            st.warning(
                "Linha e coluna precisam ser dimensões diferentes. Gire os eixos ou escolha outra."
            )
            st.stop()

        vista = pivot(linha, coluna, medida)
        st.caption(
            f"{len(vista.dados)} células. O conjunto de capturas é o cubo inteiro; "
            f"a agregação é {MEDIDAS[medida]}."
        )
        heatmap_pivot(vista.dados, linha, coluna, medida)
