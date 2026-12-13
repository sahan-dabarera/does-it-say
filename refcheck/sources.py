"""The sources tab: every reference with its PDF, what is missing, and what needs a decision."""
from . import engine, freepdf, library, reading, review, webpage
from .project import read_json
from .report import find_link

# Measured on this app's own runs with Opus on a Pro plan: 890,000 tokens used 33% of a 5-hour window.
PERCENT_PER_1000_TOKENS = 0.037
CHARS_PER_TOKEN, TOKENS_PER_PICTURE_PAGE, TOKENS_PER_CITATION = 2.3, 1800, 400


def estimate(saved, citations):
    """Percent of a 5-hour window that checking this source takes."""
    file = saved.get("file")
    if not file:
        return 0
    chosen = len(saved.get("read_pages") or [])
    if file["scanned"]:
        tokens = (chosen or file["pages"]) * TOKENS_PER_PICTURE_PAGE
    else:
        whole = file["pages"] <= reading.WHOLE
        pages = chosen or (file["pages"] if whole else reading.FIRST + reading.SECOND)
        tokens = file["chars"] * min(1, pages / file["pages"]) / CHARS_PER_TOKEN + (0 if whole or chosen else 14000)
    return round((tokens + 1500 + citations * TOKENS_PER_CITATION) / 1000 * PERCENT_PER_1000_TOKENS, 2)


def status_of(ref, file, problem, unavailable=False):
    if file:
        return "hand" if problem else "ready"
    return "hand" if ref["manual"] or unavailable else "missing"


def load(project):
    library.add_missing_facts(project)
    _, refs, cites, claims = review.state(project)
    places, same = library.folders(project), library.duplicates(refs)
    rows = []
    for r in refs:
        n = r["number"]
        folder, saved = places.get(library.identity(r), (None, {}))
        file = saved.get("file")
        mine, worded = [c for c in cites if c["reference"] == n], [c for c in claims if c["reference"] == n]
        problem = library.why_not(saved)
        rows.append({
            "number": n, "title": r.get("title") or r["raw"], "authors": r.get("authors") or [], "year": r.get("year"),
            "venue": r.get("venue"), "doi": r.get("doi"), "link": find_link(r), "manual": r["manual"],
            "status": status_of(r, file, problem, saved.get("unavailable")),
            "unavailable": bool(saved.get("unavailable")) and not file, "page_link": webpage.suggest(r),
            "web": (file or {}).get("web"), "problem": problem,
            "free": None if file else saved.get("free"), "can_free": bool(r.get("doi") or freepdf.arxiv_number(r)),
            "citations": len(mine),
            "checked": up_to_date(folder, saved, mine, worded), "same_as": same.get(n, []),
            "file": {k: file.get(k) for k in ("name", "original_name", "pages", "scanned", "matched_by")} if file else None,
            "percent": estimate(saved, len(mine)), "read_pages": reading.spans(saved.get("read_pages") or []),
            "long": bool(file and (file["pages"] > reading.WHOLE or file["scanned"]))})
    numbers = {r["number"] for r in refs}
    scan = read_json(project.data / "scan.json", {"questions": []})
    return {"rows": rows, "usage": engine.last_usage(),
            "questions": [{**q, "name": q["file"].split("/")[-1], "likely": [x for x in q["likely"] if x["number"] in numbers]}
                          for q in scan["questions"] if (project.dir / q["file"]).exists()],
            "aside": sorted(f"_unmatched/{f.name}" for f in project.unmatched.glob("*.pdf"))}


def up_to_date(folder, saved, cites, claims):
    return bool(cites) and review.up_to_date(review.finished(folder, saved), saved, cites, claims)


def counts(project):
    """The short line on the home page."""
    if not project.ready:
        return None
    rows = load(project)["rows"]
    items = review.load(project)["items"]
    return {"sources": len(rows), **{s: sum(r["status"] == s for r in rows) for s in ("ready", "missing", "hand")},
            "citations": len(items), "reviewed": sum(i["reviewed"] for i in items),
            "pdfs": sum(bool(r["file"]) for r in rows)}
