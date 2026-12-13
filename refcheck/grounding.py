"""The hallucination firewall: a quote counts only if it is really printed in the PDF."""
import re
import threading
import unicodedata

import pymupdf
from rapidfuzz import fuzz

PDF_LOCK = threading.RLock()  # PyMuPDF must not run in two threads at once
CUT = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\]|\[…\])\s*")


def letters(s):
    """Letters and digits only, so spacing, hyphens, ligatures and quote marks never matter.

    Greek symbols are skipped: PDFs and models often lose them, and the user sees the original page anyway.
    """
    return "".join(c for c in unicodedata.normalize("NFKD", s).lower()
                   if c.isalnum() and not unicodedata.name(c, "").startswith("GREEK"))


def numbers(s):
    """Numbers that carry meaning: '1,000' -> '1000', '35%' -> '35'. Not 'Table 3', and not the 0 and 1 of formulas."""
    s = re.sub(r"\b(?:Sec|Section|Table|Tab|Fig|Figure|Eq|Equation|Ch|Chapter|Appendix)s?\.?\s*\(?[A-Z]?\d+(?:\.\d+)*", "", s)
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", unicodedata.normalize("NFKC", s))
    return set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", s)) - {"0", "1"}


def is_scan(letters_per_page):
    """Most pages are pictures without text behind them."""
    return sum(n < 50 for n in letters_per_page) * 2 > len(letters_per_page)


class PaperText:
    """All letters of a PDF in reading order, each with its page and box."""

    def __init__(self, path):
        chars, self.where, self.starts = [], [], []
        with PDF_LOCK, pymupdf.open(path) as doc:
            for page in doc:
                self.starts.append(len(chars))
                for block in page.get_text("rawdict")["blocks"]:
                    for line in block.get("lines", []):
                        for span in line["spans"]:
                            for c in span["chars"]:
                                for x in letters(c["c"]):
                                    chars.append(x)
                                    self.where.append((page.number + 1, c["bbox"]))
        self.text = "".join(chars)
        ends = [*self.starts[1:], len(chars)]
        self.scanned = is_scan([e - s for s, e in zip(self.starts, ends)])

    def boxes(self, start, end):
        out = []
        for page, (x0, y0, x1, y1) in self.where[start:end]:
            r = out[-1]["rect"] if out and out[-1]["page"] == page else None
            if r and abs((r[1] + r[3]) / 2 - (y0 + y1) / 2) < 4 and x0 > r[0] - 2:
                r[:] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)]
            else:
                out.append({"page": page, "rect": [x0, y0, x1, y1]})
        for b in out:
            b["rect"] = [round(v, 1) for v in b["rect"]]
        return out

    def find(self, part, page=None):
        """(start, end, match) for one unbroken passage, or None."""
        want = letters(part)
        if len(want) < 12:  # too short to prove anything
            return None
        near = self.starts[page - 1] if page and 1 <= page <= len(self.starts) else 0
        at = self.text.find(want, near)
        if at < 0:
            at = self.text.find(want)
        if at >= 0:
            return at, at + len(want), "exact"
        if len(want) < 30 or len(want) > len(self.text):
            return None
        hit = fuzz.partial_ratio_alignment(want, self.text, score_cutoff=92)
        if not hit:
            return None
        # a near match must not hide a changed number
        if re.findall(r"\d+", want) != re.findall(r"\d+", self.text[hit.dest_start:hit.dest_end]):
            return None
        return hit.dest_start, hit.dest_end, "approximate"

    def locate(self, quote, page=None):
        """{page, match, boxes} if every part of the quote is in the PDF, else None."""
        parts = [p for p in CUT.split(quote) if letters(p)]
        found = [self.find(p, page) for p in parts]
        if not found or None in found:
            return None
        return {"page": self.where[found[0][0]][0],
                "match": "exact" if all(f[2] == "exact" for f in found) else "approximate",
                "boxes": [b for s, e, _ in found for b in self.boxes(s, e)]}


def ground(answer, paper, claim, kind="factual"):
    """Keep only quotes that exist, and never let a verdict stand without one."""
    if paper.scanned:
        # Nothing to compare a quote with. Show the pages Claude named, and never call it supported.
        pages = len(paper.starts)
        seen = [{**q, "claimed_page": q.get("page"), "page": min(max(q.get("page") or 1, 1), pages),
                 "match": "unchecked", "boxes": []} for q in answer["evidence"]]
        return {"verdict": "unverified", "model_verdict": answer["verdict"], "reason": answer["reason"],
                "evidence": seen, "dropped": [], "look_closer": []}
    kept, dropped = [], []
    for q in answer["evidence"]:
        spot = paper.locate(q["quote"], q.get("page"))
        (kept if spot else dropped).append({**q, "claimed_page": q.get("page"), **spot} if spot else q)
    verdict = answer["verdict"]
    if verdict != "not_found" and not kept:
        verdict = "unverified"
    flags = []
    if dropped:
        flags.append(f"{len(dropped)} quote(s) not found in the PDF and discarded")
    if any(k["match"] == "approximate" for k in kept):
        flags.append("a quote matches only approximately")
    if verdict == "supported" and kind == "factual":
        missing = numbers(claim) - set().union(*(numbers(k["quote"]) for k in kept))
        if missing:
            flags.append("numbers in the claim but not in the quotes: " + ", ".join(sorted(missing)))
    return {"verdict": verdict, "model_verdict": answer["verdict"], "reason": answer["reason"],
            "evidence": kept, "dropped": dropped, "look_closer": flags}
