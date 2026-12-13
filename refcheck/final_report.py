"""The report: everything you decided, in the order of the thesis, ready to work through."""
import re

import pymupdf

from . import review
from .grounding import PDF_LOCK
from .project import now, read_json, write_json

KINDS = {"reword": "Change the wording", "source": "Use a different source", "remove_citation": "Remove the citation",
         "remove_claim": "Remove the statement"}
VERDICTS = {"contradicted": "Contradicted", "not_found": "No supporting passage found", "partial": "Partly supported",
            "unverified": "Could not be verified by the app", "supported": "Supported", None: "Not checked"}


def headings(path):
    """[(page, y, '1.3 Key Findings')] from the PDF's bookmarks, with the printed number if it can be found."""
    out = []
    with PDF_LOCK, pymupdf.open(path) as doc:
        for _, title, page, dest in doc.get_toc(simple=False):
            if not 1 <= page <= len(doc) or not title.strip():
                continue
            to, p = dest.get("to"), doc[page - 1]
            printed = re.search(r"(?<![\w.])((?:\d+|[A-Z])(?:\.\d+)*)\.?\s+" + r"\s+".join(map(re.escape, title.split())),
                                p.get_text(), re.I)
            name = f"{printed[1]} {title}" if printed and not re.match(r"[\dA-Z][\d.]*\s", title) else title
            out.append((page, p.rect.height - to.y if to else 0, name))
    return sorted(out, key=lambda h: h[:2])


def place(item):
    box = item["marker_boxes"][0]
    return box["page"], box["rect"][1], box["rect"][0]


def line(item, sources):
    s, d = sources[item["reference"]], item["decision"] or {}
    return {"key": item["key"], "page": item["page"], "reference": item["reference"], "title": s["title"], "latex_key": s["key"],
            "sentence": item["sentence"], "claim": item["claim"], "verdict": VERDICTS[item["verdict"]], "reason": item["reason"],
            "colour": item["colour"], "pages_read": item["pages_read"],
            "quotes": [{"page": e["page"], "quote": e["quote"], "unchecked": e["match"] == "unchecked"} for e in item["evidence"]],
            "decision": d.get("decision") if item["reviewed"] else None, "note": d.get("note") or "", "fix": d.get("fix")}


def build(project):
    data = review.load(project)
    items, sources = sorted(data["items"], key=place), data["sources"]
    heads, done = headings(project.pdf), read_json(project.data / "done.json", {})

    def section(item):
        page, y, _ = place(item)
        return next((name for p, top, name in reversed(heads) if (p, top) <= (page, y)), None)

    def lines(chosen):
        return [line(i, sources) for i in sorted(chosen, key=place)]
    decided = [i for i in items if i["reviewed"]]
    left = [i for i in items if not i["reviewed"]]
    by = {k: [i for i in decided if i["decision"]["decision"] == k] for k in review.DECISIONS}
    fine = {i["key"] for i in by["ok"] + by["hand"]}

    groups = {}
    for i in by["fix"]:
        groups.setdefault((i["page"], i["sentence"]), []).append(i)
    fixes, replace = [], {}
    for (page, sentence), part in groups.items():
        new = list(dict.fromkeys(t for i in part if (t := (i["decision"].get("fix") or {}).get("sentence"))))
        rest = [i for i in items if (i["page"], i["sentence"]) == (page, sentence) and i not in part]
        fixes.append({"page": page, "section": section(part[0]), "sentence": sentence, "new": new,
                      "in_table": part[0]["where"] == "table", "keys": [i["key"] for i in part],
                      "done": all(i["key"] in done for i in part), "items": lines(part),
                      "also": [{"reference": i["reference"], "fine": i["key"] in fine} for i in rest]})
    for i in by["fix"]:
        fix = i["decision"].get("fix") or {}
        if fix.get("kind") == "source":
            r = replace.setdefault(i["reference"], {"reference": i["reference"], "title": sources[i["reference"]]["title"], "uses": []})
            r["uses"].append({"page": i["page"], "sentence": i["sentence"], "needs": fix.get("needs") or ""})
    counts = {"citations": len(items), "reviewed": len(decided), "ok": len(by["ok"]), "hand": len(by["hand"]),
              "fix": len(by["fix"]), "keep": len(by["keep"]), "left": len(left),
              "fixes": len(fixes), "fixes_done": sum(f["done"] for f in fixes)}
    return {"project": project.name, "pdf": project.pdf.name, "created": now(), "counts": counts, "fixes": fixes,
            "replace": sorted(replace.values(), key=lambda r: r["reference"]),
            # what nobody has confirmed: kept as a risk, or still open without anything the app could verify
            "unsure": lines(by["keep"] + [i for i in left if i["verdict"] == "unverified" or i["by_hand"]]),
            "hand": lines(by["hand"]), "ok": lines(by["ok"]),
            "web": [{"reference": n, "title": s["title"], **s["web"]} for n, s in sources.items() if s["web"]],
            "bib": read_json(project.data / "bib_check.json", [])}


