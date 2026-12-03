from datetime import date

import streamlit as st
from components.animated_map import render_animacao_viagem
from services.queries.cube import coluna_rota, opcoes, periodo_disponivel
from services.ui import pagina

pagina("Cobertura — Mapa animado")

cobertura = periodo_disponivel()
rota_col = coluna_rota()
rotas = opcoes(rota_col) if rota_col else []

with st.container(border=True):
    c_data, c_rota = st.columns([1, 2])
    dia_sel = c_data.date_input(
        "Dia da viagem",
        value=cobertura[1],
        min_value=cobertura[0],
        max_value=cobertura[1],
    )
    opcoes_rotas = ["Todas"] + rotas
    rota_sel = c_rota.selectbox("Filtrar por rota", opcoes_rotas)

if not isinstance(dia_sel, date):
    st.info("Selecione uma data válida.")
    st.stop()

rota_filtro = None if rota_sel == "Todas" else rota_sel
render_animacao_viagem(dia_sel, rota_nome=rota_filtro)
