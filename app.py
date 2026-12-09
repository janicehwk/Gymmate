"""
GymMate HK
==========
Tab 1  Find a gym      — free, no data collected
Tab 2  Learn a machine — what's at your branch, plus coaching
Tab 3  My workout plan — subscriber feature, built only from that branch's machines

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
PRICE_1_MONTH = "1-month plan (HK$)"
PRICE_12_MONTH = "Real monthly cost, 12 months (HK$)"

# Gemini, through the OpenAI library. If you get "model not found", copy the
# current flash model name from Google AI Studio and paste it here.
GEMINI_MODEL = "gemini-flash-latest"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

TAB_NAMES = ["Find a gym", "Learn a machine", "My workout plan"]

# Which playbook lesson belongs to which machine.
LESSON_BY_MACHINE = {
    "Smith machine": "smith_squat",
}

# Which body part each machine trains. Move this into a "Body part" column in
# the Machines sheet when you have a minute — then this dictionary can go.
BODY_PART = {
    "Leg press": "Legs",
    "Leg extension": "Legs",
    "Lying leg curl": "Legs",
    "Squat machine": "Legs",
    "Hip abductor": "Legs",
    "Chest press": "Chest",
    "Lat pulldown": "Back",
    "Row": "Back",
    "Lower back": "Back",
    "Lateral raise": "Shoulders",
    "Shoulder press": "Shoulders",
    "Smith machine": "Full body",
}

# Sets and reps for each goal. Nothing here depends on the user's body.
GOALS = {
    "Build muscle": {"sets": 3, "reps": "8-12", "rest": "60-90 sec"},
    "Lose fat": {"sets": 3, "reps": "12-15", "rest": "45-60 sec"},
    "Get stronger": {"sets": 4, "reps": "4-6", "rest": "2-3 min"},
    "General fitness": {"sets": 2, "reps": "10-12", "rest": "60-90 sec"},
}

# How many exercises fit in a session.
EXERCISES_BY_LENGTH = {30: 3, 45: 4, 60: 5, 75: 6}

MEDICAL_NOTICE = """
**GymMate does not ask about your health and cannot take it into account.**

Check with a doctor, physiotherapist or qualified trainer before starting a new
programme if any of these apply to you:

- a heart condition, chest pain, or you have been told to limit your activity
- dizziness or loss of consciousness
- a bone, joint or muscle problem that exercise could make worse
- pregnancy or recent childbirth
- medication that affects your blood pressure or heart rate
- any injury you are still recovering from

**Please don't type these details into the app** — we don't collect health
information and can't advise on it.

Stop exercising and get medical advice if you feel chest pain, dizziness, or
any sharp or sudden pain.
"""

PRIVACY_NOTICE = """
**What we collect:** your chosen branch, training goal, experience level,
sessions per week, session length and the body parts you pick. Held for this
browser session only and deleted when you close the tab.

**What we never collect:** your name, contact details, HKID, payment details,
photographs, height, weight, age, or any health or medical information.

**Why:** solely to build a plan from equipment verified at your branch. Not
shared with anyone. No account, no tracking.

**Your rights:** everything we hold is shown on screen. Change it by editing the
form, or clear it with the Delete my data button.

