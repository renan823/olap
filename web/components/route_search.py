import streamlit as st
from services.queries.route import QueryRouteByName

STORED_ROUTES_KEY = "selected_routes"
SELECT_KEY = "routes_select"


def _label(route: dict[str, str]) -> str:
    return f"{route['nome_rota']} - {route['descricao_direcao']}"


def _route_unique_key(route: dict[str, str]) -> tuple[str, str]:
    return (str(route["id_rota"]), str(route["id_viagem"]))


class RouteSearchComponent:
    @staticmethod
    def render() -> list[dict[str, str]]:
        st.session_state.setdefault(STORED_ROUTES_KEY, [])
        stored: list[dict[str, str]] = st.session_state[STORED_ROUTES_KEY]

        name = st.text_input(
            "Buscar rota",
            key="routes_search",
            placeholder="Ex.: Pacaembu",
        ).strip()

        if not name:
            st.caption("Digite um nome válido.")
            return stored

        routes = QueryRouteByName.execute(name)
        if not routes:
            st.warning("Nenhuma rota encontrada.")
            return stored

        options_map = {_label(route): route for route in routes}

        def _on_select_change() -> None:
            selected_label = st.session_state.get(SELECT_KEY)
            if not selected_label:
                return

            selected_route = options_map.get(selected_label)
            if selected_route is None:
                return

            existing_keys = {_route_unique_key(item) for item in st.session_state[STORED_ROUTES_KEY]}
            if _route_unique_key(selected_route) not in existing_keys:
                st.session_state[STORED_ROUTES_KEY].append(selected_route)

            # Limpa a seleção do selectbox após adicionar
            st.session_state[SELECT_KEY] = None

        st.selectbox(
            label=f"{len(routes)} resultado(s)",
            options=list(options_map.keys()),
            key=SELECT_KEY,
            index=None,
            placeholder="Selecione uma rota para adicionar",
            on_change=_on_select_change,
        )

        return stored


class SelectedRoutesComponent:
    @staticmethod
    def render() -> list[dict[str, str]]:
        st.session_state.setdefault(STORED_ROUTES_KEY, [])
        stored: list[dict[str, str]] = st.session_state[STORED_ROUTES_KEY]

        st.subheader("Rotas selecionadas")

        if not stored:
            st.info("Nenhuma rota selecionada até o momento.")
            return stored

        for idx, route in enumerate(list(stored)):
            col_info, col_action = st.columns([5, 1])
            with col_info:
                st.write(_label(route))
            with col_action:
                if st.button("", icon=":material/delete:", key=f"remove_route_{idx}_{_route_unique_key(route)}", type="primary"):
                    stored.pop(idx)
                    st.rerun()

        return stored