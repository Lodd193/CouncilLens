# CouncilLens

CouncilLens answers questions from the published minutes of council meetings. Type a
question, and it lists the closest agenda items with their council, date and a link to the
council's own page. An AI model can then write an answer from those items, or summarise a
whole meeting.

It is being built in steps, set out in [PLAN.md](PLAN.md). For now it covers the Cabinet
meetings of Sandwell and Wolverhampton councils. The written answers have been tested with
stand-in replies only, and not yet with a real AI model.

AI tools helped to build this project.

## What you need

- Python 3.10 or later
- About 1 GB of free disk space
- An OpenAI key, only if you want written answers. Searching needs no key or payment

## Set it up

These commands are for Linux or macOS. Run them one at a time.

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

This step is optional. It needs an OpenAI account with credit, and each answer costs a
fraction of a penny.

1. Create a key on [OpenAI's website](https://platform.openai.com/api-keys). It is worth
   setting a monthly spending limit there too.

2. Make your own settings file:

   ```
   cp .env.example .env
   ```

3. Open `.env` in a text editor and replace `your_key_here` with your key. The file stays
   on your computer and is never uploaded. Then restart the app.

To see how the real model does on ten trial questions, the longest meeting and some
planted instructions:

```
python -m modules.live_check
```

This makes 12 or more requests and saves the results in `data/`.

## How the answers work

1. The search picks the ten closest agenda items, or you pick a whole meeting.
2. Those minutes, and your question, are sent to OpenAI when you press the button. Nothing
   is sent before that. OpenAI says it does not train its models on this text, and that it
   keeps safety logs for up to 30 days.
3. The model replies with short points. Each has the number of an agenda item and a quote
   from it.
4. Ordinary code checks each point. It copies the council, date, title and link from the
   saved record. It removes a point if the quoted words are not in that item, or if the
   point contains a link or a date that is not in the record.

If the minutes that were found don't answer the question, the app says so. When it reads a
whole meeting, it names any item it has no checked summary for.

These checks show that the quoted words are in the minutes. They cannot show that the words
support the point, so open the source and read it.

The model is set in `config.py`, and is `gpt-6-luna` for now.

## Updating the minutes

Run step 6 again, then restart the app. To rebuild the search from the minutes you already
have, without collecting them again:

```
python -m modules.rebuild --saved
```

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

## Using the results with care

Minutes are public records and name real people. Always check the council's own page
before relying on anything shown here.
