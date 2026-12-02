import streamlit as st
from components.delay_attrs import DelayByAttributes
from components.delay_global import DelayGlobalComponent
from components.delay_region import DelayByRegionComponent
from services.ui import pagina

pagina("Pontualidade de veículos")

tab1, tab2, tab3 = st.tabs(
    ["Pontualidade geral", "Pontualidade por região", "Pontualidade por dimensão"]
)

with tab1:
    DelayGlobalComponent.render()

with tab2:
    DelayByRegionComponent.render()

with tab3:
    DelayByAttributes.render()
