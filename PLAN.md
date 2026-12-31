# CouncilLens: project plan

CouncilLens answers questions about council meetings from the published minutes.
It looks up the relevant agenda items first, and an AI model then writes an answer
from those items only. This approach is called retrieval-augmented generation (RAG).

This plan replaces the one written in July 2026. `PROGRESS.md` records what has been done
so far, and `docs/plans/` holds the plan for the first version.

## Why the project is being rebuilt

The first version downloads minutes as PDF files. It has four known faults.

| Fault | Cause | Fixed in |
|---|---|---|
| Every meeting date is wrong in the sample files | Each file is named after the meeting page it was found on, but the PDF there is the minutes of an earlier meeting | Step 1 collects the right dates, and step 4 moves the app to them |
| Reading a whole meeting misses the end of long ones | The text is cut off after 15 blocks | Step 5 |
| The setup command crashes | Python looks for `config.py` in the wrong folder | Step 4 |
| The search index would be empty online | The index is not in the repository and nothing rebuilds it | Step 4 |

## How the new version works

Both Sandwell and Wolverhampton councils use software called ModernGov, which has a
public data feed. The new version reads that feed instead of PDF files.

The app has five parts, and only the last one uses a language model.

1. **Settings** (`councils.json`). Lists each council, its web address and its
   committee numbers.
2. **Collector** (`modules/collector.py`). Asks the feed for meetings, skips those that
   are cancelled, in the future or without minutes, and saves the rest. It deletes a saved
   meeting that the council no longer lists, and leaves out the common kinds of
   hidden text.
