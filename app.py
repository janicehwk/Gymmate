"""
GymMate HK
==========
Reads everything from the Excel file. Written to be read top to bottom.
"""

import json
import os

import pandas as pd
import streamlit as st
from openai import OpenAI


# ---------------------------------------------------------------------------
# 1. THE ONLY THINGS WRITTEN IN THE CODE
# ---------------------------------------------------------------------------

EXCEL_FILE = "GymMate HK Central Gym List.xlsx"
PLAYBOOK_FILE = "playbook_demo.json"

MTR_COLUMN = "Nearest MTR"

# The two prices live in the Fees sheet, one row per chain.
PRICE_1_MONTH = "1-month plan (HK$)"
PRICE_12_MONTH = "Real monthly cost, 12 months (HK$)"

# Gemini, through the OpenAI library. If you get "model not found", copy the
# current flash model name from Google AI Studio and paste it here.
GEMINI_MODEL = "gemini-flash-latest"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

# Which playbook lesson belongs to which machine.
LESSON_BY_MACHINE = {
    "Smith machine": "smith_squat",
}


# ---------------------------------------------------------------------------
# 2. READ THE EXCEL
# ---------------------------------------------------------------------------

@st.cache_data
def load_data():
    gyms = pd.read_excel(EXCEL_FILE, sheet_name="Central")
    machines = pd.read_excel(EXCEL_FILE, sheet_name="Machines")
    fees = pd.read_excel(EXCEL_FILE, sheet_name="Fees")

    # throw away any completely blank rows
    gyms = gyms.dropna(how="all")
    machines = machines.dropna(how="all")
    fees = fees.dropna(how="all")

    # Make one label that means the same thing in both sheets, so we can look
    # up a gym's machines later.
    gyms["gym"] = gyms["Chain"].str.strip() + " — " + gyms["Branch"].str.strip()
    machines["gym"] = (machines["Chain"].str.strip() + " — "
                       + machines["Branch"].str.strip())

    # "Smith machine (angled)" becomes "Smith machine".
    machines["clean"] = machines["Machine"].str.split("(").str[0].str.strip()

    # Fees has one row per CHAIN, Central has one row per BRANCH. Joining on
    # Chain gives every branch its chain's two prices.
    wanted_columns = ["Chain", PRICE_1_MONTH, PRICE_12_MONTH]
    gyms = gyms.merge(fees[wanted_columns], on="Chain", how="left")

    # One price is blank and one is written as text ("2,200 to 2,500").
    # to_numeric turns anything unreadable into an empty value.
    gyms[PRICE_1_MONTH] = pd.to_numeric(gyms[PRICE_1_MONTH], errors="coerce")
    gyms[PRICE_12_MONTH] = pd.to_numeric(gyms[PRICE_12_MONTH], errors="coerce")

    return gyms, machines


@st.cache_data
def load_playbook():
    """The coaching content. Returns an empty one if the file is missing."""
    if not os.path.isfile(PLAYBOOK_FILE):
        return {}
    with open(PLAYBOOK_FILE, encoding="utf-8") as file:
        return json.load(file)


gyms, machines = load_data()
playbook = load_playbook()


def machines_at(gym_name):
    """The list of machines recorded at one gym."""
    rows = machines[machines["gym"] == gym_name]
    return list(rows["clean"])


def get_api_key():
    """The Gemini key, or an empty string if it has not been set."""
    try:
        return st.secrets["GEMINI_API_KEY"]
    except Exception:
        return ""


def ask_gemini(instructions, question, passage):
    """Ask Gemini to answer using only the passage we give it."""
    client = OpenAI(api_key=get_api_key(), base_url=GEMINI_URL)
    reply = client.chat.completions.create(
        model=GEMINI_MODEL,
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user",
             "content": "Question: " + question + "\n\nPassage:\n" + passage},
        ],
    )
    return reply.choices[0].message.content


# ---------------------------------------------------------------------------
# 3. THE PAGE
# ---------------------------------------------------------------------------

st.set_page_config(page_title="GymMate HK", page_icon="💪", layout="wide")
st.title("💪 GymMate HK")

tab1, tab2, tab3 = st.tabs(
    ["Find a gym", "Learn a machine", "Check my form"])


