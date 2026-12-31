"""Hold the paid scoring to one round.

The project owner agreed to one round, up to the limit in budget.py. A round is one set of
answers and one judge, each with settings that never change. Before the first request is sent,
the settings are written beside the total in spending.json, and then the number of results as
they arrive. The same settings can carry on or try again after a lost connection. A run that
would start again with others is refused, even if the results have been moved or deleted.

This stops mistakes. It can't stop someone who deletes both the results and spending.json, or
who uses a second copy of the project. README.md says so.
"""

from pathlib import Path

from scoring.budget import SPENDING_FILE, read_spending, save_spending
from scoring.results import ASK_FIRST, Entry, SavedResults, read_json

# The files that hold paid results. Any of them shows that money has been spent.
PAID_FILES = ("answers.json", "judge_*.json")


class RoundResults(SavedResults):
    """Saved results for one part of the round, "answers" or "judge"."""

    def __init__(self, part: str, path: Path, settings: dict[str, str]) -> None:
        super().__init__(path, settings)
        self.part = part
        if not SPENDING_FILE.exists():
            if any(any(SPENDING_FILE.parent.glob(name)) for name in PAID_FILES):
                raise ValueError(
                    f"{SPENDING_FILE} is missing, but there are paid results beside it, so the "
                    f"total spent is not known. Put the file back. {ASK_FIRST}"
                )
            return
        started = read_json(SPENDING_FILE).get(part)
        if started is None:
            return
        changed = [name for name in settings if started["settings"].get(name) != settings[name]]
        if changed:
            raise ValueError(
                f"The {part} part of the round was started with different "
                f"{' and '.join(changed)}. {ASK_FIRST}"
            )
        if len(self.entries) < started["results"]:
            raise ValueError(
                f"{started['results']} results were paid for, but {path} holds "
                f"{len(self.entries)}. Put the file back. {ASK_FIRST}"
            )

    def add(self, name: str, entry: Entry) -> None:
        """Keep one result, and write down how many there are."""
        super().add(name, entry)
        self.start()

    def start(self) -> None:
        """Write down the settings and the number of results. Do this before any request."""
        started = {"settings": self.settings, "results": len(self.entries)}
        save_spending(read_spending(), SPENDING_FILE, {self.part: started})
