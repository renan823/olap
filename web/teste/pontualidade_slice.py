import streamlit as st
from components.delay_attrs import DelayByAttributes
from services.ui import pagina

pagina("Pontualidade — Slice (C3)")
DelayByAttributes.render()
