"""What the review screen shows and stores: citations, AI suggestions and your decisions.

Suggestions and decisions are kept in separate files. Nothing counts as reviewed until you decide.
"""
import json
import threading

from . import checker, library, reading
from .engine import EngineError, LimitReached
from .project import now, read_json, write_json

MODEL, EFFORT = "opus", "medium"
BATCH = 20  # citations per claims request
DECISIONS = ("ok", "fix", "hand", "keep")  # hand: checked without the app; keep: accepted without a check
FIXES = ("reword", "source", "remove_citation", "remove_claim")
WRITE = threading.Lock()

# worst first; grey last
COLOURS = ["red", "orange", "yellow", "purple", "green", "blue", "grey"]


def keyed(citations, refs, kept=None):
    """Give every citation a key that survives edits elsewhere in the thesis.

    kept: keys that citations of an earlier version had, for citations that did not change since.
    """
    kept = kept or {}
    ident, seen, out = {r["number"]: library.identity(r) for r in refs}, {}, []
    for c in citations:
        base = (ident[c["reference"]], c["sentence"])
        seen[base] = seen.get(base, 0) + 1
        key = checker.digest(*base, seen[base])
        out.append({**c, "key": kept.get(key, key)})
    return out


def colour(kind, verdict):
    if verdict is None:
        return "grey"
    if verdict == "unverified":
        return "purple"
    if verdict == "supported":
        return "green" if kind == "factual" else "blue"
    return {"contradicted": "red", "not_found": "orange", "partial": "yellow"}[verdict]


def check_file(folder):
    return folder / "checks" / f"{MODEL}-{EFFORT}.json"


def edited(project, claims):
    """Apply the claim wordings you corrected."""
    edits = read_json(project.data / "claim_edits.json", {})
    return [{**c, "claim": edits[c["id"]]["claim"], "edited": True} if c["id"] in edits else c for c in claims]


def state(project):
    """(thesis, references, citations, claims made so far)"""
    thesis, refs = project.load("thesis"), project.load("references")
    cites = keyed(thesis["citations"], refs, read_json(project.data / "keys.json", {}))
    return thesis, refs, cites, edited(project, checker.saved_claims(project, refs, cites, thesis["tables"]))


def finished(folder, saved):
    """The saved check of the PDF that is filed now, or None."""
    done = read_json(check_file(folder)) if saved.get("file") else None
    return done if done and done.get("pdf_sha256") == saved["file"]["sha256"] else None


def up_to_date(done, saved, cites, claims):
    """True if a saved check answers every citation as it is worded now."""
    if not done or len(cites) != len(claims):
        return False
    if done["stamp"] == checker.stamp_of(saved["file"]["sha256"], claims, saved.get("read_pages")):
        return True
    return checker.reusable(done, saved) and all(checker.answered(c) in {checker.answered(r) for r in done["results"]} for c in claims)


def load(project):
    """Everything the review screen needs, worst first."""
    _, refs, cites, claims = state(project)
    claims = {c["id"]: c for c in claims}
    decisions = read_json(project.data / "decisions.json", {})
    places, results, sources = library.folders(project), {}, {}
    for r in refs:
        folder, saved = places.get(library.identity(r), (None, {}))
        file = saved.get("file")
        sources[r["number"]] = {
            "number": r["number"], "title": r.get("title") or r["raw"], "authors": r["authors"], "year": r["year"],
            "key": r.get("key"), "web": (file or {}).get("web"), "unavailable": bool(saved.get("unavailable")) and not file,
            "doi": r["doi"], "url": r.get("url"), "manual": r["manual"], "pdf": file["sha256"][:8] if file else None,
            "scanned": bool(file and file.get("scanned")),
            "pages": file.get("pages") if file else None, "problem": library.why_not(saved)}
        done = finished(folder, saved)
        if done:
            part = reading.spans(done["pages_read"]) if done.get("pages_read") else None
            results.update({x["id"]: {**x, "pages_read": part} for x in done["results"]})
    items, chats = [], {f.stem for f in (project.data / "chats").glob("*.json")}
    version = read_json(project.data / "version.json", {})
    for c in cites:
        claim, result = claims.get(c["key"]), results.get(c["key"])
        stale = bool(result and claim and result["claim"] != claim["claim"])
        if stale:
            result = None
        decision = decisions.get(c["key"])
        verdict = result["verdict"] if result else None
        source = sources[c["reference"]]
        # kept without a check, but there is a check now: decide again
        outdated = bool(decision and decision["decision"] == "keep" and verdict)
        items.append({
            "by_hand": verdict is None and (not source["pdf"] or bool(source["problem"])), "outdated": outdated,
            "reviewed": bool(decision and decision["decision"]) and not outdated, "chat": c["key"] in chats,
            "was": None if decision else version.get("was", {}).get(c["key"]), "nearby": c["key"] in version.get("nearby", ()),
            **{k: c[k] for k in ("key", "reference", "page", "marker", "sentence", "before", "after", "where",
                                 "marker_boxes", "sentence_boxes")},
            "claim": claim["claim"] if claim else None, "type": claim["type"] if claim else None,
            "edited": bool(claim and claim.get("edited")), "stale": stale, "verdict": verdict,
            "colour": colour(claim["type"] if claim else None, verdict),
            "reason": result["reason"] if result else None, "pages_read": result["pages_read"] if result else None, "evidence": result["evidence"] if result else [],
            "look_closer": result["look_closer"] if result else [],
            "decision": decision, "changed": bool(decision and decision["claim"] != (claim["claim"] if claim else None))})
    items.sort(key=lambda i: (COLOURS.index(i["colour"]), i["verdict"] is None, not i["look_closer"], i["page"]))
    thesis = checker.digest(project.pdf.name, project.pdf.stat().st_mtime_ns)[:8]  # page pictures of another version are not reused
    return {"project": project.name, "thesis": thesis, "items": items, "sources": sources, "version": version.get("number", 1)}


