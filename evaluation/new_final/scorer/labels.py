"""Does the page print a label for a value? A fixed rule on the truth alone. It never looks at what any reader returned.

A value counts as labelled if its label, or one of its other names in the truth, is printed next to it:
  1. in the same line, before the value ("The fee is Rs. 4,700."), if the wording has at least three letters;
  2. as the whole line just before it, or just after it for the role under a signature;
  3. as the heading of a table: every word of "row, column" is printed in a short line;
  4. or if the line just before it ends with a colon, whatever its wording is.
Everything else, such as the issuer's name at the top or the title of the page, has no printed label.
"""
import re

from evaluation.matcher import plain

SHORT = 7  # a line with this many words is running text, not a heading


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", plain(text))


def _holds(line: list[str], wanted: list[str]) -> bool:
    return any(line[i:i + len(wanted)] == wanted for i in range(len(line) - len(wanted) + 1))


def has_printed_label(value: dict, page_text: list[str]) -> bool:
    if "printed_label" in value:  # the public receipts say it themselves
        return value["printed_label"]
    names = [w for n in (value["label"].removeprefix("Signed, "), *value.get("names", ())) if (w := _words(n))]
    lines, text = [_words(line) for line in page_text], _words(value["text"])
    for i, line in enumerate(lines):
        for at in (n for n in range(len(line) - len(text) + 1) if line[n:n + len(text)] == text):
            if any(sum(map(len, name)) >= 3 and _holds(line[:at], name) for name in names):
                return True
            if line != text:
                continue
            if i and (lines[i - 1] in names or page_text[i - 1].rstrip().endswith(":")) or i + 1 < len(lines) and lines[i + 1] in names:
                return True
    headings = {w for line in lines if len(line) < SHORT for w in line}
    table = value["kind"] == "number" and any(set(name) <= headings for name in names)
    return table and not _holds([w for line in lines if len(line) >= SHORT for w in line], text)


def copied_line(label: str, value: str, page_text: list[str]) -> bool:
    """Is one printed line exactly this label followed by this value, such as "Answer booklet: front page"? Every character of
    the value must be the same. The label needs a letter, so that two cells of a table are never a label and its value."""
    label, value = plain(label).strip(" .:|-"), plain(value).strip(" .,;")
    if not value or not any(map(str.isalpha, label)):
        return False
    for line in map(plain, page_text):
        # A space must follow, or "at 9 | 15 am" would be a copy of "at 9:15 am"
        if line.startswith(label) and (rest := re.fullmatch(r"\s?[:.|]?\s+(.+)", line[len(label):])) and rest[1].strip(" .,;") == value:
            return True
    return False


def mark(truth: dict) -> dict:
    """Writes the answer into every value, for the scoring."""
    for value in truth["values"]:
        value["printed_label"] = has_printed_label(value, truth["page_text"])
    return truth
