import pydeck as pdk
import streamlit as st
from services.queries.cube import kpis_home, rotas_mapa
from services.ui import pagina
from utils.format import fmt_num

pagina("Mobilidade Urbana · São Carlos")

# ── KPIs ──────────────────────────────────────────────────────────────────────
kpis = kpis_home()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Capturas de posição", fmt_num(kpis["capturas"]), border=True)
c2.metric("Veículos rastreados", str(kpis["veiculos"]), border=True)
c3.metric("Linhas analisadas", str(kpis["linhas"]), border=True)
c4.metric("Paradas no sistema", fmt_num(kpis["paradas"]), border=True)

c5, c6, c7, c8 = st.columns(4)
c5.metric("Atraso médio", fmt_num(kpis["atraso_medio"], "{:.2f} min"), border=True)
c6.metric("No horário (ICO)", fmt_num(kpis["pct_horario"], "{:.1f}%"), border=True)
c7.metric("Viagens rastreadas", fmt_num(kpis["viagens"]), border=True)
_periodo = f"{kpis['inicio'].strftime('%d/%m/%y')} – {kpis['fim'].strftime('%d/%m/%y')}"
c8.metric("Período coberto", _periodo, border=True)

# ── Mapa estático ──────────────────────────────────────────────────────────────
paths, pontos = rotas_mapa()

deck = pdk.Deck(
    layers=[
        pdk.Layer(
            "PathLayer",
            data=paths,
            get_path="path",
            get_color="cor",
            width_min_pixels=1,
            width_scale=2,
            pickable=True,
        ),
        pdk.Layer(
            "ScatterplotLayer",
            data=pontos,
            get_position=["longitude", "latitude"],
            get_fill_color=[90, 90, 90, 180],
            get_radius=40,
            radius_min_pixels=2,
            radius_max_pixels=5,
        ),
    ],
    initial_view_state=pdk.ViewState(latitude=-22.0175, longitude=-47.8908, zoom=12),
    map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
    tooltip={"html": "<b>Linha {linha}</b>"},
)
st.pydeck_chart(deck, width="stretch")

# ── Questões norteadoras ───────────────────────────────────────────────────────
st.markdown("### Questões norteadoras")

_CONSULTAS = [
    {
        "id": "C1",
        "operacao": "Drill-down · Oferta",
        "pergunta": "Quantas partidas cada linha oferece em cada período do dia? Como se distribuem por hora e por janela de 15 minutos?",
        "pagina": "pages/offerings.py",
    },
    {
        "id": "C2",
        "operacao": "Drill-down · Cobertura",
        "pergunta": "Quantas paradas e linhas distintas atendem a cidade? Como se distribuem por setor censitário? Quais paradas concentram mais linhas?",
        "pagina": "pages/coverage.py",
    },
    {
        "id": "C3",
        "operacao": "Slice + Dice · Pontualidade",
        "pergunta": "Nos dias úteis em horários de pico, qual é o atraso médio e a proporção de leituras com atraso severo em um conjunto de linhas e setores censitários?",
        "pagina": "pages/delay.py",
    },
    {
        "id": "C4",
        "operacao": "Pivot · Pontualidade",
        "pergunta": "Como o atraso médio e o percentual no horário se distribuem ao longo da semana e do dia?",
        "pagina": "pages/delay.py",
    },
    {
        "id": "C5",
        "operacao": "Drill-across · Oferta",
        "pergunta": "Qual é a Taxa de Visibilidade da Oferta (TVO), razão entre viagens observadas e partidas programadas, por linha, data e horário? Onde a TVO fica abaixo de 80% para priorizar fiscalização presencial? A ausência de registro pode indicar partida não realizada ou falha na transmissão das posições.",
        "pagina": "pages/operation.py",
    },
    {
        "id": "C6",
        "operacao": "Drill-across · Pontualidade e Clima",
        "pergunta": "Condições meteorológicas adversas como chuva intensa estão associadas a maiores atrasos operacionais?",
        "pagina": "pages/climate.py",
    },
]

for i in range(0, 6, 2):
    col_a, col_b = st.columns(2)
    for col, c in zip([col_a, col_b], _CONSULTAS[i : i + 2]):
        with col:
            with st.container(border=True):
                with st.container(height=120, border=False):
                    st.markdown(f"**{c['id']} · {c['operacao']}**")
                    st.markdown(f"{c['pergunta']}")
                if c["pagina"]:
                    if st.button("Ver análise", key=f"nav_{c['id']}"):
                        st.switch_page(c["pagina"])