def clean_fix(fix):
    """{kind, sentence, needs}, or None if nothing was filled in."""
    fix = fix or {}
    kind = fix.get("kind") or None
    if kind and kind not in FIXES:
        raise SystemExit("Unknown kind of fix.")
    out = {"kind": kind, "sentence": " ".join((fix.get("sentence") or "").split()), "needs": (fix.get("needs") or "").strip()}
    return out if any(out.values()) else None


def decide(project, key, decision, note, claim, verdict, fix=None):
    """Store or clear one decision. Every change is also logged, so nothing is ever lost."""
    if decision == "hand" and not note:
        raise SystemExit("Write in the note where you checked it, for example: library copy, p. 112.")
    fix = clean_fix(fix)
    entry = {"decision": decision, "note": note, "fix": fix, "claim": claim, "ai_verdict": verdict, "when": now()}
    with WRITE:
        saved = read_json(project.data / "decisions.json", {})
        old = saved.get(key) or {}
        if (old.get("decision"), old.get("fix")) != (decision, fix):  # "done" was said about something else
            done = read_json(project.data / "done.json", {})
            if done.pop(key, None):
                write_json(project.data / "done.json", done)
        if decision or note or fix:
            saved[key] = entry
        else:
            saved.pop(key, None)
        write_json(project.data / "decisions.json", saved)
        with open(project.data / "decisions_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"key": key, **entry}, ensure_ascii=False) + "\n")
    return saved.get(key)


def edit_claim(project, key, claim):
    """Keep your wording of a claim; an empty text goes back to the AI's wording."""
    with WRITE:
        saved = read_json(project.data / "claim_edits.json", {})
        if claim:
            saved[key] = {"claim": claim, "when": now()}
        else:
            saved.pop(key, None)
        write_json(project.data / "claim_edits.json", saved)


def check_all(project, say, stop=lambda: False, only=None, again=None, track=lambda number, state, note="": None):
    """File new PDFs, then check every source that has one. Finished work is reused, so this resumes.

    again: numbers to check anew even if an answer is saved; each is taken out once it is done.
    track: told about every paper as it starts and ends.
    Returns the LimitReached error if the usage limit stopped it, else None.
    """
    again = again if again is not None else set()
    thesis, refs = project.load("thesis"), project.load("references")
    library.sync_folders(project, refs)
    scan = library.scan(project, refs)
    project.save("scan", scan)
    for f in scan["filed"]:
        say(f"Filed [{f['number']}] {f['original']}")
    by_source, ready, places = {}, [], library.folders(project)
    for c in keyed(thesis["citations"], refs, read_json(project.data / "keys.json", {})):
        by_source.setdefault(c["reference"], []).append({**c, "id": c["key"]})
    for r in refs:
        folder, saved = places[library.identity(r)]
        if only is not None and r["number"] not in only or r["number"] not in by_source:
            continue
        if not saved.get("file"):
            if only is not None:
                track(r["number"], "failed", "No PDF")
            continue
        problem = library.why_not(saved)
        if problem:
            say(f"[{r['number']}] skipped: {problem}")
            track(r["number"], "failed", problem)
        else:
            ready.append((r, folder))
    failed, in_a_row, at = [], 0, 0
    while at < len(ready):
        # claims for a few papers at a time, so the first results appear soon
        part = [ready[at]]
        while at + len(part) < len(ready) and sum(len(by_source[r["number"]]) for r, _ in part) < BATCH:
            part.append(ready[at + len(part)])
        claims, trouble = [], None
        if stop():
            say(f"Stopped after {at} of {len(ready)} papers. Run again to continue.")
            return None
        for r, _ in part:
            track(r["number"], "claims")
        try:
            wanted = [c for r, _ in part for c in by_source[r["number"]]]
            claims = edited(project, checker.make_claims(project, refs, wanted, thesis["tables"], MODEL, EFFORT))
        except LimitReached as e:
            return limited(say, track, part, e)
        except (EngineError, ValueError) as e:
            trouble = e
        for i, (r, folder) in enumerate(part):
            if stop():
                for rest, _ in part[i:]:
                    track(rest["number"], "waiting")
                say(f"Stopped after {at + i} of {len(ready)} papers. Run again to continue.")
                return None
            say(f"Checking paper {at + i + 1} of {len(ready)}: [{r['number']}] {r.get('title') or r['raw'][:80]}")
            track(r["number"], "checking")
            try:
                if trouble:
                    raise trouble
                mine = [c for c in claims if c["reference"] == r["number"]]
                checker.check_source(project, r, mine, check_file(folder), MODEL, EFFORT, r["number"] in again)
                again.discard(r["number"])
                in_a_row = 0
                track(r["number"], "done")
            except LimitReached as e:
                return limited(say, track, part[i:], e)
            except (EngineError, ValueError, OSError) as e:
                failed.append(r["number"])
                in_a_row += 1
                say(f"[{r['number']}] could not be checked: {e}")
                track(r["number"], "failed", str(e))
            if in_a_row == 3:
                say("Stopped, because three papers in a row failed.")
                return None
        at += len(part)
    say(f"Done: {len(ready) - len(failed)} papers checked" + (f", failed: {failed}. Run again to retry." if failed else "."))
    return None


def limited(say, track, rest, error):
    for r, _ in rest:
        track(r["number"], "waiting")
    say(f"Usage limit reached. Everything so far is saved; run again later. ({error})")
    return error
