"""Warnings about the bibliography itself. They never block anything."""
from .library import duplicates
from .textutil import norm, surname

WANTED = ("title", "authors", "year")


def label(entry):
    who = surname(entry["authors"][0]) if entry.get("authors") else "No author"
    return f"{who} ({entry.get('year') or 'no year'}): {entry.get('title') or 'no title'}"


def check(refs, bib):
    """[{kind, title, items: [{id, text}]}], only for kinds that found something."""
    out = []

    def add(kind, title, items):
        if items:
            out.append({"kind": kind, "title": title, "items": items})

    def ref_item(r, text):
        return {"id": f"[{r['number']}]", "text": text}

    add("mismatch", "Details that do not match the online record", [
        ref_item(r, f"{r.get('title') or r['raw'][:120]}. " + "; ".join(r["lookup"]["notes"]))
        for r in refs if r["lookup"]["status"] == "check"])
    add("not_found", "Not found online, so the details could not be confirmed", [
        ref_item(r, r.get("title") or r["raw"][:160]) for r in refs if r["lookup"]["status"] == "not_found"])
    pairs = duplicates(refs)
    add("duplicate", "The same source listed more than once", [
        ref_item(r, f"{r.get('title') or r['raw'][:120]} (also {', '.join(f'[{n}]' for n in pairs[r['number']])})")
        for r in refs if r["number"] in pairs and r["number"] < min(pairs[r["number"]])])
    if not bib:
        return out

    used = {r.get("key") for r in refs if r.get("details_from") == "bib"}
    add("no_entry", "In the thesis, but not found in the .bib file", [
        ref_item(r, r["raw"][:160]) for r in refs if r.get("details_from") != "bib"])
    add("missing_field", "Entries with missing fields", [
        {"id": k, "text": "No " + ", ".join({"authors": "author"}.get(f, f) for f in WANTED if not e.get(f))}
        for k, e in bib.items() if k in used and not all(e.get(f) for f in WANTED)])
    add("doi_available", "No DOI in the .bib file, but one was found online", [
        {"id": r["key"], "text": f"{r['doi']}  ({r.get('title')})"}
        for r in refs if r.get("details_from") == "bib" and r.get("doi") and not bib[r["key"]].get("doi")
        and not r.get("arxiv")])
    seen = {}
    for k, e in bib.items():
        if e.get("doi") or e.get("title"):
            seen.setdefault(e.get("doi") or (norm(e["title"]), e.get("year")), []).append(k)
    already_listed = {r.get("key") for r in refs if r["number"] in pairs}
    add("bib_duplicate", "Likely duplicates in the .bib file", [
        {"id": ", ".join(keys), "text": label(bib[keys[0]])}
        for keys in seen.values() if len(keys) > 1 and not set(keys) <= already_listed])
    add("never_cited", "In the .bib file, but not in the thesis", [
        {"id": k, "text": label(e)} for k, e in bib.items() if k not in used])
    return out
