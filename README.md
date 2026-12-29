# CouncilLens

CouncilLens searches the published minutes of council meetings. Type a question or a few
words, and it lists the closest agenda items with their council, date and a link to the
council's own page.

It is being built in steps. For now it covers the Cabinet meetings of Sandwell and
Wolverhampton councils and shows matching minutes only. Written answers from an AI model
come next. The steps are in [PLAN.md](PLAN.md).

AI tools helped to build this project.

## What you need

- Python 3.10 or later
- About 1 GB of free disk space
- No keys, accounts or payments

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
  and its built-in model, `all-MiniLM-L6-v2`, which runs on your computer. Your questions
  are not sent anywhere.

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

The tests use invented minutes and need no internet.

## Using the results with care

Minutes are public records and name real people. Always check the council's own page
before relying on anything shown here.
