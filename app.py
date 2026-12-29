"""The CouncilLens app. Run it with: streamlit run app.py"""

import sys
from datetime import date

import streamlit as st

from modules import answers
from modules.search import SearchIndex

ALL = "All"
ASK = "Ask a question"
READ = "Read a whole meeting"
CHECK = "Always check the council's own page before relying on anything here."


@st.cache_resource(show_spinner="Opening the minutes...")
def open_index():
    return SearchIndex()


def format_date(iso_date):
    """Turn 2022-06-22 into 22 June 2022."""
    day = date.fromisoformat(iso_date)
    return f"{day.day} {day:%B %Y}"


def describe_meeting(record):
    return f"{record['council']} {record['committee']}, {format_date(record['meeting_date'])}"


def show_minutes(record):
    st.text(record["minutes_text"] or "The council published no minutes for this item.")
    if record["decision_text"] and record["decision_text"] not in record["minutes_text"]:
        st.caption("Decision")
        st.text(record["decision_text"])


# Text from councils and from the AI model is shown with st.text, as plain text, so any
# symbols in it are not read as formatting or links.


def show_result(record):
    with st.container(border=True):
        st.text(record["item_title"])
        st.caption(describe_meeting(record))
        with st.expander("Read the minutes"):
            show_minutes(record)
        st.link_button("Open the council's page", record["source_url"])


def show_claim(claim):
    """Show a checked claim. Everything but the claim and quote comes from the record."""
    with st.container(border=True):
        st.text(claim.text)
        st.caption("Source")
        st.text(claim.record["item_title"])
        st.caption(describe_meeting(claim.record))
        with st.expander("Words from the minutes"):
            st.text(f"“{claim.quote}”")
        st.link_button("Open the council's page", claim.record["source_url"])


def show_answer(answer):
    st.subheader("Answer")
    if answer.claims:
        for claim in answer.claims:
            show_claim(claim)
        if answer.removed:
            count = len(answer.removed)
            st.info(
                f"{count} {'point was' if count == 1 else 'points were'} left out because "
                f"{'it' if count == 1 else 'they'} could not be checked against the minutes."
            )
    elif answer.removed:
        st.info("The AI model gave an answer, but it could not be checked against the minutes, "
                "so it is not shown.")
    else:
        st.info("The minutes found by this search don't answer the question. There may be "
                "others that do. The closest items are listed below.")


def show_summary(summary):
    st.subheader("Summary")
    total = len(summary.claims) + len(summary.missing)
    st.write(f"{len(summary.claims)} of {total} agenda items are summarised.")
    for claim in summary.claims:
        show_claim(claim)
    if summary.missing:
        st.warning("These items have no summary that could be checked. Read their minutes instead.")
        for record in summary.missing:
            show_result(record)


def ask_model(label, request, work):
    """Offer a button that asks the AI model, and return its reply once there is one.

    Streamlit runs this file again after every click. The button stops that from sending,
    and paying for, a request nobody asked for. The last reply is kept with the request it
    belongs to, so it disappears when the question or a filter changes.
    """
    if not answers.has_key():
        st.info("Written answers are switched off because no key has been set up. "
                "The README explains how to add one.")
        return None
    st.caption("This sends the minutes shown, and any question you typed, to OpenAI, "
               "which runs the AI model.")
    if st.button(label, type="primary"):
        st.session_state.pop("reply", None)
        try:
            with st.spinner("Reading the minutes..."):
                st.session_state["reply"] = (request, work(answers.Model()))
        except answers.AnswerError as error:
            print(f"ERROR: {error} ({error.__cause__!r})", file=sys.stderr)
            st.error(str(error))
    asked, reply = st.session_state.get("reply", (None, None))
    return reply if asked == request else None


def ask_page(index, council, committee):
    earliest, latest = (date.fromisoformat(day) for day in index.date_range())
    from_column, to_column = st.columns(2)
    date_from = from_column.date_input("From", earliest, earliest, latest, format="DD/MM/YYYY")
    date_to = to_column.date_input("To", latest, earliest, latest, format="DD/MM/YYYY")
    question = st.text_input(
        "What do you want to know?",
        placeholder="What was decided about new council homes?",
        max_chars=500,
    )

    if date_from > date_to:
        st.warning("The first date is after the second. Please change one of them.")
        return
    if not question.strip():
        return
    try:
        results = index.search(
            question,
            council=council,
            committee=committee,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
        )
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        st.error("The search did not work. Please try again.")
        return
    if not results:
        st.info("Nothing was found.")
        return

    answer = ask_model(
        "Write an answer",
        (question, council, committee, date_from, date_to),
        lambda model: answers.answer_question(question, results, model),
    )
    if answer:
        show_answer(answer)
    st.subheader("Closest minutes")
    st.write("Closest matches first. A match may not answer your question.")
    for record in results:
        show_result(record)


def read_page(index, council, committee):
    meeting = st.selectbox(
        "Meeting", index.meetings(council, committee), format_func=describe_meeting
    )
    key = (meeting["council"], meeting["committee"], meeting["meeting_id"])
    records = index.meeting_items(*key)
    st.write(f"This meeting has {len(records)} agenda items with published minutes.")
    st.caption("Items the council published without minutes, such as private ones, are not listed.")

    summary = ask_model(
        "Summarise this meeting", key, lambda model: answers.summarise_meeting(records, model)
    )
    if summary:
        show_summary(summary)
    else:
        for record in records:
            show_result(record)


st.set_page_config(page_title="CouncilLens", page_icon="🏛", layout="centered")
st.title("CouncilLens")
st.caption("Ask questions about council meeting minutes")

try:
    index = open_index()
except FileNotFoundError:
    st.warning("The minutes have not been set up yet. Run `python -m modules.rebuild` first.")
    st.stop()
except Exception as error:
    print(f"ERROR: {error}", file=sys.stderr)
    st.error("Could not open the minutes. Please try again later.")
    st.stop()

# The index only holds councils whose minutes have been collected.
committees = index.committees()
page = st.radio("What would you like to do?", [ASK, READ], horizontal=True)
council_column, committee_column = st.columns(2)
council = council_column.selectbox("Council", [ALL] + sorted({name for name, _ in committees}))
committee = committee_column.selectbox(
    "Committee",
    [ALL] + sorted({name for owner, name in committees if council in (ALL, owner)}),
)
show_page = ask_page if page == ASK else read_page
show_page(index, None if council == ALL else council, None if committee == ALL else committee)

st.caption(CHECK)