For adults. This is general fitness information, not medical advice.
"""

SHORT_DISCLAIMER = ("General fitness information, not medical advice. Stop and "
                    "seek advice if anything causes pain or dizziness.")


# ---------------------------------------------------------------------------
# 2. READ THE EXCEL
# ---------------------------------------------------------------------------

@st.cache_data
def load_data():
    gyms = pd.read_excel(EXCEL_FILE, sheet_name="Central")
    machines = pd.read_excel(EXCEL_FILE, sheet_name="Machines")
    fees = pd.read_excel(EXCEL_FILE, sheet_name="Fees")

    gyms = gyms.dropna(how="all")
    machines = machines.dropna(how="all")
    fees = fees.dropna(how="all")

    # One label that means the same thing in both sheets.
    gyms["gym"] = gyms["Chain"].str.strip() + " — " + gyms["Branch"].str.strip()
    machines["gym"] = (machines["Chain"].str.strip() + " — "
                       + machines["Branch"].str.strip())

    # "Smith machine (angled)" becomes "Smith machine".
    machines["clean"] = machines["Machine"].str.split("(").str[0].str.strip()

    # Fees has one row per CHAIN, Central one row per BRANCH. Join on Chain so
    # every branch picks up its chain's two prices.
    gyms = gyms.merge(fees[["Chain", PRICE_1_MONTH, PRICE_12_MONTH]],
                      on="Chain", how="left")

    # One price is blank, one is text. to_numeric empties anything unreadable.
    gyms[PRICE_1_MONTH] = pd.to_numeric(gyms[PRICE_1_MONTH], errors="coerce")
    gyms[PRICE_12_MONTH] = pd.to_numeric(gyms[PRICE_12_MONTH], errors="coerce")

    return gyms, machines


@st.cache_data
def load_playbook():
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
    try:
        return st.secrets["GEMINI_API_KEY"]
    except Exception:
        return ""


def ask_gemini(instructions, question, passage):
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


def delete_my_data():
    """Clear everything the session holds about this user."""
    for key in ["chosen_gym", "subscribed", "plan", "gym_picker"]:
        if key in st.session_state:
            del st.session_state[key]


# ---------------------------------------------------------------------------
# 3. THE PAGE
# ---------------------------------------------------------------------------

st.set_page_config(page_title="GymMate HK", page_icon="💪", layout="wide")
st.title("💪 GymMate HK")

# A button inside a tab can ask to switch tabs. We apply that request HERE,
# before the tabs are built — Streamlit will not let a widget's state be
# changed after the widget exists.
jump_to = st.session_state.pop("jump_to", None)
if jump_to in TAB_NAMES:
    st.session_state["active_tab"] = jump_to

try:
    # Newer Streamlit: a key lets us control which tab is open.
    tab1, tab2, tab3 = st.tabs(TAB_NAMES, key="active_tab", on_change="rerun")
    CAN_JUMP = True
except TypeError:
    # Older Streamlit: tabs still work, they just cannot be switched by code.
    tab1, tab2, tab3 = st.tabs(TAB_NAMES)
    CAN_JUMP = False


# ---------------------------------------------------------------------------
# TAB 1 — Find a gym
# ---------------------------------------------------------------------------
with tab1:

    station_list = sorted(gyms[MTR_COLUMN].dropna().unique())
    picked_station = st.selectbox("Nearest MTR station", ["Any"] + station_list)

    period = st.selectbox("Subscription period", ["12 months", "1 month"])

    if period == "1 month":
        price_column = PRICE_1_MONTH
    else:
        price_column = PRICE_12_MONTH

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

        # wrong station
        if picked_station != "Any" and gym_station != picked_station:
            continue

        # no price for this period — remember it, then skip
        if pd.isna(gym_price):
            outofscope.append(gym["gym"])
            continue

        # outside the budget
        if gym_price < min_budget or gym_price > max_budget:
            continue

        # count how many of the wanted machines this gym has
        machines_here = machines_at(gym["gym"])
        found = 0
        for machine in wanted:
            if machine in machines_here:
                found = found + 1

        if pd.isna(gym_station):
            gym_station = "not recorded"

        inscope.append({
            "Gym": gym["gym"],
            "HK$/month": round(gym_price),
            "MTR": gym_station,
            "Your machines": found,
        })

    results = pd.DataFrame(inscope)

    if len(results) > 0:
        if len(wanted) > 0:
            results = results.sort_values("Your machines", ascending=False)
        else:
            results = results.sort_values("HK$/month")

    st.subheader(str(len(results)) + " gyms")

    if len(results) == 0:
        st.warning("Nothing matches. Try a wider budget, or 'Any' station.")
    else:
        st.dataframe(results, use_container_width=True, hide_index=True)

        if len(wanted) > 0:
            st.caption("'Your machines' = how many of the "
                       + str(len(wanted)) + " you picked are at that gym.")

        # --- carry the choice to Tab 2 -------------------------------------
        chosen = st.selectbox("Choose a gym to learn its machines",
                              list(results["Gym"]), index=None,
                              key="gym_picker")

        if chosen is not None and st.session_state.get("chosen_gym") != chosen:
            st.session_state["chosen_gym"] = chosen
            st.session_state["jump_to"] = "Learn a machine"
            st.rerun()

        if chosen is not None and not CAN_JUMP:
            st.success("Saved. Open the 'Learn a machine' tab above.")

    if len(outofscope) > 0:
        st.info("No " + period + " price listed for: " + ", ".join(outofscope)
                + ". Check the Fees sheet.")

    st.caption("Free to use, nothing collected. Prices are per chain, not per "
               "branch, and are unverified fieldwork figures.")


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

        row = rows_here[rows_here["Machine"] == machine_choice].iloc[0]

        st.divider()
        st.subheader(machine_choice)
        st.write("**Brand:**", row["Brand"])
        st.write("**Model:**", row["Model / line"])
        st.write("**Works:**", row["Main muscles"])

        # Spaces are not allowed in a web address, so they become + signs.
        search_words = str(row["Brand"]) + " " + machine_choice + " how to use"
        youtube_link = ("https://www.youtube.com/results?search_query="
                        + search_words.replace(" ", "+"))
        st.link_button("Watch a demo on YouTube", youtube_link)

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

            # One passage. With a single lesson there is nothing to search
            # through, so we hand it all over and tell the model to use
            # nothing else.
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

        # --- the paid tier --------------------------------------------------
        st.divider()

        if st.session_state.get("subscribed"):
            st.success("Subscribed. Your plan builder is in "
                       "'My workout plan'.")
        else:
            st.subheader("Want a plan built around this gym?")
            st.write("GymMate Plus builds a workout from the machines actually "
                     "recorded at your branch — so nothing in it is missing "
                     "when you get there.")
            st.caption("Demo only. No payment is taken and no card details are "
                       "requested anywhere in this prototype.")

            if st.button("Subscribe for workout planning", type="primary"):
                st.session_state["subscribed"] = True
                st.session_state["jump_to"] = "My workout plan"
                st.rerun()

        st.caption(SHORT_DISCLAIMER)


# ---------------------------------------------------------------------------
# TAB 3 — My workout plan  (subscriber)
# ---------------------------------------------------------------------------
with tab3:

    chosen_gym = st.session_state.get("chosen_gym")

    if not st.session_state.get("subscribed"):
        st.info("This is a GymMate Plus feature. Subscribe at the bottom of "
                "'Learn a machine'.")

    elif chosen_gym is None:
        st.info("Pick a gym in 'Find a gym' first.")

    else:
        st.caption("Gym: " + chosen_gym)

        with st.expander("Before you start — please read", expanded=False):
            st.markdown(MEDICAL_NOTICE)

        with st.expander("What this form collects"):
            st.markdown(PRIVACY_NOTICE)

        here = machines_at(chosen_gym)

        # which body parts this branch can actually train
        parts_here = []
        for name in here:
            part = BODY_PART.get(name, "Other")
            if part not in parts_here:
                parts_here.append(part)
        parts_here = sorted(parts_here)

        # --- the form ------------------------------------------------------
        column1, column2 = st.columns(2)

        with column1:
            goal = st.selectbox("Your goal", list(GOALS.keys()))
            level = st.selectbox("Experience",
                                 ["Beginner", "Some experience", "Experienced"])

        with column2:
            days = st.slider("Sessions per week", 2, 5, 3)
            minutes = st.selectbox("Minutes per session",
                                   sorted(EXERCISES_BY_LENGTH.keys()), index=2)

        focus = st.multiselect("Body parts to focus on (leave empty for all)",
                               parts_here)

        if st.button("Build my plan", type="primary"):
            st.session_state["plan"] = {
                "goal": goal, "level": level, "days": days,
                "minutes": minutes, "focus": focus,
            }

        # --- the plan -------------------------------------------------------
        plan = st.session_state.get("plan")

        if plan is not None:
            st.divider()

            # the machines we are allowed to use: this branch's, narrowed to
            # the chosen body parts
            usable = []
            for name in here:
                part = BODY_PART.get(name, "Other")
                if len(plan["focus"]) == 0 or part in plan["focus"] \
                        or part == "Full body":
                    if name not in usable:
                        usable.append(name)

            if len(usable) == 0:
                st.warning("No machines at this branch match those body parts.")

            else:
                per_session = EXERCISES_BY_LENGTH[plan["minutes"]]
                if per_session > len(usable):
                    per_session = len(usable)

                prescription = GOALS[plan["goal"]]

                # beginners get fewer sets
                sets = prescription["sets"]
                if plan["level"] == "Beginner" and sets > 2:
                    sets = sets - 1

                st.subheader("Your week")

                top1, top2, top3 = st.columns(3)
                top1.metric("Exercises available at this branch", "100%")
                top2.metric("Sessions", plan["days"])
                top3.metric("Machines used", len(usable))
                st.caption("Every exercise below uses a machine recorded at "
                           "this branch. That is the point of the app — a "
                           "general chatbot cannot promise it.")

                # spread the machines across the sessions, rotating through
                next_machine = 0
                for day in range(plan["days"]):
                    picks = []
                    for slot in range(per_session):
                        picks.append(usable[next_machine % len(usable)])
                        next_machine = next_machine + 1

                    rows = []
                    for name in picks:
                        rows.append({
                            "Machine": name,
                            "Trains": BODY_PART.get(name, "Other"),
                            "Sets": sets,
                            "Reps": prescription["reps"],
                            "Rest": prescription["rest"],
                        })

                    st.write("**Session " + str(day + 1) + "**")
                    st.dataframe(pd.DataFrame(rows),
                                 use_container_width=True, hide_index=True)

                missing = []
                for part in plan["focus"]:
                    if part not in parts_here:
                        missing.append(part)
                if len(missing) > 0:
                    st.warning("This branch has no machines for: "
                               + ", ".join(missing))

                st.caption("Pick a weight you can control for every set. When "
                           "all sets reach the top of the rep range with good "
                           "technique, add the smallest increase available.")
                st.caption(SHORT_DISCLAIMER)

        st.divider()
        if st.button("Delete my data"):
            delete_my_data()
            st.success("Deleted. Nothing about you is held any more.")
            st.rerun()
