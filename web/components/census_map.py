"""Componente de mapa interativo de setores censitários.

Dois modos:
  - Seletor: usuário clica em um setor, confirma, e o nome é retornado.
  - Heatmap: exibe uma métrica por setor com escala de cores (sem interação).
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from services.queries.cube import atraso_por_setor, setores_geo
from shapely.wkt import loads as wkt_loads

# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def _load_setores(regiao: str) -> pd.DataFrame:
    return setores_geo(regiao).dados


def _build_geojson(df: pd.DataFrame) -> dict:
    """Converte DataFrame com geometria_wkt para GeoJSON FeatureCollection."""
    features = []
    for _, row in df.iterrows():
        try:
            geom = wkt_loads(row["geometria_wkt"])
        except Exception:
            continue
        features.append(
            {
                "type": "Feature",
                "id": str(row["cd_setor"]),
                "geometry": geom.__geo_interface__,
                "properties": {"nome": row["nome"], "cd_setor": row["cd_setor"]},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _build_figure(
    df: pd.DataFrame,
    geojson: dict,
    z_values: list[float],
    colorscale: list | str,
    colorbar_title: str | None,
    selecionado_cd: str | None = None,
    map_style: str = "open-street-map",
    hover_z: str | None = None,
    fit_bounds: bool = False,
) -> go.Figure:
    hover = "<b>%{text}</b>"
    if hover_z:
        hover += f"<br>{hover_z}"
    hover += "<extra></extra>"
    fig = go.Figure(
        go.Choroplethmap(
            geojson=geojson,
            locations=df["cd_setor"].tolist(),
            featureidkey="id",
            z=z_values,
            text=df["nome"].tolist(),
            colorscale=colorscale,
            showscale=colorbar_title is not None,
            colorbar=dict(title=colorbar_title, thickness=14)
            if colorbar_title
            else None,
            marker_opacity=0.65,
            marker_line_width=1,
            marker_line_color="#334155",
            hovertemplate=hover,
            # cd_setor fica no customdata para recuperar no evento de clique
            customdata=df["cd_setor"].tolist(),
        )
    )

    # Destaque do setor selecionado (borda mais grossa)
    if selecionado_cd is not None:
        df_sel = df[df["cd_setor"] == selecionado_cd]
        if not df_sel.empty:
            geojson_sel = _build_geojson(df_sel)
            fig.add_trace(
                go.Choroplethmap(
                    geojson=geojson_sel,
                    locations=df_sel["cd_setor"].tolist(),
                    featureidkey="id",
                    z=[1.0],
                    text=df_sel["nome"].tolist(),
                    colorscale=[[0, "#f97316"], [1, "#f97316"]],
                    showscale=False,
                    marker_opacity=0.85,
                    marker_line_width=3,
                    marker_line_color="#c2410c",
                    hovertemplate="<b>%{text}</b> ✓<extra></extra>",
                    customdata=df_sel["cd_setor"].tolist(),
                )
            )

    center_lat = float(df["latitude_centroide"].mean())
    center_lon = float(df["longitude_centroide"].mean())

    mapa = dict(
        style=map_style,
        center=dict(lat=center_lat, lon=center_lon),
        zoom=12,
    )
    if fit_bounds:
        mapa["fitbounds"] = "locations"

    fig.update_layout(
        map=mapa,
        height=460,
        margin=dict(l=0, r=0, t=0, b=0),
        legend_visible=False,
    )
    return fig


# ---------------------------------------------------------------------------
# Componente público
# ---------------------------------------------------------------------------


class CensusMapComponent:
    """Mapa interativo de setores censitários.

    render_selector  → seleção por clique + confirmação; retorna nome do setor
    render_heatmap   → mapa de calor por métrica; sem retorno
    """

    @staticmethod
    def render_selector(regiao: str, key: str = "census_map") -> str | None:
        """Mapa de seleção de setor. Retorna o nome confirmado ou None."""
        key_sel = f"{key}_sel_cd"
        key_conf = f"{key}_conf_nome"

        st.session_state.setdefault(key_sel, None)
        st.session_state.setdefault(key_conf, None)

        # Setor já confirmado: exibe badge e permite alterar
        if st.session_state[key_conf] is not None:
            c1, c2 = st.columns([4, 1])
            c1.success(f"Setor selecionado: **{st.session_state[key_conf]}**")
            if c2.button("Alterar", key=f"{key}_alterar"):
                st.session_state[key_sel] = None
                st.session_state[key_conf] = None
                st.rerun()
            return st.session_state[key_conf]

        df = _load_setores(regiao)
        if df.empty:
            st.warning(f"Nenhum setor com geometria disponível para '{regiao}'.")
            return None

        geojson = _build_geojson(df)
        selecionado_cd = st.session_state[key_sel]

        # Escala neutra: azul claro uniforme, laranja para o selecionado
        z_base = [0.5] * len(df)
        colorscale_base = [[0.0, "#bfdbfe"], [1.0, "#bfdbfe"]]

        fig = _build_figure(df, geojson, z_base, colorscale_base, None, selecionado_cd)

        state = st.plotly_chart(
            fig, on_select="rerun", key=f"{key}_chart", width="stretch"
        )

        # Processa clique
        points = []
        if state and hasattr(state, "selection"):
            points = state.selection.points or []
        elif isinstance(state, dict):
            points = state.get("selection", {}).get("points", [])

        if points:
            pt = points[0]
            cd = pt.get("location") or pt.get("customdata")
            if cd and cd != selecionado_cd:
                st.session_state[key_sel] = str(cd)
                st.rerun()

        # Instrução / confirmação
        if selecionado_cd is not None:
            match = df[df["cd_setor"] == selecionado_cd]
            nome = match.iloc[0]["nome"] if not match.empty else selecionado_cd
            st.info(f"Setor clicado: **{nome}**")
            if st.button("Confirmar seleção", key=f"{key}_confirmar", type="primary"):
                st.session_state[key_conf] = nome
                st.rerun()
        else:
            st.caption("Clique em um setor censitário no mapa para selecioná-lo.")

        return None

    @staticmethod
    def render_heatmap(
        regiao: str,
        df_valores: pd.DataFrame,
        coluna_cd: str,
        coluna_valor: str,
        label_cor: str,
        key: str = "census_heatmap",
        hover_z: str | None = None,
        fit_bounds: bool = False,
    ) -> None:
        """Mapa de calor por setor censitário.

        Args:
            regiao:       Região para carregar geometrias.
            df_valores:   DataFrame com `coluna_cd` (cd_setor) e `coluna_valor`.
            coluna_cd:    Coluna de cd_setor em df_valores.
            coluna_valor: Coluna com o valor a representar.
            label_cor:    Título da barra de cores.
        """
        df_geo = _load_setores(regiao)
        if df_geo.empty:
            st.warning(f"Nenhuma geometria disponível para '{regiao}'.")
            return

        df = df_geo.merge(
            df_valores, left_on="cd_setor", right_on=coluna_cd, how="left"
        )
        z_values = df[coluna_valor].fillna(0).tolist()
        geojson = _build_geojson(df)

        fig = _build_figure(
            df,
            geojson,
            z_values,
            "YlOrRd",
            label_cor,
            map_style="carto-positron",
            hover_z=hover_z,
            fit_bounds=fit_bounds,
        )
        st.plotly_chart(fig, width="stretch", key=key)

    @staticmethod
    def render_heatmap_regiao(
        regiao: str,
        key: str = "census_heatmap_delay",
    ) -> None:
        """Atalho: mapa de calor de atraso médio para todos os setores da região."""
        df_valores = atraso_por_setor(regiao).dados
        if df_valores.empty:
            st.info("Sem dados de atraso para os setores desta região.")
            return
        CensusMapComponent.render_heatmap(
            regiao=regiao,
            df_valores=df_valores,
            coluna_cd="cd_setor",
            coluna_valor="atraso_medio_min",
            label_cor="Atraso médio (min)",
            key=key,
        )


def get_setor_sk(regiao: str, nome_setor: str) -> int | None:
    """Retorna o setor_sk a partir do nome do setor (usa cache de _load_setores)."""
    df = _load_setores(regiao)
    match = df[df["nome"] == nome_setor]
    return int(match.iloc[0]["setor_sk"]) if not match.empty else None