def tick(project, keys, yes):
    """Mark fixes as done in the thesis."""
    with review.WRITE:
        done = read_json(project.data / "done.json", {})
        for k in keys:
            if yes:
                done[k] = now()
            else:
                done.pop(k, None)
        write_json(project.data / "done.json", done)


def flat(text):
    return " ".join((text or "").split())


def fix_lines(i):
    fix = i["fix"] or {}
    return [f"- [{i['reference']}] {i['title']}" + (f" (LaTeX key: `{i['latex_key']}`)" if i["latex_key"] else ""),
            f"  - What to do: {KINDS.get(fix.get('kind'), 'not decided yet')}",
            *([f"  - The new source has to show: {flat(fix['needs'])}"] if fix.get("needs") else []),
            f"  - Result of the check: {i['verdict']}" + (f". {flat(i['reason'])}" if i["reason"] else ""),
            *[f"  - Source, p. {q['page']}{' (quote not verified)' if q['unchecked'] else ''}: \"{flat(q['quote'])}\"" for q in i["quotes"]],
            *([f"  - Note: {flat(i['note'])}"] if i["note"] else [])]


def markdown(r):
    """The same report as a text file, for editing by hand or together with Claude."""
    c, out = r["counts"], []

    def add(*lines):
        out.extend([*lines, ""])

    def short(i, *extra):
        return f"- Page {i['page']}, [{i['reference']}] {i['title']}: {flat(i['sentence'])}" + "".join(f" {e}" for e in extra if e)
    add(f"# Reference check: {r['project']}")
    if c["left"]:
        add(f"**Not finished: {c['left']} of {c['citations']} citations are not reviewed yet.**")
    add(f"Thesis file: {r['pdf']}. Created: {r['created'].replace('T', ' ')}. Page numbers are those of the PDF viewer.",
        "Sentences were copied from the PDF, so formulas and special characters may look different in the LaTeX source.")
    add(f"- Needs fixing: {c['fix']} citations in {c['fixes']} places, {c['fixes_done']} of them done", f"- OK: {c['ok']}",
        f"- Checked by hand: {c['hand']}", f"- Kept without verification: {c['keep']}", f"- Still to review: {c['left']}")

    add("## Fixes, in the order of the thesis")
    for n, f in enumerate(r["fixes"], 1):
        add(f"### {n}. Page {f['page']}{', ' + f['section'] if f['section'] else ''}{' (DONE)' if f['done'] else ''}")
        add(("Table row: " if f["in_table"] else "Now: ") + flat(f["sentence"]))
        for t in f["new"]:
            add("New: " + flat(t))
        if len(f["new"]) > 1:
            add("These new sentences replace the same sentence. Combine them.")
        add(*[l for i in f["items"] for l in fix_lines(i)])
        if f["also"]:
            add("Also cited in this sentence: " + ", ".join(
                f"[{a['reference']}] ({'OK' if a['fine'] else 'not confirmed'})" for a in f["also"]))
    if not r["fixes"]:
        add("None.")
    if r["replace"]:
        add("## Sources to replace")
        for x in r["replace"]:
            add(f"- [{x['reference']}] {x['title']}", *[f"  - Page {u['page']}: {flat(u['sentence'])}" + (
                f" The new source has to show: {flat(u['needs'])}" if u["needs"] else "") for u in x["uses"]])
    if r["unsure"]:
        add("## Not verified")
        add(*[short(i, "(kept as it is)" if i["decision"] == "keep" else "(still open)", i["note"] and "Note: " + flat(i["note"])) for i in r["unsure"]])
    if r["hand"]:
        add("## Checked by hand")
        add(*[short(i, "Checked in: " + flat(i["note"])) for i in r["hand"]])
    if r["web"]:
        add("## Web pages that were used")
        add(*[f"- [{w['reference']}] {w['title']}: {w['url']}, saved on {w['saved']}" for w in r["web"]])
    if r["bib"]:
        add("## Bibliography")
        for b in r["bib"]:
            add(f"**{b['title']}**", "", *[f"- {i['id']}: {flat(i['text'])}" for i in b["items"]])
    if r["ok"]:
        add("## Checked and OK")
        add(*[short(i, i["note"] and "Note: " + flat(i["note"])) for i in r["ok"]])
    return "\n".join(out).strip() + "\n"
