import streamlit as st

from services.cube import connect, drill_across_chuva, kpis
from services.ui import barras_faixa, pagina, sql
from utils.format import fmt_num

con, _ = connect()
pagina("Mobilidade Urbana em São Carlos")

cubo = kpis(con)
linha = cubo.dados.iloc[0]

coluna1, coluna2 = st.columns(2)
coluna1.metric("Capturas de posição", fmt_num(linha["capturas"]))
coluna2.metric("Veículos", fmt_num(linha["veiculos"]))
coluna1.metric("Atraso médio", fmt_num(linha["atraso_medio"], "{:.2f} min"))
coluna2.metric("No horário", fmt_num(linha["pct_horario"], "{:.1f}%"))

cruzamento = drill_across_chuva(con)
if cruzamento is None or cruzamento.dados.empty:
    st.info("Não há interseção entre posição e clima neste warehouse.")
else:
    barras_faixa(cruzamento.dados, "Atraso médio por intensidade de chuva no mesmo bucket e região")
    sql(cruzamento)