# ---------------------------------------------------------------------------
# TAB 1 — Find a gym
# ---------------------------------------------------------------------------
with tab1:

    # --- ask the questions ---

    station_list = sorted(gyms[MTR_COLUMN].dropna().unique())
    picked_station = st.selectbox("Nearest MTR station", ["Any"] + station_list)

    period = st.selectbox("Subscription period", ["12 months", "1 month"])

    # the dropdown decides which column the rest of the tab uses
    if period == "1 month":
        price_column = PRICE_1_MONTH
    else:
        price_column = PRICE_12_MONTH

    # build the slider from the prices we can actually read
    usable_prices = gyms[price_column].dropna()
    lowest_price = int(usable_prices.min())
    highest_price = int(usable_prices.max())

    budget = st.slider("Budget (HK$ per month)",
                       lowest_price, highest_price,
                       (lowest_price, highest_price), step=10)
    min_budget = budget[0]
    max_budget = budget[1]

    machine_list = sorted(machines["clean"].unique())
    wanted = st.multiselect("Machines you need", machine_list)

    # --- look at every gym, one at a time, and decide whether to keep it ---

    inscope = []        # gyms that passed every check
    outofscope = []     # gyms with no price for this period

    for row_number in range(len(gyms)):
        gym = gyms.iloc[row_number]

        gym_price = gym[price_column]
        gym_station = gym[MTR_COLUMN]

        # skip this gym if it is at the wrong station
        if picked_station != "Any" and gym_station != picked_station:
            continue

        # skip this gym if we have no usable price for this period, but
        # remember it so we can say so underneath
        if pd.isna(gym_price):
            outofscope.append(gym["gym"])
            continue

        # skip this gym if it is outside the budget
        if gym_price < min_budget or gym_price > max_budget:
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

        inscope.append({
            "Gym": gym["gym"],
            "HK$/month": round(gym_price),
            "MTR": gym_station,
            "Your machines": found,
        })

    results = pd.DataFrame(inscope)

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

        # --- carry the choice over to Tab 2 ---
        # session_state is the box that survives when the user switches tabs.
        chosen = st.selectbox("Choose a gym to learn its machines",
                              list(results["Gym"]), index=None)
        if chosen is not None:
            st.session_state["chosen_gym"] = chosen

    if len(outofscope) > 0:
        st.info("No " + period + " price listed for: " + ", ".join(outofscope)
                + ". Check the Fees sheet.")

    st.caption("Prices are per chain, not per branch. Unverified fieldwork "
               "figures.")


# ---------------------------------------------------------------------------
# TAB 2 — Learn a machine
# ---------------------------------------------------------------------------
with tab2:

    chosen_gym = st.session_state.get("chosen_gym")

    if chosen_gym is None:
        st.info("Pick a gym at the bottom of 'Find a gym' first.")

    else:
        st.caption("Gym: " + chosen_gym)

        rows_here = machines[machines["gym"] == chosen_gym]
        machine_choice = st.selectbox("Which machine?",
                                      list(rows_here["Machine"]))

        # the one row describing that machine at that gym
        row = rows_here[rows_here["Machine"] == machine_choice].iloc[0]

        st.divider()

        st.subheader(machine_choice)
        st.write("**Brand:**", row["Brand"])
        st.write("**Model:**", row["Model / line"])
        st.write("**Works:**", row["Main muscles"])

        # a YouTube search link. Spaces are not allowed in a web address, so
        # they become + signs.
        search_words = str(row["Brand"]) + " " + machine_choice + " how to use"
        youtube_link = ("https://www.youtube.com/results?search_query="
                        + search_words.replace(" ", "+"))
        st.link_button("Watch a demo on YouTube", youtube_link)

        # which other gyms have the same machine
        same_machine = machines[machines["clean"] == row["clean"]]
        other_gyms = sorted(same_machine["gym"].unique())
        st.write("**Also at " + str(len(other_gyms)) + " of "
                 + str(len(gyms)) + " gyms:**")
        for name in other_gyms:
            st.write("• " + name)

        # --- the coaching lesson -------------------------------------------
        st.divider()

        lesson_name = LESSON_BY_MACHINE.get(row["clean"])
        lesson = playbook.get(lesson_name)

        if lesson is None:
            st.info("No coaching lesson written for this machine yet.")

        else:
            st.subheader("Coaching")
            st.write("**How to film yourself:** " + lesson["film"])
            for check in lesson["checks"]:
                st.write("**" + check["name"] + ":** " + check["cue"])

            # Build one passage. With a single lesson there is nothing to
            # search through, so we hand the whole thing to the model and tell
            # it to use nothing else.
            passage = "Source: Draft Founder Playbook / " + lesson_name + "\n"
            passage = passage + "Filming: " + lesson["film"] + "\n"
            for check in lesson["checks"]:
                passage = passage + check["name"] + ": " + check["cue"] + "\n"

            st.divider()
            st.write("**Ask about this machine**")
            st.caption("Your question is sent to Google Gemini. Keep it about "
                       "training. Do not include your name, phone number, "
                       "email, ID number or any medical detail.")

            question = st.text_input("What would you like to know?")

            if question:
                if get_api_key() == "":
                    st.warning("No API key set, so the answer service is off.")
                else:
                    instructions = (
                        "Answer in English using only the supplied passage. "
                        "Cite the draft playbook. If the passage does not "
                        "answer the question, say what is missing. "
                        "Do not give medical advice. "
                        "If the question contains personal information, ask "
                        "the user to remove it and stop there."
                    )
                    try:
                        with st.spinner("Asking..."):
                            answer = ask_gemini(instructions, question, passage)
                        st.write(answer)
                        with st.expander("View the playbook passage used"):
                            st.text(passage)
                    except Exception as problem:
                        st.error("The answer service failed: "
                                 + type(problem).__name__
                                 + ". Check the model name and the API key.")

        st.caption("General fitness guidance, not medical advice.")


# ---------------------------------------------------------------------------
# TAB 3 — Check my form
# ---------------------------------------------------------------------------
with tab3:
    st.info("Coming next: upload a side-on squat video, measure whether your "
            "hips get below your knees, and compare it to the playbook.")
