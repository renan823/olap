import streamlit as st

pg = st.navigation([
    st.Page("pages/index.py", title="Home", icon=":material/directions_bus:"),
    st.Page("pages/operation.py", title="Operação", icon=":material/bus_alert:"),
    st.Page("pages/maps.py", title="Mapas interativos", icon=":material/map:"),
    st.Page("pages/slice.py", title="Slice", icon=":material/segment:"),
    st.Page("pages/dice.py", title="Dice", icon=":material/casino:"),
    st.Page("pages/drill_down.py", title="Drill down", icon=":material/south:"),
    st.Page("pages/roll_up.py", title="Roll up", icon=":material/north:"),
    st.Page("pages/pivot.py", title="Pivot", icon=":material/rotate_90_degrees_ccw:"),
    st.Page("pages/climate.py", title="Clima", icon=":material/water_drop:"),
])

pg.run()