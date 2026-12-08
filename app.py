"""
GymMate HK
==========
Find a gym in Central, learn the machines, check your squat form.

To run locally:   streamlit run app.py
To deploy:        push app.py + requirements.txt + the Excel file to GitHub,
                  then point Streamlit Cloud at app.py

Everything you are likely to want to change sits in the SETTINGS section at the
top. The rest is plain pandas and Streamlit, top to bottom.
"""

import math
import os
import tempfile
import urllib.parse

import pandas as pd
import streamlit as st

# Tab 3 needs two extra libraries. If they are missing the app still runs —
# Tab 3 just explains what to install instead of crashing the whole page.
try:
    import cv2
    import mediapipe as mp
    # Importing is not enough: some builds of mediapipe (especially on newer
    # Python versions) ship without the `solutions` API that Tab 3 uses.
    POSE_READY = hasattr(mp, "solutions") and hasattr(mp.solutions, "pose")
except ImportError:
    POSE_READY = False


# ===========================================================================
# SETTINGS — edit these, not the code below
# ===========================================================================

EXCEL_FILE = "GymMate HK Central Gym List.xlsx"

# The two sheets spell branch names differently, so each one gets mapped to a
# short id. Add a line here whenever you add a branch.
CENTRAL_SHEET_IDS = {
    "24/7 Fitness Central Third Branch (New World Tower 1)": "247-central",
    "Anytime Fitness Central (HK-0011)": "anytime-central",
    "ONYX by GO24 Central (Central Building)": "onyx-central",
    "Snap Fitness Central (New World Tower 2)": "snap-central",
    "Pure Fitness ifc mall": "pure-ifc",
}

MACHINES_SHEET_IDS = {
    "24/7 Fitness Central Third Branch": "247-central",
    "Anytime Fitness Central": "anytime-central",
    "ONYX by GO24 Central": "onyx-central",
    "Snap Fitness Central": "snap-central",
    "Pure Fitness ifc mall": "pure-ifc",
}

# Short names for dropdowns.
GYM_NAMES = {
    "247-central": "24/7 Fitness — Central",
    "anytime-central": "Anytime Fitness — Central",
    "onyx-central": "ONYX by GO24 — Central",
    "snap-central": "Snap Fitness — Central",
    "pure-ifc": "Pure Fitness — ifc mall",
}

# Different spellings of the same machine. Anything not listed is left alone.
CLEAN_NAMES = {
    "Smith machine (angled)": "Smith machine",
    "Smith machine (vertical)": "Smith machine",
    "Lying leg curl": "Leg curl",
    "Squat machine": "Hack squat",
    "Row": "Seated row",
}

# APPROXIMATE positions, taken from the building in each address.
# Confirm these on your gym visits.
LOCATIONS = {
    "247-central": (22.2816, 114.1565, "Central"),
    "anytime-central": (None, None, None),      # address not confirmed yet
    "onyx-central": (22.2822, 114.1570, "Central"),
    "snap-central": (22.2814, 114.1567, "Central"),
    "pure-ifc": (22.2850, 114.1590, "Hong Kong"),
}

MTR_STATIONS = {
    "Central": (22.2819, 114.1582),
    "Hong Kong": (22.2851, 114.1588),
    "Admiralty": (22.2797, 114.1646),
}

