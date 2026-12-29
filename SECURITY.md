# Security Notes

## Dependency scanning

Run before every release:

```bash
pip install -r requirements-dev.txt
pip-audit -r requirements.txt
```

## The AI model

- The OpenAI key is read from `.env`, which is not uploaded.
- Minutes are sent as content, separate from the instructions. The model is given no tools,
  so it can only return text.
- Replies are shown as plain text. Sources and links come from the saved record, and any
  point that contains a link is removed.
- These defences have not been tried against a real model yet. Step 7 of `PLAN.md` tests
  them with planted instructions.

## Accepted risks

### chromadb 1.5.9 — PYSEC-2026-311 (not reachable)

`pip-audit` reports a pre-authentication code-injection vulnerability in ChromaDB's
**server HTTP API** (`/api/v2/.../collections` with `trust_remote_code=true`).

**Why this is accepted:**

- CouncilLens uses the **embedded** `chromadb.PersistentClient` (local, in-process).
  It does not run the Chroma server and exposes no HTTP API, so the vulnerable
  endpoint is never reachable.
- `trust_remote_code` is never set by this application.
- There is **no fixed version available** — 1.5.9 is the latest release on PyPI.

Checked again on 29 December 2026: `pip-audit` now also reports PYSEC-2026-3813, 3814 and
3815. All three concern access control on the same server, which this project does not run.

**Review trigger:** re-evaluate if the app ever switches to `HttpClient`/server mode,
or when a patched ChromaDB release ships (upgrade immediately at that point).

### pillow 12.3.0 and orjson 3.13.0 (not used directly)

Streamlit and ChromaDB install these packages. On 29 December 2026 `pip-audit` reported 43
issues in pillow, most of them fixed in 13.0.0, and 4 in orjson with no fix listed.

**Why this is accepted for now:**

- CouncilLens never opens images, which is what pillow is for.
- CouncilLens does not call orjson itself.
- Streamlit 1.57.0 does not allow pillow 13.

**Review trigger:** before the app goes online in step 9, or when Streamlit allows pillow 13.
