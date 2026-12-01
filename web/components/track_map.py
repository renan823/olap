import streamlit as st
import pandas as pd
from numpy.random import default_rng as rng
from components.route_search import RouteSearchComponent, SelectedRoutesComponent

APPLIED_ROUTES_KEY = "applied_routes"
MAP_ACTIVE_KEY = "map_active"

class _MapComponent:
    @staticmethod
    def _load_route_points(routes: list[dict[str, str]]) -> pd.DataFrame:
        return pd.DataFrame([])
    
    @staticmethod
    def render():
        is_active: bool = st.session_state.get(MAP_ACTIVE_KEY, False)
        routes: list[dict[str, str]] = st.session_state.get(APPLIED_ROUTES_KEY, [])

        if not is_active:
            st.info("Selecione as rotas ao lado e clique em **Aplicar** para exibir o mapa.")
            return
        
        if not routes:
            st.warning("Nenhuma rota aplicada para visualização.")
            return

        
        df = pd.DataFrame(
            rng(0).standard_normal((100, 2)) / [100, 100] + [-22.01, -47.89],
            columns=["lat", "lon"],
        )

        st.map(df, alt="Sample points near San Francisco")

class TrackMapComponent:
    @staticmethod
    def render():
        with st.container(border=True):
            # Colunas do mapa e sidebar
            col1, col2 = st.columns([3, 1])
    
            # Mapa
            with col1:
                st.subheader("Mapa de movimentação dos ônibus")
                st.caption("Movimentação dos ônibus selecionados")
                _MapComponent.render()
    
            # Sidebar
            with col2:
                st.subheader("Busca de rotas")
                st.caption("Seleicona as rotas para ver a animação")
                current_routes = RouteSearchComponent.render()
                st.divider()
                SelectedRoutesComponent.render()

                # Botao de aplicar
                if st.button("Aplicar", type="primary", use_container_width=True):
                    st.session_state[APPLIED_ROUTES_KEY] = list(current_routes)
                    st.session_state[MAP_ACTIVE_KEY] = True
                    st.rerun()