import plotly.express as px
import streamlit as st
from services.queries.cube import Subcubo
from services.queries.operation import (
    conformidade_por_estagio,
)


class OperationConformityComponent:
    @staticmethod
    def render(sub: Subcubo):
        st.subheader("Conformidade Contratual ao Longo do Percurso")
        consulta = conformidade_por_estagio(sub)
        df = consulta.dados

        if df.empty:
            st.info(
                "Sem registros de conformidade contratual para o recorte selecionado."
            )
            return

        col_esq, col_dir = st.columns(2, border=True)

        with col_esq:
            por_estagio = df.groupby(
                ["estagio_percurso", "conformidade"], as_index=False
            )["capturas"].sum()
            fig_estagio = px.bar(
                por_estagio,
                x="estagio_percurso",
                y="capturas",
                color="conformidade",
                barmode="stack",
                title="Proporção por Estágio do Percurso",
                labels={
                    "estagio_percurso": "Estágio do percurso",
                    "capturas": "% das capturas",
                    "conformidade": "Conformidade",
                },
            )
            fig_estagio.update_layout(
                height=350,
                margin=dict(l=10, r=10, t=40, b=10),
                legend=dict(orientation="h", yanchor="top", y=1.02, x=0),
            )
            st.plotly_chart(fig_estagio, use_container_width=True)

        with col_dir:
            por_pico = df.groupby(["faixa_pico", "conformidade"], as_index=False)[
                "capturas"
            ].sum()
            fig_pico = px.bar(
                por_pico,
                x="faixa_pico",
                y="capturas",
                color="conformidade",
                barmode="group",
                title="Volume por Faixa Horária",
                labels={
                    "faixa_pico": "Faixa horária",
                    "capturas": "Capturas GPS",
                    "conformidade": "Conformidade",
                },
            )
            fig_pico.update_layout(
                height=350,
                margin=dict(l=10, r=10, t=40, b=10),
                legend=dict(orientation="h", yanchor="top", y=1.02, x=0),
            )
            st.plotly_chart(fig_pico, use_container_width=True)
