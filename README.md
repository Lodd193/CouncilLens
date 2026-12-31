# CouncilLens

CouncilLens answers questions from the published minutes of council meetings. Type a
question, and it lists the closest agenda items with their council, date and a link to the
council's own page. An AI model can then write an answer from those items, or summarise a
whole meeting.

It is being built in steps, set out in [PLAN.md](PLAN.md). For now it covers the Cabinet
meetings of Sandwell and Wolverhampton councils. The written answers have been tried once
with a real AI model, on 12 tasks, before some later fixes to the code. That shows that they
work, not how often they are right. Scoring them is the next step.

AI tools helped to build this project.

## What you need

- Python 3.11 or later. `python3 --version` shows which one you have
- About 1 GB of free disk space
- An OpenAI key and a spending limit, only if you want written answers. Searching needs no key or payment

## Set it up

These commands are for Linux or macOS. Windows has not been tried. Run them one at a time.

1. Download the project:

   ```
   git clone https://github.com/Lodd193/CouncilLens.git
   ```

2. Go into its folder:

   ```
   cd CouncilLens
   ```

3. Create a private space for the project's Python packages:

   ```
   python3 -m venv .venv
   ```

4. Turn it on:

   ```
   source .venv/bin/activate
   ```

5. Install the packages:

   ```
   pip install -r requirements.txt
   ```

6. Collect the minutes and build the search. This takes about 25 minutes, mostly waiting
   for the councils' websites:

   ```
   python -m modules.rebuild
   ```

   The first run also downloads a small language model, about 80 MB.

7. Start the app, which opens in your web browser:

   ```
   streamlit run app.py
   ```

## Turning on written answers

This step is optional. It needs an OpenAI account with credit. An answer is expected to
cost less than a penny. In the one trial so far, an answer cost about a tenth of a US cent and
the longest meeting about half a cent.

