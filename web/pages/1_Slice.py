import streamlit as st

from services.cube import SLICE_DIMENSOES, connect, membros, slice_membros, slice_por_hora, slice_resumo
from services.ui import barras_membros, linhas_fatia, pagina, sql
from utils.format import fmt_num

con, _ = connect()
pagina("Slice")

dimensao = st.selectbox("Dimensão fatiada", list(SLICE_DIMENSOES))
opcoes = membros(con, dimensao)
if not opcoes:
    st.warning(f"A dimensão {dimensao} não tem membros.")
    st.stop()
membro = st.selectbox("Membro", opcoes, index=min(0, len(opcoes) - 1))

resumo = slice_resumo(con, dimensao, membro)
hora = slice_por_hora(con, dimensao, membro)
barras = slice_membros(con, dimensao)
linha = resumo.dados.iloc[0]

a, b, c, d = st.columns(4)
a.metric("Capturas na fatia", fmt_num(linha["capturas_fatia"]))
b.metric("Capturas fora da fatia", fmt_num(linha["capturas_resto"]))
c.metric("Atraso na fatia", fmt_num(linha["atraso_fatia"], "{:.2f} min"))
d.metric("Atraso no restante", fmt_num(linha["atraso_resto"], "{:.2f} min"))
st.caption(f"Restrição única: {dimensao} = {membro}. Nenhuma outra dimensão foi filtrada.")

linhas_fatia(hora.dados, membro)
barras_membros(barras.dados, membro, f"Membros de {dimensao} — a fatia está em destaque")

sql(resumo)
sql(hora)
