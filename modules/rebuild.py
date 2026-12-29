"""Collect the minutes and build the search index with one command.

Run from the project folder with:

    python -m modules.rebuild

To skip collecting and use the minutes already saved in data/, run:

    python -m modules.rebuild --saved
"""

import argparse
import sys

from modules import collector, search


def main(arguments: list[str] | None = None) -> int:
    """Return 0 if everything worked, or 1 if any part failed."""
    parser = argparse.ArgumentParser(description="Collect the minutes and build the search index.")
    parser.add_argument(
        "--saved", action="store_true", help="use the minutes already saved, without collecting"
    )
    options = parser.parse_args(arguments)

    result = 0 if options.saved else collector.main()

    print("\nBuilding the search index")
    try:
        totals = search.build_index()
    except (OSError, ValueError) as error:
        print(f"  Could not build the index: {error}")
        return 1
    print(f"  Ready: {totals['items']} agenda items can be searched")

    if result:
        print(
            "  Some meetings could not be collected. Earlier copies were used where there were any"
        )
    return result


if __name__ == "__main__":
    sys.exit(main())
