import streamlit as st
from components.census_map import CensusMapComponent, get_setor_sk
from components.charts.line_delay import serie_nivel
from services.queries.cube import (
    drill_horas,
    regioes,
    rollup_geo,
)


class DelayByRegionComponent:
    @staticmethod
    def render():
        st.subheader("Pontualidade - Regiões")

        # 1. Seletor de região
        with st.container(border=True):
            nomes = ["Todas as regiões"] + regioes()
            regiao = st.selectbox("Região", nomes)
            regiao_filtro = None if regiao == "Todas as regiões" else regiao

        # 2. Container de setor censitário (só aparece com uma região selecionada)
        nome_setor = None
        setor_sk = None

        if regiao_filtro is not None:
            # Chaves de estado para este componente
            key_base  = f"region_{regiao_filtro}"
            key_open  = f"{key_base}_picker_open"
            key_conf  = f"{key_base}_conf_nome"   # mesma chave interna do render_selector

            st.session_state.setdefault(key_open, False)
            st.session_state.setdefault(key_conf, None)

            with st.container(border=True):
                picker_aberto   = st.session_state[key_open]
                setor_confirmado = st.session_state[key_conf]

                if setor_confirmado or picker_aberto:
                    # Delega todo o controle de UI ao componente
                    nome_setor = CensusMapComponent.render_selector(
                        regiao_filtro, key=key_base
                    )
                    # Se o usuário clicou "Alterar", o componente limpou key_conf;
                    # mantemos o picker aberto para rexibir o mapa.
                    if st.session_state[key_conf] is None:
                        st.session_state[key_open] = True
                else:
                    # Estado inicial: picker fechado
                    c1, c2 = st.columns([4, 1])
                    c1.markdown("**Setor censitário** — nenhum selecionado")
                    if c2.button("Escolher", key=f"{key_base}_open", type="secondary"):
                        st.session_state[key_open] = True
                        st.rerun()

            if nome_setor is not None:
                setor_sk = get_setor_sk(regiao_filtro, nome_setor)

        # 3. Visualização de acordo com o nível de drill-down
        with st.container(border=True):
            if regiao_filtro is None:
                st.markdown("**Município** → região")
                cidade = rollup_geo("Região")
                serie_nivel(
                    cidade.dados,
                    "Atraso médio por região — escolha uma região para descer",
                )
            elif setor_sk is None:
                st.markdown(f"**Município** → **{regiao}** → setor")
                st.caption("Atraso médio por setor censitário — selecione um setor no mapa acima.")
                CensusMapComponent.render_heatmap_regiao(
                    regiao_filtro, key=f"heatmap_{regiao_filtro}"
                )
            else:
                st.markdown(f"**Município** → **{regiao}** → **{nome_setor}** → hora")
                horas = drill_horas(setor_sk)
                serie_nivel(horas.dados, f"Atraso médio por hora · {nome_setor}")
