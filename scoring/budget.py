"""Keep the spending on scoring under a limit that the code itself enforces.

Before a request is sent, the most it could cost is written down as spent. When the reply
comes, that is replaced with the real cost. If the reply never comes, the run stops. The
amount stays written down unless it is certain that OpenAI did no work, because OpenAI may
still charge for it. The total is kept in a file, so it covers every run.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx2
import openai

from modules import answers
from scoring.results import SCORING_DIR, read_json, write_json

SPENDING_FILE = SCORING_DIR / "spending.json"
LIMIT_DOLLARS = 1.60

# Dollars for a million tokens, in and out. Read on 29 December 2026:
# https://developers.openai.com/api/docs/pricing
PRICES = {"gpt-6-luna": (0.10, 0.50), "gpt-6.1-terra": (1.00, 5.00)}
# OpenAI keeps a copy of each long request for 30 minutes, and charges this much more for the
# text it copies. All of it is counted as copied, so the real cost can be lower. Read the same day:
# https://developers.openai.com/api/docs/guides/prompt-caching
COPYING = 1.25
# Room for what OpenAI adds around a request, beyond the text that is counted.
EXTRA_TOKENS = 1_000
# The refusals that cost nothing. Each is about who is asking or what they may use, so it is given
# before a model reads the request. That is our reading of the causes OpenAI lists. The page does
# not say what is charged. Read on 31 December 2026, from a copy saved on 27 December:
# https://developers.openai.com/api/docs/guides/error-codes
# 400 is left out, because it has many causes and some could come after a model has started.
REFUSALS = {
    401: "the key is wrong, or can't be used from here",
    403: "the country is not supported, or the key may not use this model",
    404: "there is no such model, or the project may not use it",
    429: "too many requests, no credit left, or a spending limit has been reached",
}


class StopScoringError(Exception):
    """No more requests should be sent. The results so far are kept."""


class RefusedError(StopScoringError):
    """The run stopped because of a request that is known to have cost nothing."""


def cost(model: str, tokens_in: int, tokens_out: int) -> float:
    """Return the most that these tokens can cost, in dollars. Discounts are ignored."""
    price_in, price_out = PRICES[model]
    return (tokens_in * price_in * COPYING + tokens_out * price_out) / 1_000_000


def most_for_request(
    model: str, instructions: str, content: dict[str, Any], schema: answers.Schema, reply: int
) -> float:
    """Return the most that one request can cost, if its reply runs to this many tokens."""
    # A token is never less than one byte, so the bytes are the most it could be.
    sent = instructions + answers.write_message(content) + json.dumps(schema)
    return cost(model, len(sent.encode("utf-8")) + EXTRA_TOKENS, reply)


def read_spending(path: Path = SPENDING_FILE) -> float:
    """Return the dollars spent on scoring so far."""
    if not path.exists():
        return 0.0
    dollars = float(read_json(path, "dollars")["dollars"])
    if not dollars >= 0:
        raise ValueError(f"{path} says that {dollars} dollars are spent, which can't be right")
    return dollars


def save_spending(dollars: float, path: Path, started: Mapping[str, object] | None = None) -> None:
    """Write down the dollars spent so far, and any part of the round that has started.

    What the file already says about the round is kept. rounds.py explains why.
    """
    saved = read_json(path) if path.exists() else {}
    write_json(path, {**saved, **(started or {}), "dollars": dollars})


def costs_nothing(cause: BaseException | None) -> bool:
    """Return True if OpenAI turned a request down at the door, or was never reached at all.

    Every other error is treated as charged, including a lost connection, a timeout, a fault at
    OpenAI and any refusal that is not in REFUSALS.
    """
    if isinstance(cause, openai.APIStatusError):
        return cause.status_code in REFUSALS
    # The connection was never made, so nothing was sent.
    never_reached = (httpx2.ConnectError, httpx2.ConnectTimeout)
    return isinstance(cause, openai.APIConnectionError) and isinstance(
        cause.__cause__, never_reached
    )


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
        self.reply_limit = model.reply_limit
        self.replied_as = ""

    def ask(self, instructions: str, content: dict[str, Any], schema: answers.Schema) -> object:
        """Send a request, or raise StopScoringError if it could go over the limit.

        It also stops if no reply comes, as with a lost connection or a wrong key. The next
        request would fail in the same way, and a failure like that says nothing about the
        model. A reply that can't be used is different: it is a result, and the run goes on.
        """
        # A message that is too long raises an error here, so nothing is written down as spent.
        most = most_for_request(self.name, instructions, content, schema, self.reply_limit)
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
            if self.model.input_tokens > before[0]:  # there was a reply
                raise
            if costs_nothing(error.__cause__):
                save_spending(spent, self.path)
                raise RefusedError(f"{error} ({error.detail()})") from error
            raise StopScoringError(f"{error} ({error.detail()})") from error
        finally:
            tokens_in = self.model.input_tokens - before[0]
            tokens_out = self.model.output_tokens - before[1]
            if tokens_in or tokens_out:
                save_spending(spent + cost(self.name, tokens_in, tokens_out), self.path)
                self.input_tokens += tokens_in
                self.output_tokens += tokens_out
                self.replied_as = self.model.replied_as
