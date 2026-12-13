"""Small text helpers shared by every stage."""
import re
import unicodedata

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>{}|\\^`]+", re.I)


def fold(s):
    """Strip accents: Åström -> Astrom."""
    s = (s or "").replace("ß", "ss").replace("ø", "o").replace("Ø", "O").replace("ł", "l").replace("Ł", "L")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s):
    """Lowercase ASCII words only, so accents, case and punctuation never matter."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", fold(s).lower()).split())


def clean_doi(s):
    if not s:
        return None
    m = DOI_RE.search(s)
    if not m:
        return None
    doi = m.group(0).rstrip(".,;:'")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1].rstrip(".,;")
    return doi.lower()


def surname(author):
    """'Åström, Karl J.' or 'Karl J. Åström' -> 'Åström'."""
    author = (author or "").strip()
    if "," in author:
        return author.split(",")[0].strip()
    return author.split()[-1] if author.split() else ""


def has_words(needle, haystack):
    """True if the normalised needle occurs in haystack on word boundaries."""
    n = norm(needle)
    return bool(n) and f" {n} " in f" {norm(haystack)} "


_ABBR = re.compile(
    r"(?:\b(?:al|e\.g|i\.e|cf|vs|etc|Fig|Figs|Eq|Eqs|Sec|Ch|Tab|Ref|Refs|No|Vol|pp|approx|resp|Dr|Prof|St)|\b[A-Z])\.$")


def sentence_spans(text):
    """Return (start, end) offsets of the sentences in text."""
    spans, start = [], 0
    for m in re.finditer(r"[.!?][\"”’)]*\s+(?=[\"“‘(•]?[A-Z0-9•])", text):
        if _ABBR.search(text[start:m.start() + 1]):
            continue
        spans.append((start, m.end()))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans
