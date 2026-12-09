"""
GymMate HK
==========
Reads everything from the Excel file. Written to be read top to bottom.
"""

import pandas as pd
import streamlit as st


EXCEL_FILE = "GymMate HK Central Gym List.xlsx"

MTR_COLUMN = "Nearest MTR"


# ---------------------------------------------------------------------------
# 2. READ THE EXCEL
# ---------------------------------------------------------------------------

@st.cache_data
def load_data():
    gyms = pd.read_excel(EXCEL_FILE, sheet_name="Central")
    machines = pd.read_excel(EXCEL_FILE, sheet_name="Machines")

    # throw away any completely blank rows
    gyms = gyms.dropna(how="all")
    machines = machines.dropna(how="all")

    # Make one label that means the same thing in both sheets, so we can look
    # up a gym's machines later. This works because Chain and Branch are now
    # in both sheets.
    gyms["gym"] = gyms["Chain"].str.strip() + " — " + gyms["Branch"].str.strip()
    machines["gym"] = (machines["Chain"].str.strip() + " — "
                       + machines["Branch"].str.strip())

    # "Smith machine (angled)" becomes "Smith machine".
    # Everything before the bracket is the machine; the bracket is just that
    # branch's own wording. Without this, the three Smith machines look like
    # three different machines.
    machines["clean"] = machines["Machine"].str.split("(").str[0].str.strip()

    return gyms, machines


gyms, machines = load_data()


def machines_at(gym_name):
    """The list of machines recorded at one gym."""
    rows = machines[machines["gym"] == gym_name]
    return list(rows["clean"])


# ---------------------------------------------------------------------------
# 3. THE PAGE
# ---------------------------------------------------------------------------

st.set_page_config(page_title="GymMate HK", page_icon="💪", layout="wide")
st.title("💪 GymMate HK")

tab1, tab2, tab3 = st.tabs(
    ["Find a gym", "Learn a machine", "Check my form"])

st.info(
    "Privacy notice: Your question will be sent to DeepSeek. "
    "Please keep it about gyms and equipment. "
    "Leave out names, phone numbers, email addresses, "
    "ID numbers, payment details and medical records."
)


# ---------------------------------------------------------------------------
# TAB 1 — Find a gym
# ---------------------------------------------------------------------------
with tab1:

    # --- ask the three questions ---

    station_list = sorted(gyms[MTR_COLUMN].dropna().unique())
    station = st.selectbox("Nearest MTR station", ["Any"] + station_list)

    subscription_period_list = ['1 month', '12 months'] 
    subscription_period = st.selectbox ("Subscription Period", subscription_period_list)

    if subscription_period == '1 month':
        price_column = "1-month plan (HK$)"
    else:
        price_column = "Real monthly cost, 12 months (HK$)"

    lowest_price = int(gyms[price_column].min())
    highest_price = int(gyms[price_column].max())
    budget = st.slider("Budget (HK$ per month)",
                       lowest_price, highest_price,
                       (lowest_price, highest_price), step=10)
    min_budget = budget[0]
    max_budget = budget[1]

    machine_list = sorted(machines["clean"].unique())
    wanted = st.multiselect("Machines you need", machine_list)

    # --- look at every gym, one at a time, and decide whether to keep it ---

    kept = []

    for row_number in range(len(gyms)):
        gym = gyms.iloc[row_number]

        price = gym[PRICE_COLUMN]
        gym_station = gym[MTR_COLUMN]

        # skip this gym if it is at the wrong station
        if station != "Any" and gym_station != station:
            continue

        # skip this gym if it is outside the budget
        if price < min_budget or price > max_budget:
            continue

        # count how many of the wanted machines this gym has
        machines_here = machines_at(gym["gym"])
        found = 0
        for machine in wanted:
            if machine in machines_here:
                found = found + 1

        # the station cell is empty for one gym, so say so rather than show NaN
        if pd.isna(gym_station):
            gym_station = "not recorded"

        kept.append({
            "Gym": gym["gym"],
            "HK$/month": round(price),
            "MTR": gym_station,
            "Your machines": found,
            "Machines here": len(machines_here),
        })

    results = pd.DataFrame(kept)

    # --- put the best first ---

    if len(results) > 0:
        if len(wanted) > 0:
            results = results.sort_values("Your machines", ascending=False)
        else:
            results = results.sort_values("HK$/month")

    # --- show them ---

    st.subheader(str(len(results)) + " gyms")

    if len(results) == 0:
        st.warning("Nothing matches. Try a wider budget, or 'Any' station.")
    else:
        st.dataframe(results, use_container_width=True, hide_index=True)

        if len(wanted) > 0:
            st.caption("'Your machines' = how many of the "
                       + str(len(wanted)) + " you picked are at that gym.")

    st.caption("Prices are unverified fieldwork figures.")


# ---------------------------------------------------------------------------
# TAB 2 — Learn a machine
# ---------------------------------------------------------------------------
with tab2:

    gym_choice = st.selectbox("Which gym are you at?", list(gyms["gym"]))

    rows_here = machines[machines["gym"] == gym_choice]
    machine_choice = st.selectbox("Which machine?", list(rows_here["Machine"]))

    # the one row describing that machine at that gym
    chosen = rows_here[rows_here["Machine"] == machine_choice].iloc[0]

    st.divider()

    st.subheader(machine_choice)
    st.write("**Brand:**", chosen["Brand"])
    st.write("**Model:**", chosen["Model / line"])
    st.write("**Works:**", chosen["Main muscles"])

    # a YouTube search link. Spaces are not allowed in a web address, so they
    # become + signs.
    search_words = str(chosen["Brand"]) + " " + machine_choice + " how to use"
    youtube_link = ("https://www.youtube.com/results?search_query="
                    + search_words.replace(" ", "+"))

    st.link_button("Watch a demo on YouTube", youtube_link)

    # which other gyms have the same machine
    same_machine = machines[machines["clean"] == chosen["clean"]]
    other_gyms = sorted(same_machine["gym"].unique())

    st.write("**Also at " + str(len(other_gyms)) + " of "
             + str(len(gyms)) + " gyms:**")
    for name in other_gyms:
        st.write("• " + name)

    st.caption("General fitness guidance, not medical advice.")


# ---------------------------------------------------------------------------
# TAB 3 — Check my form
# ---------------------------------------------------------------------------
with tab3:
    st.info("Coming next: upload a side-on squat video, measure the knee "
            "angle in each frame, chart it, and give feedback.")