# General setup cues per machine. These are coaching tips, not medical advice.
TIPS = {
    "Leg press": [
        "Set the seat so your knees start at about a right angle.",
        "Push through the middle of your foot, heels flat.",
        "Stop just short of locking your knees out hard.",
    ],
    "Leg extension": [
        "Line your knee up with the machine's pivot point.",
        "Pause for a second at the top.",
        "Lower slowly instead of letting the stack drop.",
    ],
    "Leg curl": [
        "Pad sits just above your heels.",
        "Keep your hips down on the seat.",
        "Full range, no bouncing at the bottom.",
    ],
    "Hack squat": [
        "Back flat against the pad the whole time.",
        "Feet shoulder-width, mid-platform.",
        "Control the way down, drive up through the whole foot.",
    ],
    "Hip abductor": [
        "Sit tall, don't lean back to get more range.",
        "Push the knees out, pause, return slowly.",
    ],
    "Chest press": [
        "Set the seat so the handles are at mid-chest.",
        "Keep your shoulder blades back against the pad.",
        "Stop just before your arms lock straight.",
    ],
    "Lat pulldown": [
        "Set the thigh pad so you stay seated under load.",
        "Pull the bar to your upper chest, elbows down.",
        "Never pull behind your neck.",
    ],
    "Smith machine": [
        "Set the safety stops below your depth BEFORE loading the bar.",
        "The bar path is fixed, so move your feet to fit it.",
        "Re-hook the bar at the top before stepping away.",
    ],
    "Lateral raise": [
        "Light weight — this one is not meant to be heavy.",
        "Lead with your elbows, stop at shoulder height.",
        "Lower under control.",
    ],
    "Lower back": [
        "Set the pad at your hips, not your waist.",
        "Move slowly and stop level with your body.",
        "No bouncing or swinging at the bottom.",
    ],
    "Seated row": [
        "Start with your arms straight and shoulders relaxed forward.",
        "Pull to your waist, squeeze the shoulder blades.",
        "Keep your torso still — don't rock.",
    ],
    "Shoulder press": [
        "Handles start around ear height.",
        "Keep your ribs down rather than arching your back.",
        "Stop just short of locking out.",
    ],
}

# Tab 3 squat thresholds, in degrees at the knee.
# These are the team's chosen reference points for a general fitness squat.
# Have a qualified coach review them before you present this.
SQUAT_DEPTH_PARALLEL = 100      # knee angle at the bottom: below this = at least parallel
SQUAT_DEPTH_SHALLOW = 120       # above this = clearly too shallow
SQUAT_LOCKOUT = 160             # knee angle at the top: below this = never standing fully up


# ===========================================================================
# LOADING THE DATA
# ===========================================================================

@st.cache_data
def load_data():
    """Read both sheets once and tidy them up."""
    gyms = pd.read_excel(EXCEL_FILE, sheet_name="Central")
    machines = pd.read_excel(EXCEL_FILE, sheet_name="Machines")

    # shorter column name for the price
    gyms = gyms.rename(
        columns={"Real monthly cost, 12-month plan (HK$)": "price"})

    # drop any completely empty rows the spreadsheet may carry
    gyms = gyms.dropna(how="all")
    machines = machines.dropna(how="all")

    # --- give every row a branch_id ---
    # If you have added a branch_id column in Excel, that wins. Otherwise we
    # build it from the dictionaries at the top.
    if "branch_id" not in gyms.columns:
        gyms["branch_id"] = [
            CENTRAL_SHEET_IDS.get(f"{chain} {branch}".strip(), "")
            for chain, branch in zip(gyms["Chain"], gyms["Branch"])
        ]
    if "branch_id" not in machines.columns:
        machines["branch_id"] = [
            MACHINES_SHEET_IDS.get(str(b).strip(), "")
            for b in machines["Branch"]
        ]

    # --- tidy machine names ---
    if "Clean name" in machines.columns:
        machines["clean"] = machines["Clean name"]
    else:
        machines["clean"] = machines["Machine"].replace(CLEAN_NAMES)

    # --- friendly name, position, station ---
    gyms["name"] = [GYM_NAMES.get(b, b) for b in gyms["branch_id"]]
    gyms["lat"] = [LOCATIONS.get(b, (None, None, None))[0] for b in gyms["branch_id"]]
    gyms["lon"] = [LOCATIONS.get(b, (None, None, None))[1] for b in gyms["branch_id"]]
    gyms["station"] = [LOCATIONS.get(b, (None, None, None))[2] for b in gyms["branch_id"]]

    return gyms, machines


