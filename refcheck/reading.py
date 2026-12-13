"""What Claude gets to read of a source: all of its text, or the pages of a long one that matter.

Sending a PDF costs about three times as much as its text, because every page is also sent as a picture.
"""
import math
import re

import pymupdf

from .grounding import PDF_LOCK, letters
from .textutil import norm

WHOLE = 40  # pages; anything longer is searched first
FIRST, SECOND = 25, 15  # pages of a long source read in the first and, if needed, the second round
MOST = 60  # pages a user may choose
MAX_BYTES = 22 * 10**6  # Claude accepts 32 MB per request, and encoding adds a third


def page_texts(path):
    with PDF_LOCK, pymupdf.open(path) as doc:
        return [p.get_text() for p in doc]


def garbled(texts):
    """Text that is there but not readable, because the PDF's fonts lack a proper alphabet."""
    words = " ".join(texts).split()
    proper = sum(len(w) > 1 and w.strip(".,;:()[]'\"“”‘’-–").replace("-", "").isalpha() for w in words)
    return len(words) > 200 and proper < 0.35 * len(words)


# common short words in English, German, French and Spanish; real prose is full of them, keyword lists are not
SMALL = set("""the of and a to in is for that with we as are on by this be it an from at or can which not was were
der die und den von zu das mit sich des auf ist im dem nicht ein eine als auch es an werden aus wird bei
le la les de des et en un une du est que pour dans par sur qui
el los las del y que por con para una""".split())


def filler(texts):
    """Most pages hold lists of unrelated keywords instead of prose: a placeholder, not the paper."""
    ratios = []
    for t in texts:
        words = re.findall(r"[^\W\d_]+", t.lower())
        if len(words) > 80:
            ratios.append(sum(w in SMALL for w in words) / len(words))
    return len(ratios) >= 2 and sum(r < 0.05 for r in ratios) > 0.6 * len(ratios)


def as_text(texts, numbers):
    return "\n".join(f"<page number=\"{n}\">\n{texts[n - 1].strip()}\n</page>" for n in numbers)


def cut(path, numbers):
    """A PDF with only these pages."""
    with PDF_LOCK, pymupdf.open(path) as doc, pymupdf.open() as out:
        for n in numbers:
            out.insert_pdf(doc, from_page=n - 1, to_page=n - 1)
        return out.tobytes(garbage=4, deflate=True, no_new_id=True)


def pictures(path, numbers):
    """A small PDF with only pictures of these pages, for scans and for text that is garbage anyway."""
    with PDF_LOCK, pymupdf.open(path) as doc, pymupdf.open() as out:
        for n in numbers:
            page = doc[n - 1]
            zoom = 1600 / max(page.rect.width, page.rect.height)
            image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY).tobytes("jpg", jpg_quality=80)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, stream=image)
        return out.tobytes(no_new_id=True)


def parse_pages(text, count):
    """'45-62, 110' -> [45, ..., 62, 110]. Empty text means no choice."""
    out = set()
    for part in filter(None, re.split(r"[,;\s]+", re.sub(r"\s*[-–—]\s*", "-", (text or "").strip()))):
        m = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", part)
        a, b = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
        if not 1 <= a <= b <= count:
            raise SystemExit(f"Write pages like 45-62, 110. This PDF has pages 1 to {count}.")
        out.update(range(a, min(b, a + MOST) + 1))
    if len(out) > MOST:
        raise SystemExit(f"Choose at most {MOST} pages at a time.")
    return sorted(out)


def spans(numbers):
    """[1, 2, 3, 7] -> '1–3, 7'"""
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}–{b}" if b > a else str(a) for a, b in out)


# ---------- finding the right pages of a long source ----------
def listings(texts):
    """Pages (from 1) with the table of contents or the index: many lines that end in different page numbers."""
    edge, out = max(5, min(30, len(texts) // 10)), set()
    for n, text in enumerate(texts, 1):
        if edge < n <= len(texts) - edge:
            continue
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        ends = [int(m[1]) for l in lines if (m := re.search(r"(?:^|[\s,])(\d{1,4})$", l))]
        if len(ends) >= 10 and len(ends) > 0.25 * len(lines) and len(set(ends)) > 0.6 * len(ends):
            out.add(n)
    return out


def outline(path, texts, most=40000):
    """The contents of a book, from its bookmarks and its printed contents pages."""
    with PDF_LOCK, pymupdf.open(path) as doc:
        marks = [f"{'  ' * (level - 1)}{title}" for level, title, _ in doc.get_toc()]
    front = [texts[n - 1].strip() for n in sorted(listings(texts)) if n <= 30]
    return "\n".join([*marks, *front])[:most]


def sections(path, texts, title):
    """Pages (from 1) that belong to a section: where it starts, and where it is the running head."""
    want = letters(re.sub(r"^\W*(?:chapter\s+)?[\dA-Z]?[\d.]*\s+", "", title, flags=re.I))
    if len(want) < 4:
        return []
    with PDF_LOCK, pymupdf.open(path) as doc:
        toc = doc.get_toc()
    for i, (level, name, page) in enumerate(toc):
        if page > 0 and letters(name).endswith(want):
            end = next((p for l, _, p in toc[i + 1:] if l <= level), page + 8)
            return list(range(page, min(max(end, page + 1), page + 8, len(texts)) + 1))
    skip = listings(texts)
    hits = [n for n, t in enumerate(texts, 1) if n not in skip
            and any(letters(l).strip("0123456789") == want for l in t.splitlines() if len(l) < 160)]
    return sorted({n + d for n in hits[:8] for d in (0, 1) if n + d <= len(texts)})


def rank(path, texts, plan):
    """Pages from best to worst for one claim. plan: {sections, terms}"""
    skip = listings(texts)
    pages = ["" if n in skip else f" {norm(t)} " for n, t in enumerate(texts, 1)]
    score = [0.0] * len(pages)
    for term in {norm(t) for t in plan["terms"]} - {""}:
        found = [p.count(f" {term} ") + p.count(f" {term}s ") for p in pages]
        df = sum(f > 0 for f in found)
        if df:
            weight = math.log(1 + len(pages) / df) * (1.5 if " " in term else 1)
            score = [s + weight * math.sqrt(min(f, 4)) for s, f in zip(score, found)]
    best = max(score, default=0) or 1
    for title in plan["sections"]:
        for n in sections(path, texts, title):
            score[n - 1] += best * 0.5
    return [i + 1 for i in sorted(range(len(pages)), key=lambda i: -score[i]) if score[i] > 0]


def pick(ranked, budget, taken=()):
    """Take turns between the claims, so every claim gets its best pages."""
    out, depth = set(), 0
    while len(out) < budget and any(depth < len(r) for r in ranked):
        for r in ranked:
            if depth < len(r) and r[depth] not in taken and len(out) < budget:
                out.add(r[depth])
        depth += 1
    return sorted(out)
