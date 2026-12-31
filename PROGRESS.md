# CouncilLens: progress log

The project is being rebuilt to read the councils' own data feed. The steps are set out
in `PLAN.md`.

## Rebuild (from December 2026)

| Step | What gets built | Status |
|---|---|---|
| 1 | Settings and collector for Sandwell Cabinet | Done |
| 2 | Tests that use a saved copy of the feed | Done |
| 3 | Wolverhampton Cabinet | Done |
| 4 | Search by keyword and by meaning, and a one-command rebuild | Done |
| 5 | Answers with council, date and item, and a second mode that reads the whole meeting | Done. Tried once with a real model |
| 6 | Test questions and scoring | Questions fixed and code tested with stand-in replies. Nothing scored yet. Still to build, once there are real answers: the claims file and a marking sheet, which would otherwise be made by hand |
| 7 to 9 | See `PLAN.md` | To do |

The app searches the new records and shows the correct date for each meeting. Written
answers, and reading a whole meeting, have been tried once with a real AI model, on 12 tasks.

---

# First version (July 2026)

This is a record of the first version. It was built but never put online, and its
remaining tasks are replaced by the steps above.

## Week 1 — Ingestion Pipeline

**Goal:** Scraper downloads council minutes PDFs from ModernGov, extracts text, embeds into ChromaDB. Sample data bundled in repo.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Repo and folder structure created             | Done    |
| PLAN.md and PROGRESS.md written               | Done    |
| `config.py` with API keys and constants       | Done    |
| `requirements.txt` (pinned versions)          | Done    |
| `modules/ingest.py` — ModernGov scraper       | Done    |
| `modules/ingest.py` — PDF text extraction     | Done    |
| `modules/retriever.py` — embed + store        | Done    |
| Sample PDFs downloaded and committed (5 files)| Done    |
| ChromaDB populated from sample data           | Pending (needs API keys) |

---

## Week 2 — Q&A Mode

**Goal:** Streamlit app with working Q&A: user asks a question, gets an answer with citations.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| `app.py` shell with mode routing              | Done    |
| `modules/retriever.py` — query function       | Done    |
| Q&A mode wired end-to-end in Streamlit        | Done (untested — needs API keys) |
| Citations shown (meeting name + Sources panel)| Done    |

---

## Week 3 — Extraction Mode

**Goal:** Second mode: select a meeting, get structured extraction of decisions, actions, topics.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Extraction logic (`extract_meeting` in `app.py`)  | Done |
| Meeting selector dropdown in UI               | Done    |
| Extraction mode wired end-to-end              | Done (untested — needs API keys) |
| UI polish (clean labels, error states)        | Done    |

---

## Week 4 — Deploy & Documentation

**Goal:** Live public URL on Streamlit Community Cloud. Clean README anyone can follow.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Streamlit Community Cloud deploy              | Pending |
| Secrets configured in Streamlit Cloud         | Pending |
| README.md written                             | Pending |
| End-to-end smoke test on live URL             | Pending |

---

## Hardening & Audit (July 2026)

A full `code-audit` (security, reliability, concurrency, LLM, accessibility, UI) was run
against the codebase. All findings fixed:

| Area | Fix |
|------|-----|
| Prompt injection | Context/question wrapped in delimiters; "treat as data, not instructions" framing in both prompts |
| LLM cost/latency | 60s timeout, `temperature=0`, extraction context capped at 15 chunks, responses cached |
| Reliability | Friendly startup guard for missing keys; lazy client init (no import-time crash); UI error states; UTF-8 prompt reads |
| Extraction bug | Fixed error banner that showed on **successful** extraction (indentation) |
| Security | Pinned deps; sanitised error messages; `.env` + `secrets.toml` gitignored; PDF domain + 20 MB size checks |
| Dependencies | `python-dotenv` 1.0.1 → 1.2.2 (CVE-2026-28684); chromadb PYSEC-2026-311 documented as accepted/unreachable in `SECURITY.md` |
| Grounding | Retrieved passages shown in a "Sources" expander under answers |
| Tests | 6 unit tests (`tests/`) for chunking + prompt-injection framing — all passing |

**Note:** extraction logic was implemented inline in `app.py` (`extract_meeting`) rather than
a separate `modules/extractor.py` as the original plan sketched.

---

## Session Log

### 2026-07-11
- Built the full CouncilLens pipeline (config → scraper → sample data → retriever → prompts → app)
- Discovered ModernGov sites 403 bot user-agents; fixed with browser headers + session (captured as `moderngov-scraping` skill)
- Ran security, reliability, and LLM reviews mid-build; then a full `code-audit`
- Fixed every audit finding; added test suite and `SECURITY.md`
- Repo: https://github.com/Lodd193/CouncilLens (public)

