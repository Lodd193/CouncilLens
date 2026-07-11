import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY", "")

LLM_MODEL = "claude-sonnet-4-6"
EMBED_MODEL = "voyage-3-lite"
CHROMA_PATH = "chroma_db"
COLLECTION_NAME = "council_minutes"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
TOP_K = 6

MODERNGOV_BASE = "https://sandwell.moderngov.co.uk"
