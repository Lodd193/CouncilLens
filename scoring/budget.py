"""Keep the spending on scoring under a limit that the code itself enforces.

Before a request is sent, the most it could cost is written down as spent. When the reply
comes, that is replaced with the real cost. If the reply never comes, it stays, because
OpenAI may still charge for it. The total is kept in a file, so it covers every run.
"""

import json
from pathlib import Path
from typing import Any

import openai

from modules import answers
from scoring.results import SCORING_DIR, read_json, write_json

SPENDING_FILE = SCORING_DIR / "spending.json"
LIMIT_DOLLARS = 1.60

# Dollars for a million tokens, in and out. Read on 29 December 2026:
# https://developers.openai.com/api/docs/pricing
PRICES = {"gpt-6-luna": (0.10, 0.50), "gpt-6.1-terra": (1.00, 5.00)}
# Room for what OpenAI adds around a request, beyond the text that is counted.
EXTRA_TOKENS = 1_000


class StopScoringError(Exception):
    """No more requests should be sent. The results so far are kept."""


def cost(model: str, tokens_in: int, tokens_out: int) -> float:
    """Return what these tokens cost, in dollars. Discounts are ignored."""
    price_in, price_out = PRICES[model]
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def read_spending(path: Path = SPENDING_FILE) -> float:
    """Return the dollars spent on scoring so far."""
    return float(read_json(path)["dollars"]) if path.exists() else 0.0


def save_spending(dollars: float, path: Path) -> None:
    """Write down the dollars spent on scoring so far."""
    write_json(path, {"dollars": dollars})


class LimitedModel:
    """Passes requests to a model until the spending limit is close."""

    def __init__(
        self,
        name: str,
        model: answers.LanguageModel,
        path: Path = SPENDING_FILE,
        limit: float = LIMIT_DOLLARS,
    ) -> None:
        if name not in PRICES:
            raise ValueError(f"the price of {name} is not known, so its cost cannot be limited")
        self.name, self.model, self.path, self.limit = name, model, path, limit
        self.input_tokens = self.output_tokens = 0

    def ask(self, instructions: str, content: dict[str, Any], schema: answers.Schema) -> object:
        """Send a request, or raise StopScoringError if it could go over the limit."""
        # A token is never less than one byte, so the bytes are the most it could be.
        sent = instructions + json.dumps(content, ensure_ascii=False) + json.dumps(schema)
        most = cost(self.name, len(sent.encode("utf-8")) + EXTRA_TOKENS, answers.MAX_REPLY_TOKENS)
        spent = read_spending(self.path)
        if spent + most > self.limit:
            raise StopScoringError(
                f"${spent:.2f} is spent. The next request could cost ${most:.2f}, "
                f"which would pass the limit of ${self.limit:.2f}."
            )
        save_spending(spent + most, self.path)
        before = self.model.input_tokens, self.model.output_tokens
        try:
            return self.model.ask(instructions, content, schema)
        except answers.AnswerError as error:
            cause = error.__cause__
            # OpenAI turned it down before doing any work: a wrong key, or an account limit.
            # There is nothing to pay, and the next request would fail in the same way.
            if isinstance(cause, openai.APIStatusError) and cause.status_code < 500:
                save_spending(spent, self.path)
                raise StopScoringError(str(error)) from error
            raise
        finally:
            tokens_in = self.model.input_tokens - before[0]
            tokens_out = self.model.output_tokens - before[1]
            if tokens_in or tokens_out:
                save_spending(spent + cost(self.name, tokens_in, tokens_out), self.path)
                self.input_tokens += tokens_in
                self.output_tokens += tokens_out
