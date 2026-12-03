import streamlit as st
from components.delay_region import DelayByRegionComponent
from services.ui import pagina

pagina("Pontualidade — Drill-down por Setor")
DelayByRegionComponent.render()
