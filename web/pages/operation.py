import streamlit as st
from components.operation_aderence import OperationAderenceComponent
from components.operation_conformity import OperationConformityComponent
from components.operation_ranking import OperationRankingComponent
from services.queries.cube import Subcubo, coluna_rota, opcoes, periodo_disponivel
from services.ui import pagina

pagina("Operação")

cobertura = periodo_disponivel()
tipos = opcoes("d.tipo_dia")
regioes = opcoes("r.nome_regiao")
periodos = opcoes("h.periodo_dia")
rota_col = coluna_rota()
rotas = opcoes(rota_col) if rota_col else []

with st.container(border=True):
    c_data, c1, c2, c3 = st.columns([1.2, 1, 1, 1])
    periodo = c_data.date_input(
        "Período",
        value=cobertura,
        min_value=cobertura[0],
        max_value=cobertura[1],
    )
    tipos_sel = c1.multiselect("Tipo de dia", tipos, placeholder="Todos")
    regioes_sel = c2.multiselect("Região", regioes, placeholder="Todas")
    periodos_sel = c3.multiselect("Período do dia", periodos, placeholder="Todos")
    rotas_sel = st.multiselect("Rota", rotas, placeholder="Todas") if rotas else []

if not isinstance(periodo, tuple) or len(periodo) != 2:
    st.info("Escolha o início e o fim do período.")
    st.stop()

sub = Subcubo(
    inicio=periodo[0],
    fim=periodo[1],
    tipos_dia=tuple(tipos_sel),
    regioes=tuple(regioes_sel),
    periodos=tuple(periodos_sel),
    rotas=tuple(rotas_sel),
)

tab_aderencia, tab_ranking, tab_conformidade = st.tabs(
    ["TVO", "Ranking de Criticidade", "Conformidade Contratual"]
)

with tab_aderencia:
    OperationAderenceComponent.render(sub)

with tab_ranking:
    OperationRankingComponent.render(sub)

with tab_conformidade:
    OperationConformityComponent.render(sub)
