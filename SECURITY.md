# Security Notes

## Dependency scanning

Run before every release:

```bash
pip install -r requirements-dev.txt
pip-audit -r requirements.txt
```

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

**Review trigger:** re-evaluate if the app ever switches to `HttpClient`/server mode,
or when a patched ChromaDB release ships (upgrade immediately at that point).