def walk_minutes(gym_lat, gym_lon, station):
    """Rough walking time from a station. Returns None if we can't tell.

    Straight-line distance converted at about 4.5 km/h. It is an estimate, and
    the app says so — replace it with minutes recorded on your visits.
    """
    if gym_lat is None or pd.isna(gym_lat) or station not in MTR_STATIONS:
        return None

    station_lat, station_lon = MTR_STATIONS[station]

    # 1 degree of latitude is about 111 km; longitude shrinks near the equator
    # but at Hong Kong's latitude 1 degree is roughly 103 km. Good enough for
    # distances of a few hundred metres.
    dy = (gym_lat - station_lat) * 111
    dx = (gym_lon - station_lon) * 103
    km = (dx ** 2 + dy ** 2) ** 0.5

    return max(1, round(km / 0.075))


def machines_at(machines, branch_id):
    """The machine rows recorded at one branch."""
    return machines[machines["branch_id"] == branch_id]


def youtube_search_url(terms):
    """A YouTube search link for a machine — the link-out approach."""
    return "https://www.youtube.com/results?search_query=" + urllib.parse.quote(terms)


# ===========================================================================
# TAB 3 HELPERS — measuring a squat
# ===========================================================================

def joint_angle(a, b, c):
    """The angle at point b, made by the lines b->a and b->c, in degrees.

    For a squat we pass hip, knee, ankle. Standing straight gives close to
    180 degrees; a deep squat gives something near 70-90.
    """
    ax, ay = a[0] - b[0], a[1] - b[1]
    cx, cy = c[0] - b[0], c[1] - b[1]
    dot = ax * cx + ay * cy
    size = math.hypot(ax, ay) * math.hypot(cx, cy)
    if size == 0:
        return 0.0
    # clamp to [-1, 1] so tiny rounding errors can't crash acos
    return math.degrees(math.acos(max(-1.0, min(1.0, dot / size))))


def analyse_squat(uploaded_file, every_n_frames=3):
    """Read the video and return one knee angle per sampled frame.

    The file is written to a temporary location because OpenCV opens a path,
    not memory — and it is deleted straight afterwards, which is the privacy
    promise made on the tab.
    """
    temp_path = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4").name
    with open(temp_path, "wb") as f:
        f.write(uploaded_file.getbuffer())

    angles = []
    try:
        pose = mp.solutions.pose.Pose(min_detection_confidence=0.5)
        landmark = mp.solutions.pose.PoseLandmark
        capture = cv2.VideoCapture(temp_path)

        frame_number = 0
        while True:
            found_frame, frame = capture.read()
            if not found_frame:
                break

            frame_number += 1
            # every frame would be slow and tells us nothing extra
            if frame_number % every_n_frames != 0:
                continue

            # MediaPipe wants RGB, OpenCV gives BGR
            result = pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if not result.pose_landmarks:
                continue

            points = result.pose_landmarks.landmark

            # Use whichever side the camera can see better
            left = (points[landmark.LEFT_HIP], points[landmark.LEFT_KNEE],
                    points[landmark.LEFT_ANKLE])
            right = (points[landmark.RIGHT_HIP], points[landmark.RIGHT_KNEE],
                     points[landmark.RIGHT_ANKLE])

            hip, knee, ankle = max(
                [left, right],
                key=lambda side: min(p.visibility for p in side))

            # if even the better side is unclear, skip this frame rather than
            # record a number we don't trust
            if min(hip.visibility, knee.visibility, ankle.visibility) < 0.5:
                continue

            angles.append(joint_angle((hip.x, hip.y), (knee.x, knee.y),
                                      (ankle.x, ankle.y)))

        capture.release()
        pose.close()
    finally:
        os.remove(temp_path)      # delete immediately, whatever happened

    return angles


