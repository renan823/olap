import streamlit as st
from components.charts.bar_region import region_bar_chart
from services.queries.cube import (
    Subcubo,
    atraso_por_regiao,
    clausula,
    coluna_rota,
    heatmap_atraso,
    kpis,
    kpis_por_linha,
    opcoes,
    periodo_disponivel,
)
from services.ui import heatmap
from utils.format import fmt_num


class DelayDiceComponent:
    @staticmethod
    def render():
        st.subheader("Pontualidade - Slice + Dice")

        st.markdown(
            """
O **Slice** fixa o período e os filtros abaixo — isso recorta o cubo em uma fatia temporal e dimensional.
O **Dice** exige pelo menos **duas dimensões restritas simultaneamente**,
formando um subcubo onde os indicadores serão calculados.
"""
        )

        cobertura = periodo_disponivel()
        tipos = opcoes("d.tipo_dia")
        regioes = opcoes("r.nome_regiao")
        periodos = opcoes("h.periodo_dia")
        rota_col = coluna_rota()
        rotas = opcoes(rota_col) if rota_col else []

        periodo = st.date_input(
            "Período",
            value=cobertura,
            min_value=cobertura[0],
            max_value=cobertura[1],
        )
        c1, c2, c3 = st.columns(3)
        tipos_sel = c1.multiselect("Tipo de dia", tipos, placeholder="Todos")
        regioes_sel = c2.multiselect("Região", regioes, placeholder="Todas")
        periodos_sel = c3.multiselect("Período do dia", periodos, placeholder="Todos")
        rotas_sel = st.multiselect("Rota", rotas, placeholder="Todas") if rotas else []

        if not isinstance(periodo, tuple) or len(periodo) != 2:
            st.info("Escolha o início e o fim do período.")
            return

        sub = Subcubo(
            inicio=periodo[0],
            fim=periodo[1],
            tipos_dia=tuple(tipos_sel),
            regioes=tuple(regioes_sel),
            periodos=tuple(periodos_sel),
            rotas=tuple(rotas_sel),
        )
        restritas = sub.dimensoes_restritas(cobertura)
        if len(restritas) < 2:
            st.warning(
                "Com menos de duas dimensões restritas isto ainda não é um dice. "
                + (
                    "Nenhuma dimensão está restrita."
                    if not restritas
                    else f"Só está restrita: {restritas[0]}."
                )
                + " Selecione pelo menos mais uma."
            )
            return
        st.caption("Subcubo restrito em: " + ", ".join(restritas) + ".")

        cubo = kpis()
        subcubo = kpis(sub)
        grade = heatmap_atraso(sub)
        por_regiao = atraso_por_regiao(sub)

        total = float(cubo.dados.iloc[0]["capturas"] or 0)
        dentro = float(subcubo.dados.iloc[0]["capturas"] or 0)
        parte = 100.0 * dentro / total if total else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(
            "Capturas no subcubo",
            fmt_num(dentro),
            delta=f"{parte:.1f}% do cubo",
            delta_color="off",
        )
        m2.metric(
            "Atraso médio", fmt_num(subcubo.dados.iloc[0]["atraso_medio"], "{:.2f} min")
        )
        m3.metric("ICO", fmt_num(subcubo.dados.iloc[0]["ico"], "{:.1f}%"))
        m4.metric(
            "% Atraso severo",
            fmt_num(subcubo.dados.iloc[0]["pct_atraso_severo"], "{:.1f}%"),
        )

        heatmap(grade.dados, "Atraso médio no subcubo · hora × dia da semana")
        region_bar_chart(
            por_regiao.dados, "Atraso médio por região, dentro do mesmo subcubo"
        )

        # Tabela por linha (C3)
        por_linha = kpis_por_linha(sub)
        if por_linha is not None and not por_linha.dados.empty:
            st.subheader("AM, ICO e % Atraso severo por linha")
            st.caption(
                f"Apenas linhas com ≥ 30 capturas no subcubo. {len(por_linha.dados)} linhas."
            )
            st.dataframe(
                por_linha.dados.rename(
                    columns={
                        "linha": "Linha",
                        "capturas": "Capturas",
                        "atraso_medio_min": "AM (min)",
                        "ico": "ICO (%)",
                        "trpp": "TRPP (%)",
                        "pct_atraso_severo": "% Atraso severo",
                    }
                ).style.format(
                    {
                        "AM (min)": "{:.2f}",
                        "ICO (%)": "{:.1f}",
                        "TRPP (%)": "{:.1f}",
                        "% Atraso severo": "{:.1f}",
                        "Capturas": "{:,.0f}",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )

        where, _ = clausula(sub)
        st.caption("Predicado do subcubo: " + where)
