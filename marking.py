"""The marking sheet. Run it with: streamlit run marking.py.

It shows one claim at a time beside the council's own words. Each mark is saved as soon as it is
made, in the file that the judge command reads, so marking can stop and carry on another day.
It never shows a judge's verdict, and it stops taking marks once there is one. It sends nothing
anywhere and costs nothing.
"""

import logging
import statistics
import time
from collections.abc import Mapping

import streamlit as st

from modules.records import Record
from modules.search import describe_meeting, item_text
from scoring import claims, judge
from scoring.budget import LIMIT_DOLLARS, read_spending
from scoring.results import Entry, write_json

INTRODUCTION = (
    "An AI model wrote these claims about council minutes. Some have been changed on purpose to "
    "be wrong. Mark each one by comparing it with the council's own words."
)
RULES = """
- **Yes**: the agenda item supports every part of the claim.
- **No**: any part of the claim is wrong, or is not in the agenda item.
- **Not sure**: only if the minutes can fairly be read either way.

Check what was decided, who did it, and every name, figure, date and amount. Use only this agenda
item, and nothing else you know. Different words with the same meaning are fine. A claim does not
have to mention everything in the item.
"""
BUTTONS = {judge.YES: "Yes", judge.NO: "No", judge.NOT_SURE: "Not sure"}
ENOUGH_TO_TIME = 5
# Seconds. The second press of a double click lands on the next claim, before it can be read.
TOO_QUICK = 1.0
ITEM_HEIGHT = 300  # pixels, so that the item and the buttons fit on one screen

logger = logging.getLogger("councillens")


def first_unmarked(names: list[str], marks: Mapping[str, str], start: int = 0) -> int:
    """Return the place of the next claim with no mark, or the number of claims if none is left."""
    places = [*range(start, len(names)), *range(start)]
    return next((place for place in places if names[place] not in marks), len(names))


def save_mark(name: str, mark: str, names: list[str]) -> None:
    """Save one mark, note how long it took, and move to the next claim with no mark.

    The page may have been open since before the judge started, so that is checked here too.
    """
    if claims.judge_started():
        return
    seconds = time.monotonic() - st.session_state.shown_at
    if seconds < TOO_QUICK:
        st.toast("That was too quick after the last claim, so it was not marked. Press it again.")
        return
    marks = claims.read_marks()
    if name not in marks:
        st.session_state.seconds.append(seconds)
    marks[name] = mark
    write_json(claims.CLAIM_MARKS_FILE, marks)
    move_to(first_unmarked(names, marks, names.index(name)))


def move_to(place: int) -> None:
    """Show another claim, and start timing it."""
    st.session_state.place = place
    st.session_state.shown_at = time.monotonic()


def show_progress(done: int, total: int) -> None:
    """Show how much is marked and, after a few claims, about how long the rest will take."""
    st.progress(done / total, f"{done} of {total} marked. Every mark is saved as you make it.")
    seconds = st.session_state.seconds
    if len(seconds) >= ENOUGH_TO_TIME and done < total:
        # The middle time is used, so that a break does not count as slow marking.
        minutes = round(statistics.median(seconds) * (total - done) / 60)
        st.caption(f"Time left at your pace so far: about {max(minutes, 1)} min.")


# Text from councils and from the AI model is shown with st.text, as plain text, so any
# symbols in it are not read as formatting or links.


def show_claim(name: str, entry: Entry, record: Record, names: list[str], mark: str | None) -> None:
    """Show one claim, then the whole agenda item, and then a button for each mark.

    The closest words come after the item. They were picked to support the claim, so reading them
    first would pull towards "yes".
    """
    text = item_text(record)
    st.subheader(f"Claim {names.index(name) + 1} of {len(names)}")
    with st.container(border=True):
        st.text(entry["claim"])
    st.caption(f"The whole agenda item, {len(text.split()):,} words. Scroll to read all of it.")
    with st.container(border=True, height=ITEM_HEIGHT, key=f"item {name}"):
        st.text(f"{record['item_title']}\n{describe_meeting(record)}")
        st.text(text)
    st.caption("The closest words from that item. The whole item has to support the claim.")
    st.text(f"“{entry['passage']}”")
    # After a mark, the browser stays at the buttons, so the next claim is shown here as well.
    st.write("Does the agenda item support this claim?")
    with st.container(border=True):
        st.text(entry["claim"])
    for column, (value, label) in zip(st.columns(3), BUTTONS.items(), strict=True):
        column.button(
            label,
            key=f"{name} {value}",
            type="primary" if mark == value else "secondary",
            on_click=save_mark,
            args=(name, value, names),
            width="stretch",
        )
    if mark:
        st.caption(f"Your mark: {BUTTONS[mark]}. You can change it.")


def show_finished(entries: Mapping[str, Entry], records: Mapping[int, Record]) -> None:
    """Say that the marking is done, what the last step costs, and how to run it."""
    most = claims.most_to_judge(judge.MODEL, entries, entries, records)
    st.success(f"All {len(entries)} claims are marked and saved.")
    st.write(
        f"The last step asks the AI judge about the same claims. It costs up to \\${most:.2f}. "
        f"\\${read_spending():.2f} of the \\${LIMIT_DOLLARS:.2f} limit is spent so far. "
        "You can do it now or on another day. Close this page, press Ctrl and C in the terminal, "
        "and then run:"
    )
    st.code("python -m scoring judge", language=None)
    st.caption("You can go back and change a mark until the judge has started.")


def show_sheet() -> None:
    """Show the claim being marked, or what to do once they all are."""
    entries, records, _ = claims.read_claims()
    claims.check_sheet(entries, records)
    names, marks = sorted(entries), claims.read_marks()
    judge.check_marks(marks)
    if not set(marks) <= set(names):
        raise ValueError(f"{claims.CLAIM_MARKS_FILE} has marks for claims that are not here")
    if claims.judge_started():
        st.info("The judge has started, so the marks can't be changed now.")
        return
    if "place" not in st.session_state:
        st.session_state.seconds = []
        move_to(first_unmarked(names, marks))
    place = st.session_state.place

    with st.expander("How to mark", expanded=not marks):
        st.write(INTRODUCTION)
        st.markdown(RULES)
    show_progress(len(marks), len(names))
    back, forward = st.columns(2)
    back.button("Back", on_click=move_to, args=(place - 1,), disabled=place == 0)
    if place < len(names) - 1 or (place < len(names) and len(marks) == len(names)):
        forward.button("Next", on_click=move_to, args=(place + 1,))
    if place < len(names):
        name = names[place]
        show_claim(name, entries[name], records[entries[name]["item"]], names, marks.get(name))
    else:
        show_finished(entries, records)


st.set_page_config(page_title="Marking sheet", page_icon="🏛", layout="centered")
st.title("Marking sheet")
try:
    show_sheet()
except (FileNotFoundError, ValueError) as error:
    st.error(f"The marking can't start. {error}")
except Exception:
    logger.exception("The marking sheet failed")
    st.error("Something went wrong. Your marks so far are saved.")
