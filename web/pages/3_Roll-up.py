import streamlit as st

from services.cube import connect, kpis, rollup_calendario, rollup_geo, rollup_relogio
from services.ui import pagina, serie_nivel, sql, trilha
from utils.format import fmt_num

con, _ = connect()
pagina("Roll-up")

cubo = kpis(con).dados.iloc[0]
st.metric("Atraso médio do cubo inteiro", fmt_num(cubo["atraso_medio"], "{:.2f} min"))

geo_niveis = ["Setor censitário", "Região", "Município"]
relogio_niveis = ["15 minutos", "Hora", "Período do dia"]
cal_niveis = ["Dia", "Dia da semana", "Tipo de dia"]

esquerda, direita = st.columns(2)
with esquerda:
    st.subheader("Geografia")
    st.caption("dim_setor_censitario → dim_regiao_cidade → município")
    nivel_geo = st.select_slider("Nível geográfico", options=geo_niveis, value="Região")
    trilha(geo_niveis, nivel_geo)
    geo = rollup_geo(con, nivel_geo)
    if nivel_geo == "Setor censitário":
        st.caption(
            "Grão fino limitado aos 20 setores com maior atraso e pelo menos 30 capturas. "
            "Região e município agregam todas as capturas, não só esses 20."
        )
    else:
        st.caption(f"{len(geo.dados)} grupos neste nível.")
    serie_nivel(geo.dados, f"Atraso médio · {nivel_geo}")
    sql(geo)

with direita:
    st.subheader("Relógio")
    st.caption("dim_hora_minuto: bucket de 15 min → hora → período do dia")
    nivel_hora = st.select_slider("Nível do dia", options=relogio_niveis, value="Hora")
    trilha(relogio_niveis, nivel_hora)
    relogio = rollup_relogio(con, nivel_hora)
    st.caption(f"{len(relogio.dados)} grupos neste nível.")
    serie_nivel(relogio.dados, f"Atraso médio · {nivel_hora}")
    sql(relogio)

st.subheader("Calendário")
st.caption("dim_dia_mes_ano: dia → dia da semana → tipo de dia")
nivel_cal = st.select_slider("Nível do calendário", options=cal_niveis, value="Dia da semana")
trilha(cal_niveis, nivel_cal)
calendario = rollup_calendario(con, nivel_cal)
st.caption(f"{len(calendario.dados)} grupos neste nível.")
serie_nivel(calendario.dados, f"Atraso médio · {nivel_cal}")
sql(calendario)
