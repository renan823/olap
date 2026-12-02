from datetime import date, datetime
from time import time
from zoneinfo import ZoneInfo

import pandas as pd
import pydeck as pdk
import streamlit as st
from components.route_search import RouteSearchComponent, SelectedRoutesComponent
from numpy.random import default_rng as rng
from services.queries.vehicle import QueryVehiclePositionsByRoute

APPLIED_ROUTES_KEY = "applied_routes"
MAP_ACTIVE_KEY = "map_active"

APPLIED_DATE_KEY = "applied_date"
SELECTED_DATE_KEY = "selected_route_date"

DELAY_COLORS_RGB: dict[str, list[int]] = {
    "No horário": [34, 197, 94, 220],  # verde
    "Atraso leve": [234, 179, 8, 225],  # amarelo
    "Atraso moderado": [249, 115, 22, 235],  # laranja
    "Atraso severo": [239, 68, 68, 245],  # vermelho
}
DEFAULT_COLOR_RGB = [100, 116, 139, 200]


def _default_today_sp():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


@st.cache_data(show_spinner="Carregando posições e calculando velocidades...")
def _load_positions_df(
    trip_ids_tuple: tuple[str, ...], target_date: date
) -> pd.DataFrame:
    rows = QueryVehiclePositionsByRoute.execute(list(trip_ids_tuple), target_date)
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df["capturado_em"] = pd.to_datetime(df["capturado_em"])
    df["janela_minuto"] = pd.to_datetime(df["janela_minuto"])
    df["horario_inicio_fmt"] = df["horario_inicio"].astype(str)
    df["capturado_fmt"] = df["capturado_em"].dt.strftime("%H:%M:%S")
    df["janela_label"] = df["janela_minuto"].dt.strftime("%H:%M")

    df["velocidade_fmt"] = df["velocidade_media_kmh"].apply(
        lambda v: f"{float(v):.1f} km/h" if pd.notna(v) else "N/D"
    )
    df["atraso_min_fmt"] = df["atraso_min"].apply(
        lambda x: f"{float(x):+.1f} min" if pd.notna(x) else "N/D"
    )
    df["perc_fmt"] = df["percentual_percorrido"].apply(
        lambda p: f"{float(p):.0f}%" if pd.notna(p) else "N/D"
    )
    df["color_rgb"] = df["categoria_atraso"].map(
        lambda cat: DELAY_COLORS_RGB.get(str(cat), DEFAULT_COLOR_RGB)
    )
    return df