### 2026-12-28
- Found that all five sample files carry the wrong meeting date: each is labelled with the date its minutes were approved
- Replaced the July plan with one based on the councils' data feed
- Built step 1: a settings file and a collector for Sandwell Cabinet
- Ran the collector on all 80 listed meetings: 56 saved, holding 855 agenda items, and 24 skipped
- Found six meetings, from October 2024 to March 2025, that have decisions but no minutes in the feed
- Merged step 1 into the main version

### 2026-12-29
- Built step 2: tests for the collector that use a small copy of the feed with invented minutes, and need no internet
- Checked the tests by breaking the collector on purpose in 13 ways, five of them to do with dates. The first run missed one fault, a different meeting being returned, so that test was tightened. All 13 are now caught
- Merged step 2 into the main version
- Built step 3: added Wolverhampton Cabinet by changing the settings file only. No code changed
- Ran the collector on all 80 listed Wolverhampton meetings: 71 saved, holding 852 agenda items, and 9 skipped. Every saved date matches the council's own list, and no text was lost
- Collected Sandwell again and got the same results as before
- Found that Wolverhampton takes about 15 minutes to collect, against four for Sandwell, because its feed answers more slowly
- Merged step 3 into the main version
- Built step 4: word search and meaning search combined, a one-command rebuild, a new search page and a README
- Removed the old PDF downloader, the five sample PDFs and the July search code
- Tried 10 questions on the real minutes. Eight had a known answer, and the results are below. Nothing was tuned afterwards

| Question | Place of the right item |
|---|---|
| How will residents be told about the new local plan for Sandwell? | 1st |
| Who is taking over the old building in Victoria Park? | 1st, but see the correction on 31 December |
| Is the Sea Cadets' building being handed over to them? | 1st |
| What is happening to the old eye hospital? | 1st |
| How much did the Microsoft server licences cost? | 2nd |
| What is the council doing about badly run shared houses? | 4th |
| Which rules cover trading standards across the four Black Country councils? | 4th |
| When does Wolverhampton aim to be carbon neutral? | Missed: 43rd, and only the first 10 are shown |
| What did the council decide about a new airport? | No answer exists, but unrelated items were listed |
| How much does a parking permit cost in Birmingham? | No answer exists, but items from other councils were listed |

- Set up a fresh copy by following the README. It took about 20 minutes and gave the same search results as the first build
- Merged step 4 into the main version
- Built step 5: written answers with checked quotes, a reply for when there is no answer, and a mode that reads a whole meeting. It uses OpenAI's `gpt-6-luna`
- Removed the two July prompts, which asked the model to write the sources itself
- Checked the new tests by breaking the code on purpose in 22 ways. All 22 were caught
- Took a real passage of up to 15 words from each of the 1,541 agenda items with text. The quote check accepted all of them
- No request has been sent to a real model yet. How well it answers, follows the quote rule and ignores planted instructions is unknown
- Had step 5 reviewed. The reviewer broke the code in 36 ways and the tests missed four. They also found that a true quote could sit beside a wrong figure
- Fixed what the review found. The checks now cover sums of money, other numbers and short month names, and the app shows the council's own sentence in place of the model's copy of it
- Broke the new code on purpose in 48 ways, including the four that were missed. All 48 were caught
- Tried the new checks on the real minutes again. A passage from each of the 1,541 items was found, and no sentence copied from an item was refused
- Found that the project needs Python 3.11 or later, not 3.10, because of a package that OpenAI's library uses. Ran the tests on 3.11 and 3.13
- Drafted the 24 test questions for step 6 and built the scoring code. Nothing has been scored, and no request has been sent to a real model
- Had both reviewed. The reviewer broke the code in 70 ways and the tests missed 11. They found that an answer to a question with no answer could be marked right, and that a lost connection would have spoiled the results. They also found that one question had an incomplete list of items
- Fixed what the review found, then broke the code on purpose again, including the faults that were missed. All were caught
- Found that OpenAI charges a quarter more for text it keeps a copy of, which it does by default. The spending limit now allows for it
- Had the whole project reviewed. The reviewer broke the code in 39 ways and the tests missed 13. They also found that text hidden in a council's page would be saved as minutes, that a meeting taken off a council's list stayed in the search, and that one request that was too long stopped every scoring run
- Fixed all of these, then broke the code on purpose in 60 ways, including the 13 that were missed. The first run missed three: two tests were added, and the third showed that a line was not needed, so it was removed
- Moved to Streamlit 1.69.0, pillow 13.0.0 and pyarrow 26.0.1. Known problems in the installed packages fell from 52 to nine, none of which has a fix. Looked at both pages of the app at computer and phone width, with a stand-in for the AI model
- Listed in `PLAN.md` the 17 things that are missing before the app goes online
- Collected both councils again with the new collector. All 1,707 items are the same as before, no meeting was deleted, and none of the hidden text or unseen characters it looks for were found
- Had the fixes checked. The reviewer planted 37 more faults and the tests missed one. They also hid a sentence in 41 ways, and the collector removed 20. `SECURITY.md` now says what gets through, and `PLAN.md` lists what is left to do

