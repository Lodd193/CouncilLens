import re
import sys
import streamlit as st
import anthropic
import httpx
from pathlib import Path
from config import ANTHROPIC_API_KEY, VOYAGE_API_KEY, LLM_MODEL
from modules.retriever import query, list_meetings, get_meeting_chunks

MAX_EXTRACT_CHUNKS = 15  # cap extraction context to ~12k tokens

QA_PROMPT = Path("prompts/qa_prompt.txt").read_text(encoding="utf-8")
EXTRACT_PROMPT = Path("prompts/extract_prompt.txt").read_text(encoding="utf-8")

_TIME_RE = re.compile(r"\b(\d{1,2}) (\d{2}) ([ap])m\b", re.IGNORECASE)


def format_meeting_label(stem):
    """Turn a filename stem like '26_may_2026_6_00_pm' into '26 May 2026 6.00pm'."""
    text = stem.replace("_", " ").title()
    return _TIME_RE.sub(
        lambda m: f"{m.group(1)}.{m.group(2)}{m.group(3).lower()}m", text
    )


@st.cache_resource
def get_client():
    return anthropic.Anthropic(
        api_key=ANTHROPIC_API_KEY,
        timeout=httpx.Timeout(60.0),
    )


@st.cache_data(ttl=300)
def cached_meetings():
    return list_meetings()


@st.cache_data(ttl=3600, show_spinner=False)
def answer_question(question):
    chunks = query(question)
    if not chunks:
        return "No relevant information found in the indexed minutes.", []
    context = "\n\n---\n\n".join(
        f"[{c['meeting']}]\n{c['text']}" for c in chunks
    )
    prompt = QA_PROMPT.format(context=context, question=question)
    message = get_client().messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    if not message.content:
        return "No response received from the model.", chunks
    return message.content[0].text, chunks


@st.cache_data(ttl=3600, show_spinner=False)
def extract_meeting(meeting_name):
    chunks = get_meeting_chunks(meeting_name)
    if not chunks:
        return "No content found for this meeting."
    text = "\n\n".join(chunks[:MAX_EXTRACT_CHUNKS])
    prompt = EXTRACT_PROMPT.format(text=text)
    message = get_client().messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    if not message.content:
        return "No response received from the model."
    return message.content[0].text


# ── Page config & startup guard ──────────────────────────────────────────────
st.set_page_config(page_title="CouncilLens", page_icon="🏛", layout="centered")

if not ANTHROPIC_API_KEY or not VOYAGE_API_KEY:
    st.error(
        "Configuration error: API keys are not set. Add ANTHROPIC_API_KEY and "
        "VOYAGE_API_KEY to your .env file or Streamlit secrets, then reload."
    )
    st.stop()

st.title("CouncilLens")
st.caption("AI assistant for Sandwell Council meeting minutes")

st.divider()

try:
    meetings = cached_meetings()
except Exception as e:
    print(f"ERROR: {e}", file=sys.stderr)
    st.error("Could not load the minutes index. Please try again later.")
    st.stop()

if not meetings:
    st.warning(
        "No meetings indexed yet. Run `python modules/retriever.py` to build the index."
    )
    st.stop()

mode = st.radio("Select mode", ["Q&A", "Meeting Extraction"], horizontal=True)

st.divider()

# ── Q&A mode ─────────────────────────────────────────────────────────────────
if mode == "Q&A":
    st.subheader("Ask a question across all minutes")
    question = st.text_input(
        "Question",
        placeholder="What decisions has the council made about housing?",
    )
    if st.button("Ask", type="primary") and question.strip():
        with st.spinner("Searching minutes..."):
            try:
                answer, sources = answer_question(question.strip())
                st.markdown(answer)
                if sources:
                    with st.expander("Sources"):
                        for c in sources:
                            st.markdown(f"**{format_meeting_label(c['meeting'])}**")
                            st.caption(c["text"][:500] + "…")
            except Exception as e:
                print(f"ERROR: {e}", file=sys.stderr)
                st.error("Something went wrong. Please try again.")

# ── Extraction mode ───────────────────────────────────────────────────────────
else:
    st.subheader("Extract decisions from a meeting")
    selected = st.selectbox(
        "Select meeting",
        meetings,
        format_func=format_meeting_label,
    )
    if st.button("Extract", type="primary"):
        with st.spinner("Extracting decisions, actions and topics..."):
            try:
                result = extract_meeting(selected)
                st.markdown(result)
            except Exception as e:
                print(f"ERROR: {e}", file=sys.stderr)
                st.error("Something went wrong. Please try again.")
