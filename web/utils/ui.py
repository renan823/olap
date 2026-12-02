import pandas as pd
import streamlit as st


def empty_data(df: pd.DataFrame) -> bool:
    if df.empty:
        st.warning("Não há capturas para esta vista.")
        return True
    return False
