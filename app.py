"""The CouncilLens app. Run it with: streamlit run app.py"""

import sys
from datetime import date

import streamlit as st

from modules.search import SearchIndex

ALL = "All"


@st.cache_resource(show_spinner="Opening the minutes...")
def open_index():
    return SearchIndex()


def format_date(iso_date):
    """Turn 2022-06-22 into 22 June 2022."""
    day = date.fromisoformat(iso_date)
    return f"{day.day} {day:%B %Y}"


def show_result(record):
    with st.container(border=True):
        # Council text is shown as plain text, so any symbols in it are not read as formatting.
        st.text(record["item_title"])
        st.caption(
            f"{record['council']} {record['committee']}, {format_date(record['meeting_date'])}"
        )
        with st.expander("Read the minutes"):
            st.text(record["minutes_text"] or "The council published no minutes for this item.")
            if record["decision_text"] and record["decision_text"] not in record["minutes_text"]:
                st.caption("Decision")
                st.text(record["decision_text"])
        st.link_button("Open the council's page", record["source_url"])


st.set_page_config(page_title="CouncilLens", page_icon="🏛", layout="centered")
st.title("CouncilLens")
st.caption("Search council meeting minutes")

try:
    index = open_index()
except FileNotFoundError:
    st.warning("The minutes have not been set up yet. Run `python -m modules.rebuild` first.")
    st.stop()
except Exception as error:
    print(f"ERROR: {error}", file=sys.stderr)
    st.error("Could not open the minutes. Please try again later.")
    st.stop()

committees = index.committees()
earliest, latest = (date.fromisoformat(day) for day in index.date_range())

question = st.text_input("What are you looking for?", placeholder="Plans for new council homes")

council_column, committee_column = st.columns(2)
council = council_column.selectbox("Council", [ALL] + sorted({name for name, _ in committees}))
committee = committee_column.selectbox(
    "Committee",
    [ALL] + sorted({name for owner, name in committees if council in (ALL, owner)}),
)
from_column, to_column = st.columns(2)
date_from = from_column.date_input("From", earliest, earliest, latest, format="DD/MM/YYYY")
date_to = to_column.date_input("To", latest, earliest, latest, format="DD/MM/YYYY")

if date_from > date_to:
    st.warning("The first date is after the second. Please change one of them.")
elif question.strip():
    try:
        results = index.search(
            question,
            council=None if council == ALL else council,
            committee=None if committee == ALL else committee,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
        )
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        st.error("The search did not work. Please try again.")
        st.stop()

    if results:
        st.write("Closest matches first. A match may not answer your question.")
    else:
        st.info("Nothing was found.")
    for record in results:
        show_result(record)

st.caption("Always check the council's own page before relying on anything here.")
