import streamlit as st
from components.operation import (
    render_aderencia_programacao,
    render_impacto_viagens_extras,
    render_ranking_criticidade,
)
from services.ui import pagina
from services.queries.cube import Subcubo, coluna_rota, opcoes, periodo_disponivel


pagina("Dice")

tab_aderencia, tab_ranking, tab_extras = st.tabs(
    ["Aderência à Escala", "Ranking de Criticidade", "Viagens Extras"]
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
    st.stop()

sub = Subcubo(
    inicio=periodo[0],
    fim=periodo[1],
    tipos_dia=tuple(tipos_sel),
    regioes=tuple(regioes_sel),
    periodos=tuple(periodos_sel),
    rotas=tuple(rotas_sel),
)

with tab_aderencia:
    render_aderencia_programacao(sub)

with tab_ranking:
    render_ranking_criticidade(sub)

with tab_extras:
    render_impacto_viagens_extras(sub)