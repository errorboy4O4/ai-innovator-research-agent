"""Parse research-pack markdown files into Document objects."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from pathlib import Path

from .models import Document

logger = logging.getLogger(__name__)

# Front matter is "key: value" lines (blank lines, # comments and lists allowed), so a
# missing closing --- cannot swallow the body up to the next horizontal rule.
_FRONT_MATTER_RE = re.compile(
    r"\A---[ \t]*\n((?:[ \t]*(?:[\w-]+[ \t]*:.*|#.*|-[ \t]+.*)?\n)*?)---[ \t]*(?:\n|\Z)"
)
REQUIRED_FIELDS = ("source", "published", "type")


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    return value


def parse_front_matter(text: str) -> dict[str, str]:
    """Extract YAML-like front matter between --- delimiters."""
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        raise ValueError("Missing front matter (expected 'key: value' lines between --- lines)")

    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, colon, value = line.partition(":")
        if colon and not key.strip().startswith(("#", "-")):
            fields[key.strip()] = _unquote(value.strip())
    return fields


def parse_date(date_str: str) -> date:
    """Parse a date string in YYYY-MM-DD format."""
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError as e:
        raise ValueError(f"Cannot parse date '{date_str}' (expected YYYY-MM-DD)") from e


def extract_body(text: str) -> str:
    """Return everything after the closing --- of front matter."""
    match = _FRONT_MATTER_RE.match(text)
    return text[match.end() :].strip() if match else text


def load_document(filepath: Path, doc_id: str, as_of: date) -> Document:
    """Load a single markdown file into a Document. Errors name the file."""
    try:
        text = filepath.read_text(encoding="utf-8-sig")
        front = parse_front_matter(text)
        for key in REQUIRED_FIELDS:
            if not front.get(key):
                raise ValueError(f"missing front-matter field '{key}'")
        published = parse_date(front["published"])
    except UnicodeDecodeError as e:
        raise ValueError(f"{filepath.name}: not a UTF-8 text file ({e.reason})") from e
    except ValueError as e:
        raise ValueError(f"{filepath.name}: {e}") from e

    return Document(
        id=doc_id,
        filename=filepath.name,
        source=front["source"],
        url=front.get("url", ""),
        published=published,
        doc_type=front["type"],
        body=extract_body(text),
        age_days=(as_of - published).days,
    )


def load_research_pack(pack_dir: Path, as_of: date) -> list[Document]:
    """Load all .md files from a directory, sorted by filename for stable IDs."""
    # Compare names in lower case, so IDs do not depend on the operating system.
    files = sorted(
        (p for p in pack_dir.glob("*.md") if p.is_file()), key=lambda p: (p.name.lower(), p.name)
    )
    if not files:
        raise FileNotFoundError(f"No .md files found in {pack_dir}")

    docs = []
    for i, filepath in enumerate(files, start=1):
        doc = load_document(filepath, f"S{i}", as_of)
        logger.info(
            "Loaded %s: %s (%s, age %d days)", doc.id, doc.filename, doc.doc_type, doc.age_days
        )
        if doc.age_days < 0:
            logger.warning("%s: %s is dated after the as-of date", doc.id, doc.filename)
        docs.append(doc)
    return docs


def check_not_future_dated(docs: list[Document], as_of: date) -> None:
    """A brief "as of" a date must not use documents published after it."""
    late = [d for d in docs if d.published > as_of]
    if late:
        latest = max(d.published for d in late)
        raise ValueError(
            f"{len(late)} of {len(docs)} documents are dated after the as-of date {as_of} "
            f"({', '.join(d.filename for d in late[:3])}{', ...' if len(late) > 3 else ''}). "
            f"Use --as-of {latest} or later, or remove them from the pack."
        )