def squat_feedback(deepest, tallest):
    """Turn two numbers into coaching tips, using the thresholds above."""
    notes = []

    if deepest > SQUAT_DEPTH_SHALLOW:
        notes.append(
            f"Your deepest point is {deepest:.0f}°, which is well short of "
            f"parallel. Try sitting back and down further, and drop the weight "
            f"if you are using any.")
    elif deepest > SQUAT_DEPTH_PARALLEL:
        notes.append(
            f"You reach {deepest:.0f}° — close to parallel but not quite. "
            f"A little more depth would get you there.")
    else:
        notes.append(f"Good depth: {deepest:.0f}° at the bottom, at or below "
                     f"parallel.")

    if tallest < SQUAT_LOCKOUT:
        notes.append(
            f"You only straighten to {tallest:.0f}° at the top. Stand all the "
            f"way up between reps so each one starts from the same place.")
    else:
        notes.append("You are standing up fully between reps.")

    notes.append("A side-on 2D video can measure depth well, but it cannot "
                 "see whether your knees travel inwards. Ask a trainer to "
                 "watch you from the front for that.")
    return notes


# ===========================================================================
# THE PAGE
# ===========================================================================

st.set_page_config(page_title="GymMate HK", page_icon="💪", layout="wide")

st.title("💪 GymMate HK")
st.caption("Find a gym in Central · learn the machines · check your form")

gyms, machines = load_data()

tab1, tab2, tab3 = st.tabs(
    ["🔍 Find a gym", "🏋️ Learn a machine", "🎥 Check my form"])


# ---------------------------------------------------------------------------
# TAB 1 — Find a gym
# ---------------------------------------------------------------------------
with tab1:

    col1, col2, col3 = st.columns(3)

    with col1:
        station = st.selectbox("MTR station", list(MTR_STATIONS.keys()))

    with col2:
        budget = st.slider("Budget (HK$ per month)",
                           300, 1200, (400, 800), step=50)

    with col3:
        machine_list = sorted(machines["clean"].unique())
        machines_wanted = st.multiselect("Machines you need", machine_list)

    strict = st.checkbox("Only show gyms with ALL my machines", value=False)

    # --- filter by price ---
    low, high = budget
    results = gyms[(gyms["price"] >= low) & (gyms["price"] <= high)].copy()

    # --- count machine matches ---
    match_counts = []
    for branch_id in results["branch_id"]:
        here = set(machines_at(machines, branch_id)["clean"])
        match_counts.append(len(here & set(machines_wanted)))
    results["match"] = match_counts

    if strict and machines_wanted:
        results = results[results["match"] == len(machines_wanted)]

    # --- walking time ---
    results["walk"] = [
        walk_minutes(lat, lon, station)
        for lat, lon in zip(results["lat"], results["lon"])
    ]

    # --- sort ---
    sort_by = st.radio("Sort by", ["Distance", "Price", "Machine match"],
                       horizontal=True)

    if sort_by == "Distance":
        # 999 keeps "position unknown" at the bottom instead of pretending
        results = results.sort_values("walk", key=lambda s: s.fillna(999))
    elif sort_by == "Price":
        results = results.sort_values("price")
    else:
        results = results.sort_values("match", ascending=False)

    # --- show the table ---
    st.subheader(f"{len(results)} gyms")

    if len(results) == 0:
        st.warning("No gym matches. Widen the budget, or untick "
                   "'ALL my machines'.")
    else:
        table = pd.DataFrame({
            "Gym": results["name"],
            "HK$/month": [f"{p:.0f}" if pd.notna(p) else "—"
                          for p in results["price"]],
            "Walk": [f"{m} min" if m else "unknown" for m in results["walk"]],
            "Machines": [
                f"{m} of {len(machines_wanted)}" if machines_wanted
                else len(machines_at(machines, b))
                for m, b in zip(results["match"], results["branch_id"])
            ],
            "Hours": results["Hours"].astype(str).str[:30],
        })
        st.dataframe(table, use_container_width=True, hide_index=True)

        # --- the map ---
        points = results[["lat", "lon"]].dropna()
        if len(points) > 0:
            st.map(points, zoom=15)

        missing = results[results["lat"].isna()]["name"].tolist()
        if missing:
            st.caption("Not on the map, no confirmed address yet: "
                       + ", ".join(missing))

    st.caption("Prices are unverified fieldwork data. Walking times are "
               "straight-line estimates, not measured routes.")


