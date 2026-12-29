"""Settings for the AI model. The key is read from the .env file, which is never uploaded."""

import os

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

# The final choice of model waits for the scores in step 6. To try another one without
# changing this file, add a line such as LLM_MODEL=gpt-6.1-terra to .env.
LLM_MODEL = os.environ.get("LLM_MODEL") or "gpt-6-luna"