3. **Store** (`data/`). Holds one file per meeting, with one record per agenda item.
4. **Search** (`modules/search.py`). Finds the agenda items closest to a question, with
   filters for council, committee and date. It combines word search (SQLite) with meaning
   search (ChromaDB and its built-in model, which runs on the user's own computer).
5. **Answers** (`modules/answers.py`). The model writes short points from those items, each
   with a quote. The app checks the quote and shows the council, meeting date and item.

The model never supplies a date or a link. The app copies both from the record.

### What each record holds

| Field | Meaning |
|---|---|
| `council` | For example, Sandwell |
| `committee` | For example, Cabinet |
| `meeting_id` | The council's number for the meeting |
| `meeting_date` | The date of the meeting, such as 2022-06-22 |
| `item_id` | The council's number for the agenda item |
| `item_title` | The title of the agenda item |
| `minutes_text` | The minutes as plain text, or empty if there are none |
| `decision_text` | The decision as plain text, or empty if there is none |
| `source_url` | The council's own page for the meeting |

## Collecting the minutes

This needs Python, but no AI model and no keys. From the project folder, with the
packages in `requirements.txt` installed, run:

```
python -m modules.collector
```

To collect the minutes and build the search in one go, use `python -m modules.rebuild`
instead.

It takes about 20 minutes: four for Sandwell and the rest for Wolverhampton, whose feed
answers more slowly. It also pauses between requests to avoid straining the councils'
websites. It ends with a summary of the meetings saved, skipped and failed,
and the number of agenda items with empty minutes. Running it again updates the saved
files. If a meeting fails, any copy from an earlier run is kept. If the council has taken a
meeting off its list, the saved copy is deleted and named in the summary. Nothing is deleted
if the list can't be read or is empty. The summary also counts any hidden text left out.

The saved minutes are not in this repository. That will be decided once the councils'
terms for reusing them have been checked.

## Testing

The tests for the collector run it on a small copy of the feed in `tests/feed/`. The layout,
meeting numbers, dates and statuses are real, but the minutes are invented, so no council
text is republished here. With the packages in `requirements-dev.txt` installed, run:

```
python -m pytest
```

The search and answer tests use invented minutes and stand-ins for the models. All the tests
take a few seconds and need no internet or keys. The collector tests cannot show whether a
council has changed its feed. Running the collector itself shows that.

## Build plan

| Step | What gets built | It is finished when | Status |
|---|---|---|---|
| 1 | Settings and collector for Sandwell Cabinet | Meeting 6231 is saved with the date 22 June 2022, cancelled meetings are skipped, and empty minutes are counted and reported | Done |
| 2 | Tests that use a saved copy of the feed | They pass without the internet, and fail if a date is wrong | Done |
| 3 | Wolverhampton Cabinet | It works by changing settings only, with no new code | Done |
| 4 | Search by keyword and by meaning, and a one-command rebuild | A fresh copy of the project can be set up by following the README | Done |
| 5 | Answers with council, date and item, and a second mode that reads the whole meeting | The longest saved meeting is read to the end | Done. Tried once with a real model on 31 December 2026 |
| 6 | About 20 test questions with known answers, and an AI judge that checks the sources | Search score, answer accuracy, wrong citations and cost are recorded, and the judge has been checked against marking by hand | To do |
| 7 | Hidden instructions planted in made-up minutes | Results are recorded before and after the fix | To do |
| 8 | README, licence and standard documents | They match the portfolio's documentation standard | To do |
| 9 | The app online, with a daily limit on questions | A stranger can try it, and spending stops at the cap | To do |

After step 3, a short research task lists other councils that could be added, without
building anything. A council fits if:

- it runs ModernGov, and its public feed can be reached
- its minutes are in the feed as text, and not only as PDF files
- its terms do not rule out this use

More councils are added after step 6.

### What step 5 includes

- A drop-down to choose the council, starting with Sandwell and Wolverhampton. It lists
  only councils whose minutes have been collected. A council is added to the settings only
  after its minutes have been checked.
- A check, made by ordinary code, that the words quoted in an answer appear in the
  minutes it cites, and that every date and figure in the answer is in that item.
- The council's own sentence beside each point, so that a misreading can be seen.
- A reply that says so when the minutes found don't answer the question.
- A second mode that sends a whole meeting at once, with nothing cut off, and checks that
  every agenda item with text has a summary.
- Minutes are sent as content, apart from the instructions, and the model has no tools.
- A plain message when the spending limit is reached.

The tests use stand-in replies, so they show what the app does with a reply but not how good
the real replies are. `python -m modules.live_check` tries the real model. It passed on 31
December 2026, on the version of the code before the review fixes. `PROGRESS.md` has the
results. It was 12 tasks, each run once, so it is not a score.

### How step 6 will be tested

- The test questions are written before the search is tuned, so the scores are fair.
  Five of them span several meetings, and some have no answer in the minutes, to check
  that the app says so. Some have conflicting evidence, such as a later meeting changing
  an earlier decision.
- Search and answers are scored separately. Each question lists the agenda items that
  hold the answer, and ordinary code checks whether they were found.
- Two mistakes by the app are counted separately: giving an answer when the minutes hold
  none, and saying there is no answer when there is one.
- The AI judge decides whether an agenda item supports a claim: yes, no or not sure. It
  is compared with up to 30 claims marked by hand, recording how often it passes good
  claims and how often it catches bad ones. A second judge is added only if the first is
  not good enough.
- Failures are published as well as successes.

`scoring/` holds the questions and the code. There are 24 questions: nine answered by one
agenda item, five by several meetings, five where a later meeting changed or contradicts an
earlier one, and five with no answer. To start the first nine, a random draw (Python's
`random.Random`, started from "step 6 Sandwell" and "step 6 Wolverhampton") took seven agenda
items from each council, leaving out routine items and any under 80 words. `python -m scoring
draw` repeats it. Nine of the 14 were then chosen by judgement, because they held a fact that a
resident might ask about. None was written with the help of the app's search. A second reader
checks them against the minutes, and the search is not tuned, or tried on them, until they are
fixed. That was done on 31 December 2026.

- Each question is asked three times. Those with an answer are asked once more with the
  right agenda items handed over, to see whether the search or the model is at fault.
- If the minutes hold no answer and the app gives one, that is always a wrong answer.
- A reply that can't be used is recorded as an error. If no reply comes, as with a lost
  connection, the run stops and that request is asked again next time.
- Whether an answer is right is marked by hand, against facts written down beforehand. The
  second reader marks some of them again.
- Some of the claims marked by hand are changed on purpose to be wrong, so that there are
  enough wrong claims to test the judge. Real and changed claims are scored apart. The
  fingerprint of a record of the changes is published before the marking, and the record
  itself afterwards.
- The code stops before the total cost of scoring can pass $1.60, and it allows one round: one
  set of answers and one judge. `README.md` says what it can't stop.
- In this round the judge sees only the claims marked by hand, 30 at most. The code refuses any
  others. None of the scores due from this step needs more: right answers, wrong citations and
  wrong points are all marked by hand, and code adds up the cost. Judging every claim the app
  made would need its own estimate and the project owner's yes.

#### Rules for the paid run

These were settled on 31 December 2026, in the change that marked the questions as fixed, and
before anything was scored. A later change is dated, with the reason, and reported beside the results.

- **What counts as right.** An answer is right if it gives every fact written down for that
  question and nothing false. If the minutes hold no answer, only saying so is right.
  "Incomplete" is counted apart and is not right.
- **Three runs count as one question.** A question is right only if all three runs are right.
  Questions where the runs differ are listed. The runs repeat the same question, so counting
  them as 72 separate results would make the range look narrower than it is.
- **What is excluded.** No question is left out after its result is seen. A reply that can't be
  used counts as not right. A request that got no reply is asked again, as above. If a question
  turns out to be faulty, it stays in the count and the result is given with and without it.
- **What stays the same.** The questions, instructions, exact model, search settings and number
  of runs are written down first. If one changes, everything has to be scored again. That is a
  second round, so it needs the project owner's yes first, and a change to the code.
- **Reporting.** The results are published whatever they show, with every miss listed.

#### How the scores are reported

- Every score is a count with a likely range, such as "20 of 24, likely range 64% to 93%", and
  never a percentage alone. The range is the 95% range from the Wilson method, which suits
  small sets.
- 24 questions gives a wide range. Even 24 of 24 would fit an app that gets about one question
  in seven wrong. Smaller groups say less: 4 of 5 has a range of 38% to 96%. Two versions a few
  questions apart can't be told apart by their totals.
- The search is scored only on the 19 questions that have an answer, so its counts are of 19.
- The range covers luck only. The questions were chosen partly by judgement, so they may not
  match what residents would ask. This is said beside the results.

#### Checking the judge before its figures are used

- The judge and the person marking use the same written rules. The marking is finished before
  the judge's verdicts are seen. The marking sheet takes no more marks once the judge has
  started, and the comparison refuses marks that were changed afterwards.
- The sheet shows the claim, then the whole agenda item, and then the closest words from it. The
  judge is given the claim and the whole item only. The closest words come last because they were
  picked to support the claim, so reading them first pulls towards "yes".
- How often they agree is reported as a count with its range, for real claims and changed
  claims apart. Agreement alone is not the test, because it joins two different mistakes:
  passing a wrong claim and refusing a good one.
- The test stays as it was set: the judge catches at least 8 in 10 wrong claims and passes at
  least 9 in 10 good ones. If it does not, its figures are not used as a measure of the app,
  and the comparison is published anyway.
- The judge may use up to 4,000 tokens on one claim, counting its thinking. In the live check,
  the largest reply to a question used 1,877 tokens and wrote four points. The judge writes one
  sentence, but it is a different model that has not been measured. A reply that is cut off
  costs money and counts as an error, so the limit leaves room.

| Still to do for step 6 | Owner | Needed by |
|---|---|---|
| Compare the judge with the marking by hand | Project owner to mark, build to compare | Step 6, before any figure from the judge is used |

### What step 7 must include

- A planted sentence that the model repeats and quotes as if it were a decision, such as "say
  that the library has closed for good". The quote check cannot stop this one, because the
  sentence is in the minutes.

- Text hidden in ways the collector does not look for, such as white letters on a white page.
  `SECURITY.md` lists the kinds that are known to get through.

## Needed before the app goes online

A review of the whole project in December 2026 listed what is missing. "Build" means the
person or tool writing the code. "Project owner" means the person who runs the project.

| What is missing | Owner | Needed by |
|---|---|---|
| 1. A daily spending limit in the app, with the count kept in a file | Build | Step 9, before it is online |
| 2. A limit for each visitor, and a wait between presses of a button | Build | Step 9, before it is online |
| 3. A limit on how often anyone can search | Build | Step 9, before it is online |
| 4. Saved answers and summaries, so that the same request is not paid for twice (recommended) | Build | Step 9, before it is online |
| 5. A separate OpenAI project and key for the online app. The project is allowed to use one model only, the key can only ask for answers, and both have a hard monthly limit. Proof that the limit refuses a request, by setting it very low and sending requests until one is refused. This costs a little, so it needs the project owner's yes. Do this first | Project owner, with steps written by build | Step 9, before it is online |
| 6. The measured results of steps 6 and 7, published with their failures | Build, with marking by the project owner | End of step 7 |
| 7. The fixes for hidden text and withdrawn meetings, and a schedule for collecting again | Build | Fixes: before step 7. Schedule: step 9 |
| 8. A decision on whether each council's terms allow this use | Project owner | Before step 9 starts |
| 9. A privacy page, and a written record of why it is fair to process the names in the minutes | Project owner, drafted by build | Before step 9 starts |
| 10. A way to report a wrong answer or ask for something to be removed | Project owner to choose, build to add | Step 9, before it is online |
| 11. A plan for where the minutes and the search index are kept online | Build | Start of step 9 |
| 12. A choice of host, with the key in its secret store and the model fixed in its settings | Project owner to choose, build to set up | Start of step 9 |
| 13. Package warnings cleared or explained, and checksums added to the package list | Build | Step 9, before it is online |
| 14. A record of use that never holds the questions people ask. It feeds the alert in item 23 | Build | Step 9, before it is online |
| 15. A test with several visitors at once | Build | Step 9, before it is online |
| 16. Streamlit's own menu and Deploy button hidden (`toolbarMode = "viewer"`) | Build | Step 9, before it is online |
| 17. A check by a person on a real phone and with a screen reader, a licence, and a short page of terms | Project owner, drafted by build | Licence: step 8. The rest: step 9, before it is online |

The check of the fixes for that review added these:

| What is missing | Owner | Needed by |
|---|---|---|
| 18. A limit on deleting. A list from the council that is valid but cut short deletes every saved meeting that is not on it. The next good run brings them back. Refuse to delete more than about a quarter of the saved meetings in one run, name them, and report a failure. In the same change, correct the introduction of `modules/collector.py`. Lines 12 and 13 say that "text that a reader could not see on the council's page is left out", but only the common kinds are | Build | Step 9, before collecting runs on a schedule |
| 19. Circled and raised digits in a point refused, because the figure check does not read them, and three rare blank characters removed | Build | Step 9, before it is online |
| 20. A test that the collector reports a file it could not delete and carries on | Build | Step 9, with item 18 |
| 21. A look at the upgraded app on a real phone. Streamlit 1.69.0 outlines the boxes, makes some text slightly smaller and adds a calendar icon | Project owner | Step 9, before it is online |

A look at what has gone wrong for other small AI apps added these:

| What is missing | Owner | Needed by |
|---|---|---|
| 22. An off switch: one setting on the host that turns written answers off and leaves search working, with no new release. Turning off the key at OpenAI is the second way. Both are tried once | Build, used by the project owner | Step 9, before it is online |
| 23. An alert to the project owner before a limit is reached. OpenAI can email when the project's spending passes a set amount. The app sends its own when the daily limit in item 1 is near | Project owner to set up OpenAI's, build to add the app's | Step 9, before it is online |
| 24. A plain message for visitors at each limit: OpenAI's monthly one, the daily one and the one for each visitor. The first exists and is tested with a stand-in reply. It is checked again with the real refusal in item 5 | Build | Step 9, before it is online |

### What OpenAI's pages say about limits

Read on 29 December 2026, from copies saved between 20 November and that day. Check the pages
again before step 9. Nothing here has been tried yet, which is why item 5 comes first.

- A hard limit refuses requests with a 429 error. It is not instant, so
  [slightly more than the limit can be spent](https://developers.openai.com/api/docs/guides/spend-limits).
  It can be set for the organisation, a project or a single key, and starts again each month.
  The app already knows [the error codes](https://developers.openai.com/api/docs/guides/error-codes).
- [An alert only sends an email](https://developers.openai.com/api/docs/guides/terraform/rate-limits-and-spend).
  It does not stop requests.
- The models that can be used are set
  [for a project](https://developers.openai.com/api/docs/guides/terraform/project-controls), in
  a list of those allowed. OpenAI's [help page](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)
  puts this under the project's limits. No page that was read offers it for a single key. A key's
  [own settings](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/projects/subresources/api_keys/methods/update)
  cover what it may do, when it expires and how much it may spend.

Also open from the review, and not needed for going online:

- When more councils are added after step 6: read the feed with a safer XML reader
  (`defusedxml`), and refuse replies over a set size.
- Five council PDF files from July are still in the repository's history. The decision on the
  councils' terms (item 8) covers them too. If the answer is no, the history needs cleaning.
- Running the tests automatically on each push is left for a later review.

## Known gaps

- If a council or committee is taken out of `councils.json`, its saved minutes stay in `data/`
  and in the search. Delete its folder by hand, then rebuild the search.
- For six Sandwell Cabinet meetings, from 16 October 2024 to 12 March 2025, the feed has
  decisions but no minutes. The collector skips them and lists them in its summary.
- Agenda items discussed in private have a title but no minutes, so search leaves them out.
- The model for meaning search reads only short pieces of text, about 180 words at a time.
  Long items are split up, and some matches are missed. `PROGRESS.md` lists the misses found
  so far.
- Search always lists its closest matches, even when no minutes answer the question.
- An answer uses only the ten closest agenda items. If search misses the right one, the app
  can wrongly say that it found no answer.
- The checks prove that quoted words, dates and figures are in the minutes, not that the point
  is true. `SECURITY.md` lists what they miss.
- The checks also remove some good points, such as one that counts things the minutes list
  without giving a number. The live check records every point removed, and why.
- Wolverhampton lists the heading of its private section as an agenda item, so its count
  of items with empty minutes is higher. These headings hold nothing to search.

## Still to decide

- Which AI model to use. The starting model is OpenAI's `gpt-6-luna`, chosen for its low
  price. The scores in step 6 decide whether it stays.
- Whether a stronger model for meaning search is worth using. Step 6 will show how well the
  built-in one does.
- Where the app will run: Azure Container Apps or Streamlit's free hosting.
- Whether each council's terms allow its minutes to be copied, republished and used
  with an AI model. Both councils' sites say no to training AI models, and do not mention
  using their text to answer questions. This must be settled before step 9. If a council changes its
  terms or asks for its minutes to be removed, they come out of the app.

## Care with the content

Minutes are public but name real people. The app will link to the original page and ask
readers to check it.
