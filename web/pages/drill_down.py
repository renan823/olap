import pydeck as pdk
import streamlit as st
from services.queries.cube import (
    drill_horas,
    drill_mapa,
    drill_setores,
    regioes,
    rollup_geo,
)
from services.ui import barras_horizontais, pagina, serie_nivel, sql

pagina("Drill-down")

nomes = ["Todas as regiões"] + regioes()
regiao = st.selectbox("Região", nomes)
regiao_filtro = None if regiao == "Todas as regiões" else regiao

if regiao_filtro is None:
    st.markdown("**Município** → região")
    cidade = rollup_geo("Região")
    serie_nivel(
        cidade.dados, "Atraso médio por região — escolha uma região para descer"
    )
    sql(cidade)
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
        sql(setores)
    else:
        indice = rotulos.index(escolhido) - 1
        setor_sk = int(setores.dados.iloc[indice]["setor_sk"])
        nome_setor = str(setores.dados.iloc[indice]["membro"])
        st.markdown(f"**Município** → **{regiao}** → **{nome_setor}** → hora")
        horas = drill_horas(setor_sk)
        serie_nivel(horas.dados, f"Atraso médio por hora · {nome_setor}")
        sql(horas)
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
        tooltip={
            "html": "<b>{nome}</b><br/>{nome_regiao}<br/>Atraso médio: {atraso_medio_min} min<br/>{capturas} capturas",
        },
    )
    st.pydeck_chart(deck, width="stretch")
    st.caption("Cada ponto representa o centroide de um setor.")
