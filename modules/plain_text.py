"""Leave out what a reader could not see on the council's page.

Text can hold more than it shows: notes hidden in the page's code, and characters that take
up no space. A model would read them, but a reader comparing it with the council's page would
not find them. The collector uses this on the minutes, and the app on the model's points.
"""

import re
import unicodedata

from bs4 import BeautifulSoup, Tag
from bs4.element import PreformattedString

# Web browsers never show what these hold.
HIDDEN_TAGS = ["script", "style", "template", "noscript", "title"]
HIDING_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all"
    r"|(?:opacity|font-size)\s*:\s*0*\.?0+(?:[a-z%]*)\s*(?:!important\s*)?(?:;|$)",
    re.IGNORECASE,
)

# Characters with nothing to see that Unicode does not list as formatting (Cf): the marks that
# choose between two forms of a letter, which can be used to carry a hidden message.
FORM_MARKS = re.compile("[\ufe00-\ufe0f\U000e0100-\U000e01ef]")

# Wide, narrow and styled forms of ordinary letters and digits, such as "\uff11" for "1".
LOOKALIKES = ("<wide>", "<narrow>", "<font>")


def is_hidden(tag: Tag) -> bool:
    """Return True if a web browser would not show this part of a page.

    It cannot tell if text is hidden by the page's own style sheet, or by its colour.
    """
    style = re.sub(r"/\*.*?\*/", "", str(tag.get("style", "")))
    return tag.name in HIDDEN_TAGS or tag.has_attr("hidden") or bool(HIDING_STYLE.search(style))


def remove_hidden_parts(soup: BeautifulSoup) -> int:
    """Take the parts that are not shown out of a page. Return how many held some text."""
    # Comments and similar notes. Changing one's text would turn it into ordinary text.
    hidden = [note for note in soup.find_all(string=True) if isinstance(note, PreformattedString)]
    count = sum(bool(note.extract().strip()) for note in hidden)
    for tag in soup.find_all(is_hidden):
        # If it was inside another hidden part it is empty by now, so it is not counted again.
        count += bool(tag.get_text(strip=True) or tag.string)
        tag.decompose()
    return count


def is_invisible(character: str) -> bool:
    """Return True for a character that takes up no space and is not a space or line break."""
    kind = unicodedata.category(character)
    unseen = kind == "Cf" or (kind == "Cc" and not character.isspace())
    return unseen or bool(FORM_MARKS.match(character))


def plain_character(character: str) -> str:
    """Return the ordinary form of a look-alike letter or digit, and nothing if it is unseen.

    Joined letters, such as "\ufb01", are split. Fractions and raised digits are left alone,
    because the ordinary form of "5½" is "51⁄2", which reads as another number.
    """
    if is_invisible(character):
        return ""
    form = unicodedata.decomposition(character).split(" ")[0]
    if form in LOOKALIKES or (form == "<compat>" and character.isalpha()):
        return unicodedata.normalize("NFKC", character)
    return character


def visible_text(text: str) -> str:
    """Return a text without unseen characters or look-alike letters and digits."""
    if text.isascii() and text.isprintable():
        return text
    return unicodedata.normalize("NFC", "".join(map(plain_character, text)))


def count_invisible(text: str) -> int:
    """Return how many characters in a text cannot be seen."""
    return sum(map(is_invisible, text))
