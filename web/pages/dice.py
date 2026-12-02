import streamlit as st
from services.queries.cube import (
    Subcubo,
    atraso_por_regiao,
    clausula,
    coluna_rota,
    heatmap_atraso,
    kpis,
    opcoes,
    periodo_disponivel,
)
from services.ui import heatmap, pagina, sql
from utils.format import fmt_num
from components.charts.bar_region import region_bar_chart

pagina("Dice")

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
    st.stop()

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
    st.stop()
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
m2.metric("Veículos", fmt_num(subcubo.dados.iloc[0]["veiculos"]))
m3.metric("Atraso médio", fmt_num(subcubo.dados.iloc[0]["atraso_medio"], "{:.2f} min"))
m4.metric("No horário", fmt_num(subcubo.dados.iloc[0]["pct_horario"], "{:.1f}%"))

heatmap(grade.dados, "Atraso médio no subcubo · hora × dia da semana")
region_bar_chart(por_regiao.dados, "Atraso médio por região, dentro do mesmo subcubo")

where, params = clausula(sub)
st.caption("Predicado do subcubo: " + where)
sql(grade)
