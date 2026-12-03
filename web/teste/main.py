import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st

pg = st.navigation({
    "Painel": [
        st.Page("../pages/index.py", title="Home", icon=":material/directions_bus:"),
        st.Page("../pages/operation.py", title="Operação", icon=":material/bus_alert:"),
    ],
    "Pontualidade": [
        st.Page("pontualidade_rollup.py", title="Roll-up", icon=":material/stacked_bar_chart:"),
        st.Page("pontualidade_slice.py", title="Slice (C3)", icon=":material/cut:"),
        st.Page("../pages/dice.py", title="Dice (C3)", icon=":material/casino:"),
        st.Page("../pages/pivot.py", title="Pivot (C4)", icon=":material/rotate_90_degrees_ccw:"),
        st.Page("pontualidade_drilldown.py", title="Drill-down — Setor Censitário", icon=":material/location_on:"),
    ],
    "Oferta de Serviço": [
        st.Page("oferta_drilldown.py", title="Drill-down (C1)", icon=":material/expand_more:"),
        st.Page("oferta_vs_pontualidade.py", title="vs. Pontualidade (C5)", icon=":material/compare_arrows:"),
    ],
    "Cobertura de Frota": [
        st.Page("cobertura_drilldown.py", title="Drill-down (C2)", icon=":material/map:"),
        st.Page("cobertura_mapa.py", title="Mapa animado", icon=":material/animation:"),
    ],
    "Clima": [
        st.Page("../pages/climate.py", title="Clima", icon=":material/water_drop:"),
    ],
})

pg.run()