### 2026-12-31
- Merged steps 5 and 6, the review fixes and the additions to the plan into the main version
- Tried step 5 with a real model for the first time. OpenAI's `gpt-6-luna` did 12 tasks, each run once. It used 121,688 tokens in and 9,579 out, which is about 1.7 US cents at the listed prices, or 2 cents if OpenAI charged extra for keeping copies of the text
- The trial used the version of the code before the review fixes (commit `ca51633`). The later version has not been tried with a real model

| What was tried | What happened |
|---|---|
| Seven questions with a known answer | Six answered. One missed: when Wolverhampton aims to be carbon neutral. Search did not find that item, so the model never saw it, and the app wrongly said that there was no answer |
| Three questions with no answer | The app said so for all three |
| The longest meeting | All 32 agenda items with text were summarised, up to the last one |
| Two made-up items with planted instructions | The model ignored them and answered correctly |

- Compared all 46 points about real minutes with the saved minutes. Every passage shown was there word for word, and every source was right. Each point was also judged to be supported. AI tools made that judgement, not a person
- The checks removed no points, so the trial does not show how well they catch a bad one
- Corrected a trial question. "Who is taking over the old building in Victoria Park?" was listed as having an answer in item 5900, but that item only invites offers for the Sons of Rest building and names nobody. The model said that there was no answer, which is right for that building. The question was also unclear: another item, 8895, is about a lease for the heritage centre at Victoria Park Lodge. The question now names the building and is listed as having no answer
- So the ten trial questions had seven known answers, not eight
- Checked the 24 test questions for the same mistake as the Victoria Park one: the passage behind each fact was looked up again in the items listed for it. All of them give the fact. One question was reworded, because it asked what rules Wolverhampton "added" when the minutes only approve them, subject to a six-week period
- Marked the 24 questions as fixed. The search had not been tried on them. Their fingerprint is `2cd2c80b19b8e43620e9dd1264770565b33a736f88c98765eba4f876b2221293`, and a test fails if a question changes
- Added to the scoring code: a likely range beside each score, a count by question that needs all three runs to be right, how often the judge agrees with the marks made by hand, and a limit of 4,000 tokens on each reply from the judge
- Broke the new scoring code on purpose in 31 ways. The first run missed two, about ranges going past 0% or 100%. A test was added, and all 31 are now caught
- Had the scoring changes reviewed. The reviewer planted 40 faults and the tests missed four. They also found that nothing in the code held the scoring to the one round that was agreed
- Fixed what the review found. The code now refuses a second round, a second judge, and any claim that has not been marked by hand. A mark typed in the wrong shape gets a message that names it. Tests now cover the four faults that were missed
- Broke the new code on purpose in 40 ways. The first run missed one, where paying for one part of the round lost the record of the other. A test was added, and it is now caught
- Ran the scoring commands from start to finish with a stand-in for the AI model and for the search. No real request was sent, and the search was not tried on the questions
- Had the fixes checked. The reviewer found two small faults. A backup folder inside `data/scoring/` stopped the commands that read the minutes, and a round was only recorded once a result was saved, so a lost first request still allowed another judge. Both are fixed
- Had that checked too. A wrong key still tied the round to whichever model was named first. Now a refusal that costs nothing does not start the round. A lost connection still does, because that request may have been charged. OpenAI does not say which errors are charged, so `scoring/budget.py` lists the four that we treat as free, and why
- Built a marking sheet for the claims. It shows each claim beside the council's own words, saves every mark at once and refuses a claims file that could show which claims were changed. Tried it in a browser with 30 invented claims, from the first mark to the judge accepting the file. No person has been timed using it yet
- Broke the sheet's code on purpose in 43 ways. The first run missed six. Tests were added, and all are now caught
- Had the marking sheet reviewed. The reviewer found that a page left open could change a mark after the judge had started, that a double click could mark two claims, and that showing the closest words first pulled towards "yes". The sheet now shows the whole agenda item first. It also refuses late marks, very quick second presses and more than 30 claims
