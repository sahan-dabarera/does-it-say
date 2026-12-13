"""Find each reference's DOI and check its details against public records.

Only bibliographic details (title, authors, year, DOI) are ever sent out.
A match counts as verified only if title, first author and year all agree.

Statuses: verified, incomplete (nothing disagrees, but the record lacks a field), preprint (only the
year differs because the record is the arXiv version), check (something disagrees), not_found, error.
"""
import re
import time

import httpx
from rapidfuzz import fuzz

from .textutil import clean_doi, has_words, norm, surname

CSL = "application/vnd.citationstyles.csl+json"


class Web:
    def __init__(self):
        self.http = httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "refcheck/0.1"})

    def get(self, url, **kw):
        """JSON for a page, None if it does not exist. Raises on anything else."""
        for attempt in range(4):
            try:
                r = self.http.get(url, **kw)
            except httpx.TransportError:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404:
                return None
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()

    def by_doi(self, doi):
        d = self.get(f"https://doi.org/{doi}", headers={"Accept": CSL})
        return from_csl(d) if d else None

    def crossref(self, query):
        d = self.get("https://api.crossref.org/works", params={"query.bibliographic": query[:400], "rows": 5})
        return [from_csl(x) for x in d["message"]["items"]]

    def openalex(self, title):
        d = self.get("https://api.openalex.org/works",
                     params={"search": re.sub(r"[^\w\s-]", " ", title), "per_page": 5})
        return [{"title": w.get("title") or "", "year": [w["publication_year"]] if w.get("publication_year") else [],
                 "authors": [a["author"]["display_name"] or "" for a in w.get("authorships", [])],
                 "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                 "doi": clean_doi(w.get("doi")), "type": w.get("type"), "record": "OpenAlex"}
                for w in d["results"]]


def from_csl(d):
    def first(v):
        return (v[0] if v else "") if isinstance(v, list) else (v or "")
    title, sub = first(d.get("title")), first(d.get("subtitle"))
    years = {p["date-parts"][0][0] for k in ("issued", "published-print", "published-online", "published")
             if (p := d.get(k)) and p.get("date-parts") and p["date-parts"][0] and p["date-parts"][0][0]}
    people = d.get("author") or d.get("editor") or []
    return {"title": re.sub(r"<[^>]+>", "", f"{title}: {sub}" if sub and norm(sub) not in norm(title) else title),
            "authors": [f"{a['family']}, {a.get('given', '')}".rstrip(", ") if a.get("family")
                        else a.get("literal") or a.get("name") or "" for a in people],
            "year": sorted(int(y) for y in years), "venue": first(d.get("container-title")) or d.get("publisher"),
            "doi": clean_doi(d.get("DOI")), "type": d.get("type"), "record": "doi.org / Crossref"}


def compare(ref, rec):
    """Do title, first author and year agree? None means the record does not say."""
    if ref.get("title"):
        a, b = norm(ref["title"]), norm(rec["title"])
        short, long = sorted((a, b), key=len)
        title = fuzz.ratio(a, b) >= 92 or (len(short.split()) >= 3 and long.startswith(short + " "))
    else:
        title = len(norm(rec["title"]).split()) >= 3 and has_words(rec["title"], ref["raw"])
    lead = surname(rec["authors"][0]) if rec["authors"] else ""
    if ref.get("authors"):
        mine = norm(surname(ref["authors"][0]))
        author = bool(mine) and (mine == norm(lead) or has_words(mine, " ".join(rec["authors"][:1])))
    else:
        author = has_words(lead, ref["raw"])
    years = [ref["year"]] if ref.get("year") else [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", ref["raw"])]
    return {"title": title, "author": author if lead else None,
            "year": any(y in rec["year"] for y in years) if rec["year"] else None}


def judge(ref, rec, agree):
    if all(agree.values()):
        return "verified"
    if False not in agree.values():
        return "incomplete"
    if agree["title"] and agree["author"] and (rec["doi"] or "").startswith("10.48550/arxiv.") \
            and ref.get("year") and 0 < ref["year"] - min(rec["year"]) <= 3:
        return "preprint"
    return "check"


def describe(ref, rec, agree):
    notes = []
    if not agree["title"]:
        notes.append(f"Title on record: {rec['title']}")
    if agree["author"] is None:
        notes.append("The public record lists no author")
    elif not agree["author"]:
        notes.append(f"First author on record: {rec['authors'][0]}")
    if agree["year"] is None:
        notes.append("The public record lists no year")
    elif not agree["year"]:
        notes.append(f"Year on record: {', '.join(map(str, rec['year']))}"
                     + (f" (thesis says {ref['year']})" if ref.get("year") else ""))
    if (rec["doi"] or "").startswith("10.48550/arxiv.") and not all(agree.values()):
        notes.append("This record is the arXiv preprint; the published version may differ")
    return notes


def search(ref, web, notes, tried):
    """No usable DOI: search by title and keep the record that agrees best."""
    if ref.get("title"):
        query = " ".join([ref["title"], *(surname(a) for a in (ref.get("authors") or [])[:2]), str(ref.get("year") or "")])
    else:
        query = ref["raw"]
    best = None
    for how, find, q in (("crossref", web.crossref, query),
                         ("openalex", web.openalex, ref.get("title") or ref["raw"][:200])):
        try:
            found = find(q)
        except httpx.HTTPError as e:
            tried.append({"how": how, "query": q, "error": str(e)})
            continue
        tried.append({"how": how, "query": q, "found": found})
        for rec in found:
            agree = compare(ref, rec)
            rank = (sum(v is True for v in agree.values()), bool(rec["doi"]))
            if agree["title"] and (best is None or rank > best[0]):
                best = (rank, rec, agree)
        if best and best[0] == (3, True):
            break
    if best:
        _, rec, agree = best
        ok = all(agree.values())
        return {"status": "check" if notes else judge(ref, rec, agree), "doi": rec["doi"] if ok else None,
                "suggested_doi": rec["doi"], "record": rec, "agree": agree,
                "notes": notes + describe(ref, rec, agree), "tried": tried}
    failed = any("error" in t for t in tried)
    return {"status": "error" if failed else "not_found", "doi": None, "record": None, "agree": None, "tried": tried,
            "notes": notes + ["A lookup service failed; run lookup again." if failed
                              else "Not found in Crossref or OpenAlex."]}


def look_up(ref, web):
    """Return {status, doi, record, agree, notes, tried}."""
    tried, notes = [], []
    doi = ref.get("doi") or (f"10.48550/arxiv.{ref['arxiv'].lower()}" if ref.get("arxiv") else None)
    if doi:
        try:
            rec = web.by_doi(doi)
        except (httpx.HTTPError, ValueError) as e:
            return {"status": "error", "doi": doi, "record": None, "agree": None,
                    "notes": ["The DOI could not be checked; run lookup again."],
                    "tried": [{"how": "doi", "query": doi, "error": str(e)}]}
        tried.append({"how": "doi", "query": doi, "found": [rec] if rec else []})
        if rec:
            agree = compare(ref, rec)
            return {"status": judge(ref, rec, agree), "doi": doi, "record": rec,
                    "agree": agree, "notes": describe(ref, rec, agree), "tried": tried}
        notes.append(f"The DOI given in the thesis does not exist: {doi}")
    return search(ref, web, notes, tried)
