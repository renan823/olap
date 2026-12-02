import plotly.graph_objects as go
import streamlit as st
from services.queries.map import (
    geometria_e_paradas_viagem,
    trajetoria_viagem,
    viagens_disponiveis,
)

CORES_ATRASO = {
    "Adiantado": "#3b82f6",
    "No horário": "#10b981",
    "Atraso leve": "#f59e0b",
    "Atraso moderado": "#f97316",
    "Atraso severo": "#ef4444",
    "Não informado": "#64748b",
}


def _decodificar_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decodifica Google Encoded Polyline para lista de (latitude, longitude)."""
    coords: list[tuple[float, float]] = []
    index, lat, lng = 0, 0, 0
    length = len(encoded)

    while index < length:
        for is_lng in (False, True):
            shift, result = 0, 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((lat / 1e5, lng / 1e5))
    return coords


def render_animacao_viagem(data_selecionada, rota_nome: str | None = None) -> None:
    """Componente interativo de replay/animação da trajetória de um ônibus."""
    st.subheader("Simulação de Movimentação da Viagem")

    df_viagens = viagens_disponiveis(data_selecionada, rota_nome=rota_nome).dados
    if df_viagens.empty:
        st.info(
            "Nenhuma viagem com capturas GPS suficientes foi encontrada neste filtro."
        )
        return

    opcoes_viagem = {
        f"{row['linha']} ({row['sentido']}) • Veículo {row['veiculo']} • "
        f"{str(row['inicio_captura'])[11:16]} ({row['capturas']} pts)": row["id_viagem"]
        for _, row in df_viagens.iterrows()
    }

    c_sel, c_vel = st.columns([3, 1])
    rotulo_sel = c_sel.selectbox(
        "Selecione a viagem para simular", list(opcoes_viagem.keys())
    )
    vel_ms = c_vel.select_slider(
        "Velocidade (ms/quadro)",
        options=[800, 500, 300, 150, 80],
        value=300,
    )

    id_viagem = opcoes_viagem[rotulo_sel]
    df_traj = trajetoria_viagem(id_viagem, data_selecionada).dados

    if len(df_traj) < 2:
        st.warning(
            "A viagem selecionada possui menos de 2 pontos válidos para animação."
        )
        return

    geom_codificada, consulta_paradas = geometria_e_paradas_viagem(id_viagem)
    df_paradas = consulta_paradas.dados

    # Métricas resumo da viagem
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Capturas GPS", len(df_traj))
    m2.metric(
        "Início / Fim", f"{df_traj['horario'].iloc[0]} → {df_traj['horario'].iloc[-1]}"
    )
    m3.metric("Atraso Médio", f"{df_traj['atraso_min'].mean():.1f} min")
    m4.metric("Progresso Máx.", f"{df_traj['percentual_percorrido'].max()}%")

    # Camada 0: Traçado oficial da rota (se disponível)
    if geom_codificada:
        pontos_rota = _decodificar_polyline(geom_codificada)
        rota_lats = [p[0] for p in pontos_rota]
        rota_lons = [p[1] for p in pontos_rota]
    else:
        rota_lats = df_traj["latitude"].tolist()
        rota_lons = df_traj["longitude"].tolist()

    trace_rota = go.Scattermap(
        lat=rota_lats,
        lon=rota_lons,
        mode="lines",
        line=dict(width=4, color="#94a3b8"),
        name="Traçado da rota",
        hoverinfo="skip",
    )

    # Camada 1: Paradas do itinerário
    trace_paradas = go.Scattermap(
        lat=df_paradas["latitude"] if not df_paradas.empty else [],
        lon=df_paradas["longitude"] if not df_paradas.empty else [],
        mode="markers",
        marker=dict(size=7, color="#1e293b"),
        text=df_paradas["endereco"] if not df_paradas.empty else [],
        name="Paradas",
        hovertemplate="<b>Parada %{customdata}</b><br>%{text}<extra></extra>",
        customdata=df_paradas["posicao"] if not df_paradas.empty else [],
    )

    # Camada 2: Posição inicial do ônibus (será atualizada pelos frames)
    p0 = df_traj.iloc[0]
    cor0 = CORES_ATRASO.get(p0["categoria_atraso"], "#2563eb")
    trace_onibus = go.Scattermap(
        lat=[p0["latitude"]],
        lon=[p0["longitude"]],
        mode="markers+text",
        marker=dict(size=16, color=cor0),
        text=[f"🚌 {p0['horario']}"],
        textposition="top center",
        name="Ônibus",
        customdata=[
            [
                p0["atraso_min"],
                p0["categoria_atraso"],
                p0["percentual_percorrido"],
                p0["estagio_percurso"],
            ]
        ],
        hovertemplate=(
            "<b>Horário:</b> %{text}<br>"
            "<b>Status:</b> %{customdata[1]} (%{customdata[0]} min)<br>"
            "<b>Percorrido:</b> %{customdata[2]}% (%{customdata[3]})<extra></extra>"
        ),
    )

    # Construção dos quadros (frames) da animação
    frames = []
    steps = []
    for idx, row in df_traj.iterrows():
        cor = CORES_ATRASO.get(row["categoria_atraso"], "#2563eb")
        frame_name = str(idx)
        frames.append(
            go.Frame(
                name=frame_name,
                traces=[2],  # Atualiza apenas o índice 2 (trace_onibus)
                data=[
                    go.Scattermap(
                        lat=[row["latitude"]],
                        lon=[row["longitude"]],
                        marker=dict(size=16, color=cor),
                        text=[f"🚌 {row['horario']}"],
                        customdata=[
                            [
                                row["atraso_min"],
                                row["categoria_atraso"],
                                row["percentual_percorrido"],
                                row["estagio_percurso"],
                            ]
                        ],
                    )
                ],
            )
        )
        steps.append(
            dict(
                method="animate",
                args=[
                    [frame_name],
                    dict(mode="immediate", frame=dict(duration=vel_ms, redraw=True)),
                ],
                label=row["horario"],
            )
        )

    center_lat = float(df_traj["latitude"].mean())
    center_lon = float(df_traj["longitude"].mean())

    fig = go.Figure(
        data=[trace_rota, trace_paradas, trace_onibus],
        frames=frames,
        layout=go.Layout(
            map=dict(
                style="open-street-map",
                center=dict(lat=center_lat, lon=center_lon),
                zoom=13,
            ),
            height=540,
            margin=dict(l=0, r=0, t=10, b=0),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
            updatemenus=[
                dict(
                    type="buttons",
                    showactive=False,
                    x=0.01,
                    y=0.98,
                    xanchor="left",
                    yanchor="top",
                    bgcolor="rgba(255,255,255,0.9)",
                    buttons=[
                        dict(
                            label="▶ Play",
                            method="animate",
                            args=[
                                None,
                                dict(
                                    frame=dict(duration=vel_ms, redraw=True),
                                    fromcurrent=True,
                                    transition=dict(duration=0),
                                ),
                            ],
                        ),
                        dict(
                            label="⏸ Pause",
                            method="animate",
                            args=[
                                [None],
                                dict(
                                    frame=dict(duration=0, redraw=False),
                                    mode="immediate",
                                ),
                            ],
                        ),
                    ],
                )
            ],
            sliders=[
                dict(
                    active=0,
                    steps=steps,
                    x=0.05,
                    len=0.9,
                    y=0,
                    pad=dict(t=30, b=10),
                    currentvalue=dict(prefix="Captura: ", visible=True),
                )
            ],
        ),
    )

    st.plotly_chart(fig, use_container_width=True)
