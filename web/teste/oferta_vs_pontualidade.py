"""Oferta de Serviço vs. Pontualidade (C5) — TVO por linha, data e hora."""

import streamlit as st
from components.operation import render_aderencia_programacao
from services.queries.cube import Subcubo, coluna_rota, opcoes, periodo_disponivel
from services.ui import pagina

pagina("Oferta vs. Pontualidade (C5)")

st.markdown(
    """
A **Taxa de Visibilidade da Oferta (TVO)** compara partidas programadas com viagens
observadas no mesmo recorte temporal:

> **TVO = viagens observadas / partidas programadas × 100**

Uma TVO abaixo de 100% indica viagens não registradas. A causa pode ser uma partida não
realizada ou falha na transmissão — use data, linha e horário para priorizar fiscalização.
"""
)

cobertura = periodo_disponivel()
tipos = opcoes("d.tipo_dia")
regioes = opcoes("r.nome_regiao")
periodos = opcoes("h.periodo_dia")
rota_col = coluna_rota()
rotas = opcoes(rota_col) if rota_col else []

with st.container(border=True):
    c_data, c1, c2, c3 = st.columns([1.2, 1, 1, 1])
    periodo = c_data.date_input(
        "Período",
        value=cobertura,
        min_value=cobertura[0],
        max_value=cobertura[1],
    )
    tipos_sel = c1.multiselect("Tipo de dia", tipos, placeholder="Todos")
    periodos_sel = c2.multiselect("Período do dia", periodos, placeholder="Todos")
    rotas_sel = c3.multiselect("Rota", rotas, placeholder="Todas") if rotas else []

if not isinstance(periodo, tuple) or len(periodo) != 2:
    st.info("Escolha o início e o fim do período.")
    st.stop()

sub = Subcubo(
    inicio=periodo[0],
    fim=periodo[1],
    tipos_dia=tuple(tipos_sel),
    periodos=tuple(periodos_sel),
    rotas=tuple(rotas_sel),
)

render_aderencia_programacao(sub)
