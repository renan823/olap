import streamlit as st

pg = st.navigation(
    {
        "Painel": [
            st.Page("pages/index.py", title="Home", icon=":material/directions_bus:"),
            st.Page(
                "pages/operation.py", title="Operação", icon=":material/bus_alert:"
            ),
        ],
        "Pontualidade": [
            st.Page("pages/delay.py", title="Pontualidade", icon=":material/schedule:")
        ],
        "Oferta de Serviço": [
            st.Page(
                "pages/offerings.py",
                title="Oferta",
                icon=":material/calendar_month:",
            ),
            st.Page(
                "pages/offerings_punctuality.py",
                title="Oferta vs. Pontualidade",
                icon=":material/compare_arrows:",
            ),
        ],
        "Cobertura da frota": [
            st.Page(
                "pages/coverage.py", title="Cobertura da frota", icon=":material/map:"
            )
        ],
        "Clima": [
            st.Page("pages/climate.py", title="Clima", icon=":material/water_drop:")
        ],
    }
)

pg.run()