class _MapComponent:
    @staticmethod
    def _extract_trip_ids(applied_routes: list[dict]) -> list[str]:
        ids: list[str] = []
        seen: set[str] = set()
        for route in applied_routes:
            raw_id = route.get("id_viagem")
            if raw_id is not None:
                val = str(raw_id)
                if val not in seen:
                    seen.add(val)
                    ids.append(val)
        return ids

    @staticmethod
    def render():
        is_active: bool = st.session_state.get(MAP_ACTIVE_KEY, False)
        routes: list[dict[str, str]] = st.session_state.get(APPLIED_ROUTES_KEY, [])
        applied_date: date | None = st.session_state.get(APPLIED_DATE_KEY)

        if not is_active:
            st.info(
                "Selecione as rotas ao lado e clique em **Aplicar** para exibir o mapa."
            )
            return

        if not routes:
            st.warning("Nenhuma rota aplicada para visualização.")
            return

        trip_ids = _MapComponent._extract_trip_ids(routes)
        if not trip_ids:
            st.warning(
                "As rotas aplicadas não possuem `id_viagem` válido para consulta."
            )
            return

        df = _load_positions_df(tuple(sorted(trip_ids)), applied_date)
        if df.empty:
            st.warning("Nenhuma posição registrada para as rotas e data selecionadas.")
            return

        # Frames ordenados por minuto
        frames = sorted(df["janela_minuto"].unique())
        frame_labels = [pd.Timestamp(ts).strftime("%H:%M") for ts in frames]

        st.session_state.setdefault("anim_frame_idx", 0)
        st.session_state.setdefault("anim_playing", False)

        # Garante que o índice não estoure ao trocar de consulta
        max_idx = len(frames) - 1
        if st.session_state["anim_frame_idx"] > max_idx:
            st.session_state["anim_frame_idx"] = 0

        st.subheader(f"Animação de Rotas — {applied_date.strftime('%d/%m/%Y')}")

        # Controles temporais e de trilha
        ctrl_play, ctrl_step, ctrl_trail, ctrl_speed = st.columns([1, 1, 1.5, 1.5])
        with ctrl_play:
            play_label = "Pausar" if st.session_state["anim_playing"] else "Reproduzir"
            if st.button(play_label, use_container_width=True):
                st.session_state["anim_playing"] = not st.session_state["anim_playing"]
                st.rerun()

        with ctrl_step:
            if st.button("Reiniciar", use_container_width=True):
                st.session_state["anim_playing"] = False
                st.session_state["anim_frame_idx"] = 0
                st.rerun()

        with ctrl_trail:
            trail_minutes = st.selectbox(
                "Trilha (minutos)",
                options=[5, 10, 15, 30, 60],
                index=1,
            )

        with ctrl_speed:
            step_delay = st.select_slider(
                "Intervalo (s)",
                options=[0.2, 0.4, 0.8, 1.2],
                value=0.4,
            )

            selected_idx = st.slider(
                "Horário da animação",
                min_value=0,
                max_value=max_idx,
                value=st.session_state["anim_frame_idx"],
                format="%s",
                key="anim_slider",
            )
            # Atualiza o índice caso o usuário arraste o slider manualmente
            st.session_state["anim_frame_idx"] = selected_idx

            current_frame = pd.Timestamp(frames[selected_idx])
            trail_start = current_frame - pd.Timedelta(minutes=int(trail_minutes))

            # Segmentos de linha dentro da janela de trilha até o frame atual
            window_df = df[
                (df["janela_minuto"] > trail_start)
                & (df["janela_minuto"] <= current_frame)
                & df["prev_lat"].notna()
                & df["prev_lon"].notna()
            ].copy()

            # Posição mais recente de cada veículo até o frame atual
            up_to_now = df[df["janela_minuto"] <= current_frame].sort_values(
                ["id_viagem", "veiculo_sk", "capturado_em", "sequencia"]
            )
            latest_vehicles_df = up_to_now.groupby(
                ["id_viagem", "veiculo_sk"], as_index=False
            ).last()

            # KPIs do frame atual
            kpi1, kpi2, kpi3, kpi4 = st.columns(4)
            kpi1.metric("Horário", frame_labels[selected_idx])
            kpi2.metric("Veículos no quadro", len(latest_vehicles_df))

            vel_validas = latest_vehicles_df["velocidade_media_kmh"].dropna()
            kpi3.metric(
                "Vel. média atual",
                f"{vel_validas.mean():.1f} km/h" if not vel_validas.empty else "N/D",
            )

            atraso_critico = latest_vehicles_df["categoria_atraso"].isin(
                ["Atraso moderado", "Atraso severo"]
            )
            pct_atraso = (
                (atraso_critico.mean() * 100.0) if not latest_vehicles_df.empty else 0.0
            )
            kpi4.metric("Atraso mod./sev.", f"{pct_atraso:.0f}%")

            # Centro inicial do mapa
            center_lat = (
                float(latest_vehicles_df["latitude"].mean())
                if not latest_vehicles_df.empty
                else -23.55
            )
            center_lon = (
                float(latest_vehicles_df["longitude"].mean())
                if not latest_vehicles_df.empty
                else -46.63
            )

            line_layer = pdk.Layer(
                "LineLayer",
                data=window_df,
                get_source_position=["prev_lon", "prev_lat"],
                get_target_position=["longitude", "latitude"],
                get_color="color_rgb",
                get_width=4,
                pickable=True,
                auto_highlight=True,
            )

            vehicle_layer = pdk.Layer(
                "ScatterplotLayer",
                data=latest_vehicles_df,
                get_position=["longitude", "latitude"],
                get_fill_color="color_rgb",
                get_line_color=[255, 255, 255, 255],
                line_width_min_pixels=2,
                get_radius=45,
                radius_min_pixels=6,
                radius_max_pixels=14,
                pickable=True,
                auto_highlight=True,
            )

            tooltip = {
                "html": (
                    "<b>Viagem:</b> {id_viagem} | <b>Veículo SK:</b> {veiculo_sk}<br/>"
                    "<b>Horário:</b> {capturado_fmt} (Início: {horario_inicio_fmt})<br/>"
                    "<b>Velocidade média:</b> {velocidade_fmt}<br/>"
                    "<b>Atraso:</b> {atraso_min_fmt} ({categoria_atraso})<br/>"
                    "<b>Progresso:</b> {perc_fmt}"
                ),
                "style": {
                    "backgroundColor": "#111827",
                    "color": "#F9FAFB",
                    "fontSize": "12px",
                    "borderRadius": "6px",
                    "padding": "8px",
                },
            }

            view_state = pdk.ViewState(
                latitude=center_lat,
                longitude=center_lon,
                zoom=12,
                pitch=0,
            )

            deck = pdk.Deck(
                layers=[line_layer, vehicle_layer],
                initial_view_state=view_state,
                tooltip=tooltip,
                map_style=None,
            )

            st.pydeck_chart(deck, use_container_width=True)

            # Legenda de atraso
            st.caption(
                "Legenda de atraso: **Verde** = No horário (até 60s) · "
                "**Amarelo** = Atraso leve (até 180s) · "
                "**Laranja** = Atraso moderado (até 300s) · "
                "**Vermelho** = Atraso severo (> 300s)"
            )

            # Avanço automático quando em reprodução
            if st.session_state["anim_playing"]:
                if st.session_state["anim_frame_idx"] < max_idx:
                    time.sleep(float(step_delay))
                    st.session_state["anim_frame_idx"] += 1
                    st.rerun()
                else:
                    st.session_state["anim_playing"] = False


class TrackMapComponent:
    @staticmethod
    def render():
        # Salvar data atual
        st.session_state.setdefault(SELECTED_DATE_KEY, _default_today_sp())
        st.session_state.setdefault(APPLIED_DATE_KEY, _default_today_sp())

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

                # data obs
                selected_date = st.date_input(
                    "Data da observação",
                    key=SELECTED_DATE_KEY,
                    format="DD/MM/YYYY",
                )

                # Rotas
                current_routes = RouteSearchComponent.render()
                st.divider()
                SelectedRoutesComponent.render()

                # Botao de aplicar
                if st.button("Aplicar", type="primary", use_container_width=True):
                    st.session_state[APPLIED_DATE_KEY] = selected_date
                    st.session_state[APPLIED_ROUTES_KEY] = list(current_routes)
                    st.session_state[MAP_ACTIVE_KEY] = True
                    st.rerun()