1. On [OpenAI's website](https://platform.openai.com/settings/organization/projects), create
   a project for CouncilLens.

2. Set its spending limit. **Do this before you create a key.** In the project's settings,
   open Limits, set the monthly spend limit to $2 and turn on "Enforce a hard limit".
   OpenAI then refuses requests once the limit is reached, and the app says that written
   answers are paused. OpenAI can take a short time to notice, so slightly more than $2
   could be spent.

3. Create a key in [that project](https://platform.openai.com/api-keys).

4. Make your own settings file:

   ```
   cp .env.example .env
   ```

5. Open `.env` in a text editor and replace `your_key_here` with your key. The file stays
   on your computer and is never uploaded. Then restart the app.

To see how the real model does on ten trial questions, the longest meeting and some
planted instructions:

```
python -m modules.live_check
```

This sends 12 or 13 paid requests and saves the results in `data/`.

## How the answers work

1. The search picks the ten closest agenda items, or you pick a whole meeting.
2. Those minutes, and your question, are sent to OpenAI when you press the button. Nothing
   is sent before that. [OpenAI says](https://developers.openai.com/api/docs/guides/your-data)
   it does not train its models on this text, and that it keeps safety logs for up to 30
   days (read on 29 December 2026).
3. The model replies with short points. Each has the number of an agenda item and a quote
   from it.
4. Ordinary code checks each point. It copies the council, date, title and link from the
   saved record. It removes a point if:
   - the quoted words are not in that item, or are fewer than 5 or more than 40 words
   - the point has a date, a sum of money or another number that is not in that item
   - the point contains a web or email address
5. The app shows the council's own sentence beside each point, copied from the saved record.
   It says so if a date or figure in the point is not in that sentence.

If the minutes that were found don't answer the question, the app says so. When it reads a
whole meeting, it names any item it has no checked summary for.

These checks cannot show that a point is true. It could still say the opposite of the
minutes, or attach the right figure to the wrong thing. If someone planted a false
instruction in the minutes, it could be quoted like any other text. So compare each point
with the council's words beside it, then open the source and read it.

The model is set in `config.py`, and is `gpt-6-luna` for now.

## Updating the minutes

Run step 6 again, then restart the app. To rebuild the search from the minutes you already
have, without collecting them again:

```
python -m modules.rebuild --saved
```

If a council takes a meeting off its list, the saved copy is deleted on the next run. The
summary names it. If you take a council out of `councils.json`, delete its folder in `data/`
yourself.

## How the search works

Each question is searched in two ways, and the results are combined.

- **Word search** finds items that use the same words. It uses SQLite, a small database
  that comes with Python.
- **Meaning search** finds items on the same subject in different words. It uses ChromaDB
  and its built-in model, `all-MiniLM-L6-v2`, which runs on your computer. Searching sends
  nothing to anyone.

Put a phrase in quotation marks to see only items that contain it, such as
"community asset transfer".

The built-in model reads only short pieces of text, so long items are split up before they
are searched. It is small, and it misses some matches that a person would make.

## Running the tests

```
pip install -r requirements-dev.txt
```

```
python -m pytest
```

The tests use invented minutes and stand-in replies. They need no internet or key.

Three more commands check the layout of the code, common mistakes, and that every value is
of the right kind:

```
ruff format --check
```

```
ruff check
```

```
mypy
```

Their settings are in `pyproject.toml`. Every package is fixed to one version, listed in
`constraints.txt`.

## Scoring the search and the answers

`PLAN.md` explains how the project is tested, and `scoring/questions.json` holds the test
questions. They are fixed, but nothing has been scored yet. This checks them against the
minutes saved on your computer, so collect those first. It is free and sends nothing anywhere:

```bash
python -m scoring check
```

It also prints fingerprints, which are short codes that change if the text changes. Two
people with the same fingerprints have the same minutes. The other commands are listed by
`python -m scoring --help`.

Two of them, `answers` and `judge`, cost money. Before you run either:

- Make sure the $2 hard limit in "Turning on written answers" is on.
- Leave the files in `data/scoring/` where they are. `spending.json` holds the running total
  and the settings of the round. The code stops before the total can pass $1.60, and it allows
  one round: one set of answers, and one judge. It refuses to start again with another model or
  other settings, or if some of these files have been moved or deleted.
- That stops mistakes, but it is not a lock. If you delete the whole `data/scoring/` folder, edit
  the files or use a second copy of the project, the code can't know what was spent before.
  Then only the limit on your OpenAI account is left, and that starts again each month.
- Run one at a time. Two together could each pass the check and overspend.

If the connection is lost, the run stops and says so. Run the same command again and it
carries on from there.

The judge is only asked about claims that you have marked, and 30 at most. To mark them, open the
marking sheet:

```bash
streamlit run marking.py
```

It shows one claim at a time beside the council's own words. It is free and sends nothing
anywhere. Each mark is saved as you make it, so you can stop and carry on another day. When every
claim is marked, it shows the most that the judge can cost and the command to run.

The files used for marking are kept in `data/scoring/`, and hold council text, so they are not uploaded:

| File | What it holds |
|---|---|
| `answer_marks.json` | A mark for each answer: `{"question 1, run 1": {"mark": "right", "wrong_items": 0, "wrong_names": 0, "wrong_points": 0}}`. The mark is `right`, `incomplete` or `wrong`. The counts can be left out if they are 0 |
| `claims.json` | The claims for the judge, each with its agenda item and the closest words from the minutes: `{"3f0c9a1e": {"claim": "The library will open on Saturdays.", "item": 11, "passage": "The library will open on Saturdays from 3 April."}}`. The name is a code made from the claim, so that neither names nor order show which claims were changed. The marking sheet refuses any other name, and says what it should be |
| `claim_marks.json` | Your mark for each claim, saved by the marking sheet: `{"3f0c9a1e": "yes"}`. It is `yes`, `no` or `not sure` |

The record of changed claims shows which claims were changed, so the person marking must not open it
until the marking is done. Until then, whoever prepares the claims keeps it in the project's
private shared folder, never in this folder or on GitHub. The commit that publishes its
fingerprint says nothing about what is in it. The `compare` command reads the record afterwards.
It looks like this: `{"changed": {"a": "The wording before it was changed."}}`. The `seal`
command adds a random code to it and prints its fingerprint.

## Using the results with care

Minutes are public records and name real people. Always check the council's own page
before relying on anything shown here.