# ---------------------------------------------------------------------------
# TAB 2 — Learn a machine
# ---------------------------------------------------------------------------
with tab2:

    col1, col2 = st.columns(2)

    with col1:
        gym_choice = st.selectbox(
            "Which gym are you at?",
            gyms["branch_id"].tolist(),
            format_func=lambda b: GYM_NAMES.get(b, b),
        )

    here = machines_at(machines, gym_choice)

    if len(here) == 0:
        st.warning("No machines recorded at this gym yet.")
        st.stop()

    with col2:
        machine_choice = st.selectbox(
            "Which machine?",
            here["Machine"].tolist(),
        )

    # the row for the chosen machine
    row = here[here["Machine"] == machine_choice].iloc[0]
    clean_name = row["clean"]

    st.divider()

    left, right = st.columns([2, 1])

    with left:
        st.subheader(str(row["Machine"]))
        if str(row.get("Brand", "")) not in ("", "nan"):
            st.write(f"**Brand:** {row['Brand']}")
        if str(row.get("Model / line", "")) not in ("", "nan"):
            st.write(f"**Model:** {row['Model / line']}")
        if str(row.get("Main muscles", "")) not in ("", "nan"):
            st.write(f"**Works:** {row['Main muscles']}")

        st.markdown("**How to use it**")
        for tip in TIPS.get(clean_name, ["Ask a staff member to show you the setup."]):
            st.write("• " + tip)

    with right:
        search = f"{row.get('Brand', '')} {machine_choice} how to use".strip()
        st.link_button("▶️ Watch a demo on YouTube",
                       youtube_search_url(search),
                       use_container_width=True)
        st.caption("Opens a YouTube search in a new tab.")

        other = sorted(set(machines[machines["clean"] == clean_name]["branch_id"]))
        st.write(f"**Also at {len(other)} of {len(gyms)} gyms**")
        for b in other:
            st.write("• " + GYM_NAMES.get(b, b))

    st.caption("General fitness guidance, not medical advice. Stop if "
               "anything hurts and ask a trainer.")


# ---------------------------------------------------------------------------
# TAB 3 — Check my form
# ---------------------------------------------------------------------------
with tab3:

    st.subheader("Squat form check")
    st.write("Upload a short video of yourself doing bodyweight squats, "
             "filmed **from the side**, whole body in frame.")

    st.info("Your video is processed and then deleted. It is never saved, "
            "never shown to anyone, and never sent to an AI service — only "
            "the measured angles are used.", icon="🔒")

    if not POSE_READY:
        st.warning(
            "Pose detection is not available here. Put these in your "
            "`requirements.txt` and redeploy:\n\n"
            "```\nmediapipe==0.10.*\nopencv-python-headless\n```\n\n"
            "The `0.10.*` pin matters — it is the version range that includes "
            "the pose API this tab uses. If the install fails, set the Python "
            "version to 3.11 or 3.12 in Streamlit Cloud's advanced settings.",
            icon="⚠️")
        st.stop()

    video = st.file_uploader("Your squat video", type=["mp4", "mov", "avi"])

    if video is not None:
        try:
            with st.spinner("Measuring your knee angle frame by frame..."):
                angles = analyse_squat(video)
        except Exception as problem:
            st.error(f"Could not read that video ({type(problem).__name__}). "
                     f"Try a shorter .mp4 filmed on your phone.")
            angles = []

        if not angles:
            st.error("Couldn't see your body clearly. Film from the side, "
                     "with your whole body in frame and good lighting.")
        else:
            deepest = min(angles)
            tallest = max(angles)

            col1, col2 = st.columns(2)
            col1.metric("Deepest knee angle", f"{deepest:.0f}°")
            col2.metric("Standing knee angle", f"{tallest:.0f}°")

            st.line_chart(pd.DataFrame({"Knee angle (degrees)": angles}))
            st.caption("Each point is one frame. The dips are your squats.")

            st.subheader("Feedback")
            for note in squat_feedback(deepest, tallest):
                st.write("• " + note)

            st.caption("General fitness guidance, not medical advice. A "
                       "2D video cannot judge everything about your technique.")
