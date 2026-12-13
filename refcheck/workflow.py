"""The stages that turn a thesis into a list of sources: read, look up, file PDFs, check the bibliography.

Used by both the command line and the web app. Progress goes to `say`.
"""
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from . import bibcheck, latex, library, report
from .grounding import PDF_LOCK
from .lookup import Web, look_up
from .project import read_json, write_json
from .textutil import norm
from .thesis_pdf import read_thesis

NOT_PAPERS = ("book", "monograph", "standard", "online", "software", "manual")


def guess(raw):
    """Rough fields for a printed entry without a .bib. Only used for names and searching."""
    title = re.search(r"[“\"](.{8,}?)[.,]?[”\"]", raw)
    year = re.findall(r"\b(?:19|20)\d\d\b", raw)
    return {"title": title.group(1) if title else None, "year": int(year[-1]) if year else None}


def bibliography(p):
    """Entries from an uploaded .bib, or from the LaTeX folder if the project has one."""
    if p.bib:
        return latex.parse_bib(p.bib)
    tex = p.tex or p.bib_tex
    return latex.bibliography(tex) if tex else {}


def read(p, say=print):
    say("Reading the thesis")
    with PDF_LOCK:
        thesis = read_thesis(p.pdf)
    bib, kept = bibliography(p), read_json(p.data / "identities.json", {})
    for r in thesis["references"]:
        # fixed before the .bib is used, so adding one later changes nothing; earlier versions may have named it otherwise
        r["identity"] = kept.get(library.identity(r), library.identity(r))
        entry = bib.get(r["key"])
        if not entry:  # no links in the PDF: find the .bib entry by its title
            near = [(k, b) for k, b in bib.items() if len(norm(b["title"])) > 14 and norm(b["title"]) in norm(r["raw"])]
            if len(near) == 1:
                r["key"], entry = near[0]
        r["printed_doi"] = r["doi"]
        if entry:
            r.update({k: v for k, v in entry.items() if k != "doi"}, doi=entry["doi"] or r["doi"], details_from="bib")
        else:
            r.update(guess(r["raw"]), authors=[], details_from="pdf")
    if p.tex:
        key = {r["number"]: r["key"] for r in thesis["references"]}
        want = Counter(c["key"] for c in latex.citations(p.tex))
        got = Counter(key[c["reference"]] for c in thesis["citations"])
        check = {"in_latex": want.total(), "in_pdf": got.total(), "missed": dict(want - got),
                 "extra": {str(k): n for k, n in (got - want).items()}, "never_cited": sorted(set(bib) - set(want))}
        p.save("latex_check", check)
        say(f"LaTeX check: {check['in_latex']} citations in LaTeX, {check['in_pdf']} in PDF, "
            f"{sum(check['missed'].values())} missed, {sum(check['extra'].values())} extra")
        if check["never_cited"]:
            say("In the .bib but never cited: " + ", ".join(check["never_cited"]))
    p.save("thesis", thesis)
    say(f"{len(thesis['references'])} references, {len(thesis['citations'])} citations "
        f"(found through {thesis['method']})")
    if thesis["unplaced_links"]:
        say(f"WARNING: {len(thesis['unplaced_links'])} citation links could not be tied to text. See data/thesis.json")


def adopt(r, found):
    """Fill in details a PDF bibliography lacks from a public record that agrees with it."""
    rec = found["record"]
    if not rec or r["details_from"] != "pdf":
        return
    if found["status"] == "verified":
        r.update(title=rec["title"], authors=rec["authors"], venue=rec["venue"])
        r["year"] = r["year"] if r["year"] in rec["year"] else rec["year"][0]
    elif found["status"] == "preprint":  # the arXiv version of the same paper: the thesis cites the published one
        r.update(title=rec["title"], authors=rec["authors"])


def lookup(p, say=print, refresh=False):
    refs = p.load("thesis")["references"]
    cache_file = p.data / "lookup_cache.json"
    cache = {} if refresh else read_json(cache_file, {})
    web, finished, lock = Web(), [0], threading.Lock()

    def cache_key(r):
        return "|".join(str(r.get(k)) for k in ("raw", "title", "authors", "year", "doi", "arxiv"))

    def one(r):
        hit = cache.get(cache_key(r))
        found = hit if hit and hit["status"] != "error" else look_up(r, web)
        with lock:
            finished[0] += 1
            if finished[0] % 5 == 0 or finished[0] == len(refs):
                say(f"Looking up references online: {finished[0]} of {len(refs)}")
        return found

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, refs))
    for r, found in zip(refs, results):
        cache[cache_key(r)] = r["lookup"] = found
        rec = found["record"]
        r["doi"] = found["doi"]
        adopt(r, found)
        kind = r.get("type") or (rec or {}).get("type") or ""
        r["manual"] = kind in NOT_PAPERS or (kind == "misc" and not r["doi"] and not r.get("arxiv"))
    write_json(cache_file, cache)
    p.save("references", refs)
    p.save("bib_check", bibcheck.check(refs, bibliography(p)))
    say("Details: " + ", ".join(f"{n} {s}" for s, n in Counter(r["lookup"]["status"] for r in refs).most_common())
        + f" | {sum(bool(r['doi']) for r in refs)} with DOI")


def scan(p, say=print):
    refs, cites = p.load("references"), p.load("thesis")["citations"]
    orphans = library.sync_folders(p, refs)
    result = library.scan(p, refs)
    p.save("scan", result)
    for f in result["filed"]:
        say(f"Filed [{f['number']}] {f['original']} (matched by {f['by']})")
    for q in result["questions"]:
        near = "".join(f"\n      maybe [{x['number']}] {x['title']}" for x in q["likely"])
        say(f"Your decision: {q['file']}: {q['reason']}{near}")
    if orphans:
        say("No longer cited (left untouched): " + ", ".join(orphans))
    say(f"{len(refs) - len(result['missing'])} of {len(refs)} sources have a PDF")
    say(f"List: {report.build(p, refs, cites, result)}")
    return result


def prepare(p, say=print):
    read(p, say)
    lookup(p, say)
    scan(p, say)
