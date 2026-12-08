import pandas as pd
df = pd.read_excel("GymMate HK Central Gym List.xlsx", sheet_name="Central")
df_machine = pd.read_excel("GymMate HK Central Gym List.xlsx", sheet_name="Machines")
df
gyms = df.rename(columns={"Real monthly cost, 12-month plan (HK$)": "price"})
machines = df_machine

import streamlit as st

st.set_page_config(page_title="GymMate HK", layout="wide")
st.title("GymMate HK")

tab1, tab2, tab3 = st.tabs(["Find a gym", "Learn a machine", "Check my form"])

with tab1:
    st.write("Find a gym goes here")

with tab2:
    st.write("Learn a machine goes here")

with tab3:
    st.write("Check my form goes here")

