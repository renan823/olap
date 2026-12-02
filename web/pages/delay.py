import pydeck as pdk
import streamlit as st
from services.queries.cube import (
    drill_horas,
    drill_mapa,
    drill_setores,
    kpis,
    regioes,
    rollup_calendario,
    rollup_geo,
    rollup_relogio,
)
from services.ui import barras_horizontais, pagina, serie_nivel, trilha
from utils.format import fmt_num

pagina("Pontualidade de veículos")


st.subheader("Pontualidade - Geral")

cubo = kpis().dados.iloc[0]
st.metric("Atraso médio do cubo inteiro", fmt_num(cubo["atraso_medio"], "{:.2f} min"))

geo_niveis = ["Setor censitário", "Região", "Município"]
relogio_niveis = ["15 minutos", "Hora", "Período do dia"]
cal_niveis = ["Dia", "Dia da semana", "Tipo de dia"]

esquerda, direita = st.columns(2)
with esquerda:
    st.subheader("Geografia")
    st.caption("Setor censitário → Região cidade → Município")
    nivel_geo = st.select_slider("Nível geográfico", options=geo_niveis, value="Região")
    trilha(geo_niveis, nivel_geo)
    geo = rollup_geo(nivel_geo)
    if nivel_geo == "Setor censitário":
        st.caption(
            "Grão fino limitado aos 20 setores com maior atraso e pelo menos 30 capturas. "
            "Região e município agregam todas as capturas, não só esses 20."
        )
    else:
        st.caption(f"{len(geo.dados)} grupos neste nível.")
    serie_nivel(geo.dados, f"Atraso médio · {nivel_geo}")

with direita:
    st.subheader("Relógio")
    st.caption("Período de 15 min → Hora → Período do dia")
    nivel_hora = st.select_slider("Nível do dia", options=relogio_niveis, value="Hora")
    trilha(relogio_niveis, nivel_hora)
    relogio = rollup_relogio(nivel_hora)
    st.caption(f"{len(relogio.dados)} grupos neste nível.")
    serie_nivel(relogio.dados, f"Atraso médio · {nivel_hora}")

st.subheader("Calendário")
st.caption("Dia → Dia da semana → Tipo de dia")
nivel_cal = st.select_slider(
    "Nível do calendário", options=cal_niveis, value="Dia da semana"
)
trilha(cal_niveis, nivel_cal)
calendario = rollup_calendario(nivel_cal)
st.caption(f"{len(calendario.dados)} grupos neste nível.")
serie_nivel(calendario.dados, f"Atraso médio · {nivel_cal}")

st.divider()

st.subheader("Pontualidade - Regiões")

nomes = ["Todas as regiões"] + regioes()
regiao = st.selectbox("Região", nomes)
regiao_filtro = None if regiao == "Todas as regiões" else regiao

if regiao_filtro is None:
    st.markdown("**Município** → região")
    cidade = rollup_geo("Região")
    serie_nivel(
        cidade.dados, "Atraso médio por região — escolha uma região para descer"
    )
    mapa = drill_mapa(None)
else:
    setores = drill_setores(regiao_filtro)
    rotulos = ["Todos os setores"] + [
        f"{row.membro}  ·  {row.capturas:.0f} capturas"
        for row in setores.dados.itertuples(index=False)
    ]
    escolhido = st.selectbox("Setor censitário", rotulos)
    if escolhido == "Todos os setores":
        st.markdown(f"**Município** → **{regiao}** → setor")
        st.caption("20 setores com maior atraso e pelo menos 30 capturas.")
        barras_horizontais(setores.dados, f"Setores de {regiao}")
    else:
        indice = rotulos.index(escolhido) - 1
        setor_sk = int(setores.dados.iloc[indice]["setor_sk"])
        nome_setor = str(setores.dados.iloc[indice]["membro"])
        st.markdown(f"**Município** → **{regiao}** → **{nome_setor}** → hora")
        horas = drill_horas(setor_sk)
        serie_nivel(horas.dados, f"Atraso médio por hora · {nome_setor}")
    mapa = drill_mapa(regiao_filtro)

pontos = mapa.dados.dropna(subset=["latitude_centroide", "longitude_centroide"]).copy()
if pontos.empty:
    st.info("Sem centroides para o mapa deste nível.")
else:

    def cor(valor: float) -> list[int]:
        t = min(max(float(valor), 0.0), 10.0) / 10.0
        return [
            int(46 + t * (231 - 46)),
            int(204 + t * (76 - 204)),
            int(113 + t * (60 - 113)),
            210,
        ]

    pontos["cor"] = pontos["atraso_medio_min"].map(cor)
    pontos["raio"] = 90 + (
        40 * (pontos["capturas"] / pontos["capturas"].max()).clip(upper=1)
    )
    camada = pdk.Layer(
        "ScatterplotLayer",
        data=pontos,
        get_position=["longitude_centroide", "latitude_centroide"],
        get_fill_color="cor",
        get_radius="raio",
        pickable=True,
    )
    deck = pdk.Deck(
        layers=[camada],
        initial_view_state=pdk.ViewState(
            latitude=-22.0175, longitude=-47.8908, zoom=11
        ),
        map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
        tooltip=True
    )
    st.pydeck_chart(deck, width="stretch")
    st.caption("Cada ponto representa o centroide de um setor.")
