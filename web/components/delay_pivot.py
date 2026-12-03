import pandas as pd
import streamlit as st
from services.queries.cube import capturas_por_linha_categoria, capturas_por_periodo_categoria

_ORDEM_CATEGORIA = ["Adiantado", "No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
_ORDEM_PERIODO = {"Madrugada": 1, "Manhã": 2, "Tarde": 3, "Noite": 4}


class DelayPivotComponent:
    @staticmethod
    def render():
        st.subheader("Capturas por Linha × Categoria de atraso")

        consulta = capturas_por_linha_categoria()
        if consulta is None:
            st.info("dim_rota não está disponível para este conjunto de dados.")
            return

        df = consulta.dados
        if df.empty:
            st.info("Sem capturas.")
            return

        cats = [c for c in _ORDEM_CATEGORIA if c in df["categoria_atraso"].unique()]
        pivot_linhas = (
            df.pivot_table(
                index="linha",
                columns="categoria_atraso",
                values="capturas",
                aggfunc="sum",
                fill_value=0,
            )[cats]
            .rename_axis(index="Linha", columns=None)
        )

        st.dataframe(pivot_linhas, use_container_width=True)

        st.markdown(
            "_Pivot: selecione uma linha para torná-la filtro "
            "e ver a distribuição por período do dia._"
        )

        linhas = sorted(df["linha"].unique())
        nomes = df.drop_duplicates("linha").set_index("linha")["nome_rota"]
        rotulos = {
            l: f"{l} · {nomes[l]}" if pd.notna(nomes.get(l)) else l
            for l in linhas
        }
        linha_sel = st.selectbox("Linha", linhas, format_func=lambda l: rotulos.get(l, l))

        st.subheader(f"Capturas por Período × Categoria de atraso — {linha_sel}")

        consulta2 = capturas_por_periodo_categoria(linha_sel)
        if consulta2 is None or consulta2.dados.empty:
            st.info("Sem capturas para esta linha.")
            return

        df2 = consulta2.dados
        cats2 = [c for c in _ORDEM_CATEGORIA if c in df2["categoria_atraso"].unique()]
        pivot_periodos = (
            df2.pivot_table(
                index="periodo_dia",
                columns="categoria_atraso",
                values="capturas",
                aggfunc="sum",
                fill_value=0,
            )[cats2]
            .rename_axis(index="Período", columns=None)
        )
        pivot_periodos = pivot_periodos.iloc[
            pivot_periodos.index.map(lambda x: _ORDEM_PERIODO.get(x, 99)).argsort()
        ]

        st.dataframe(pivot_periodos, use_container_width=True)
        st.caption(
            f"Linha filtrada: {linha_sel}. "
            f"{int(df2['capturas'].sum()):,} capturas distribuídas por "
            f"{len(pivot_periodos)} períodos e {len(cats2)} categorias."
        )
