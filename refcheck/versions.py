"""A new version of the thesis: keep every source, result and decision that still applies.

Sources are recognised by their identity, DOI or title, so a new numbering changes nothing. A citation is unchanged
if its sentence is the same apart from citation numbers and cross-references such as "Section 4.2". Unchanged
citations keep their key, so their claim, result, decision, note and chat stay. Changed ones start again as
"Not checked", with the old sentence and decision shown, and agreed fixes are compared with the new text.
"""
import re
import shutil
import unicodedata

from rapidfuzz import fuzz

from . import checker, library, review, workflow
from .grounding import letters
from .project import Project, free_path, now, read_json, write_json
from .textutil import norm, surname
from .thesis_pdf import MARKER, expand

KEPT = ("thesis", "references", "bib_check", "latex_check", "scan", "identities", "keys", "version")
XREF = re.compile(r"\b(Sections?|Secs?\.|Chapters?|Ch\.|Tables?|Tab\.|Figures?|Figs?\.|Equations?|Eqs?\.|Appendix|Appendices|"
                  r"Algorithms?|Alg\.|Listings?)(\s|~)*\(?[A-Z]?\d+(?:\.\d+)*\)?", re.I)


# a marker cut off at the end, because the sentence was split at "p." inside it: "[3, p."
CUT = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;\u2013\u2014-]\s*\d{1,3}(?![\w.]))*)(?=\s*[,;]\s*[^\d\s\[\]][^\[\]]*$)")


def markers(sentence):
    return [*MARKER.finditer(sentence), *(m for m in CUT.finditer(sentence) if not any(
        x.start() <= m.start() < x.end() for x in MARKER.finditer(sentence)))]


def plain(sentence, ident):
    """A sentence with sources by identity instead of number, and without numbers of the thesis's own parts."""
    out, last = [], 0
    for m in sorted(markers(sentence), key=lambda m: m.start()):
        out.append(XREF.sub(r"\1 #", sentence[last:m.start()]))
        out.append("[" + ",".join(str(ident.get(n, "?")) for n in expand(m.group(1))) + sentence[m.end(1):m.end()])
        last = m.end()
    out.append(XREF.sub(r"\1 #", sentence[last:]))
    text = re.sub(r"\(\d+(?:\.\d+)+\)", "(#)", "".join(out))  # equation numbers
    return re.sub(r"[\s\-­]+", "", unicodedata.normalize("NFKC", text)).lower()


def wording(text):
    """Only the words and numbers of a text, without citation markers and cross-reference numbers."""
    text = CUT.sub("", MARKER.sub("", text or ""))
    return letters(re.sub(r"\(\d+(?:\.\d+)+\)", "", XREF.sub(r"\1", text)))


def same_source(a, b):
    if a.get("doi") and b.get("doi"):
        return a["doi"].lower() == b["doi"].lower()
    ta, tb = norm(a.get("title")), norm(b.get("title"))
    lead = lambda r: norm(surname(r["authors"][0])) if r.get("authors") else ""  # noqa: E731
    return len(ta.split()) >= 3 and fuzz.ratio(ta, tb) >= 92 and lead(a) == lead(b)


def match_sources(old, new, kept, number):
    """Give each new reference the identity of the same old one. Changes the new references; returns the map."""
    by_identity = {r["identity"]: r for r in old}
    taken, mapping = set(), dict(kept)
    def other_work(a, b):
        ta, tb = norm(a.get("title")), norm(b.get("title"))
        return not same_source(a, b) and ta and tb and fuzz.ratio(ta, tb) < 60

    for r in new:
        natural = library.identity({k: v for k, v in r.items() if k != "identity"})
        same = by_identity.get(r["identity"])
        if same and r["identity"] not in taken and not other_work(same, r):
            taken.add(r["identity"])
            continue
        found = next((o for o in old if o["identity"] not in taken and same_source(o, r)), None)
        if found:
            r["identity"] = mapping[natural] = found["identity"]
        elif r["identity"] in by_identity or r["identity"] in taken:  # the key now names another work
            r["identity"] = mapping[natural] = f"{natural}#v{number}"
        taken.add(r["identity"])
    return mapping


def tables_of(c, tables):
    return sorted(wording(t) for t in checker.tables_near(c, tables).values())


def match_citations(old_cites, old_refs, old_tables, new_cites, new_refs, new_tables):
    """({new key: old key} for unchanged citations, {new key: old key} for changed ones)"""
    old_id = {r["number"]: r["identity"] for r in old_refs}
    new_id = {r["number"]: r["identity"] for r in new_refs}
    waiting = {}
    for c in old_cites:
        waiting.setdefault((old_id[c["reference"]], plain(c["sentence"], old_id)), []).append(c)
    same, rest = {}, []
    for c in new_cites:
        group = waiting.get((new_id[c["reference"]], plain(c["sentence"], new_id)))
        o = group.pop(0) if group else None
        if o and tables_of(o, old_tables) == tables_of(c, new_tables):
            same[c["key"]] = o["key"]
        else:
            rest.append((c, o))
    left = [o for g in waiting.values() for o in g]
    changed = {}
    for c, o in rest:
        if o is None:  # the most similar remaining citation of the same source
            mine = plain(c["sentence"], new_id)
            scored = [(fuzz.ratio(mine, plain(x["sentence"], old_id)), x) for x in left if old_id[x["reference"]] == new_id[c["reference"]]]
            score, o = max(scored, key=lambda s: s[0], default=(0, None))
            if score < 60:
                o = None
            else:
                left.remove(o)
        if o:
            changed[c["key"]] = o["key"]
    return same, changed


def fix_status(decision, carried, old, new_text):
    """applied, different or open, for an agreed fix after the thesis changed."""
    if carried:
        return "open"
    fix = decision.get("fix") or {}
    kind, sentence = fix.get("kind"), fix.get("sentence")
    if kind in ("reword", "remove_citation") and sentence:
        return "applied" if wording(sentence) and wording(sentence) in new_text else "different"
    if kind == "remove_claim":
        return "applied" if wording(old["sentence"]) not in new_text else "different"
    if kind == "source":
        return "applied" if wording(old["sentence"]) in new_text else "different"
    return "different"


class Stage(Project):
    """The new version, read next to the current one without touching it."""

    def __init__(self, p, pdf, bib):
        super().__init__(p.name)
        self.data, self.runs, self._pdf, self._bib, self.main = p.dir / "versions" / "_incoming", p.runs, pdf, bib, p

    @property
    def pdf(self):
        return self._pdf

    @property
    def tex(self):
        return None

    @property
    def bib(self):
        return self._bib or self.main.bib

    @property
    def bib_tex(self):
        return self.main.tex or self.main.bib_tex


def mark_finished(p):
    """Note in each saved check which pages it read, so later checks can reuse its answers claim by claim."""
    _, refs, cites, claims = review.state(p)
    places = library.folders(p)
    for r in refs:
        folder, saved = places.get(library.identity(r), (None, {}))
        done = review.finished(folder, saved) if folder else None
        mine = [c for c in claims if c["reference"] == r["number"]]
        if done and "chosen" not in done and done["stamp"] == checker.stamp_of(saved["file"]["sha256"], mine, saved.get("read_pages")):
            done.update(chosen=saved.get("read_pages"), prompt=checker.CHECK_PROMPT_VERSION)
            write_json(review.check_file(folder), done)


def new_version(p, pdf, bib, say):
    """Read `pdf` (and `bib`) as the next version of the thesis. Nothing changes if anything fails."""
    number = p.manifest.get("version", 1) + 1
    stage = Stage(p, pdf, bib)
    shutil.rmtree(stage.data, ignore_errors=True)
    stage.data.mkdir(parents=True)
    for name in ("lookup_cache", "identities"):
        if (p.data / f"{name}.json").exists():
            shutil.copy2(p.data / f"{name}.json", stage.data)
    try:
        workflow.read(stage, say)
        workflow.lookup(stage, say)
        say("Comparing with the previous version")
        old_thesis, old_refs = p.load("thesis"), p.load("references")
        thesis, refs = stage.load("thesis"), stage.load("references")
        kept = match_sources(old_refs, refs, read_json(p.data / "identities.json", {}), number)
        by_number = {r["number"]: r["identity"] for r in refs}
        for r in thesis["references"]:
            r["identity"] = by_number[r["number"]]
        old_keys = read_json(p.data / "keys.json", {})
        old_cites = review.keyed(old_thesis["citations"], old_refs, old_keys)
        new_cites = review.keyed(thesis["citations"], refs)
        same, changed = match_citations(old_cites, old_refs, old_thesis["tables"], new_cites, refs, thesis["tables"])
        if old_cites and len(same) + len(changed) < 0.3 * len(old_cites):
            raise SystemExit(f"Only {len(same) + len(changed)} of the {len(old_cites)} citations were found again. "
                             "Is this a version of the same thesis?")
        keys = dict(same)  # natural key of the new citation: key it keeps
        used = set(same.values())
        for c in new_cites:
            if c["key"] not in keys and c["key"] in used:
                keys[c["key"]] = checker.digest(c["key"], "v", number)

        def final(c):
            return keys.get(c["key"], c["key"])
        # claims are saved by what the model was shown; an unchanged citation keeps its claim
        claims = read_json(p.data / "claims.json", {})
        olds = {c["key"]: k for c, _, k in checker.claim_tasks(old_refs, old_cites, old_thesis["tables"])}
        for c, _, k in checker.claim_tasks(refs, new_cites, thesis["tables"]):
            if c["key"] in same and olds.get(same[c["key"]]) in claims:
                claims.setdefault(k, claims[olds[same[c["key"]]]])

        decisions, edits = read_json(p.data / "decisions.json", {}), read_json(p.data / "claim_edits.json", {})
        new_text = wording(" ".join(thesis.get("text") or [c["sentence"] for c in thesis["citations"]]))
        carried = set(same.values())
        old_by_key, numbers = {c["key"]: c for c in old_cites}, {r["identity"]: r["number"] for r in refs}
        fixes = []
        for c in old_cites:
            d = decisions.get(c["key"])
            if d and d.get("decision") == "fix":
                status = fix_status(d, c["key"] in carried, c, new_text)
                fixes.append({"key": c["key"], "reference": c["reference"], "page": c["page"], "sentence": c["sentence"],
                              "fix": d.get("fix"), "status": status,
                              "now": next((final(n) for n in new_cites if same.get(n["key"]) == c["key"]), None)})
        status = {f["key"]: f["status"] for f in fixes}
        was = {}
        for new, old in changed.items():
            o, d = old_by_key[old], decisions.get(old) or {}
            was[final({"key": new})] = {"sentence": o["sentence"], "page": o["page"], "decision": d.get("decision"), "note": d.get("note") or "",
                                        "fix": d.get("fix"), "fix_status": status.get(old), "claim": (edits.get(old) or {}).get("claim")}
        nearby = [final(c) for c in new_cites if c["key"] in same and wording(c["before"] + " " + c["after"]) != wording(
            old_by_key[same[c["key"]]]["before"] + " " + old_by_key[same[c["key"]]]["after"])]
        lost = [{"reference": c["reference"], "page": c["page"], "sentence": c["sentence"], "decided": bool((decisions.get(c["key"]) or {}).get("decision"))}
                for c in old_cites if c["key"] not in carried and c["key"] not in changed.values()]
        old_numbers = {r["identity"]: r["number"] for r in old_refs}
        summary = {"number": number, "when": now(), "pdf": pdf.name, "previous_pdf": p.pdf.name,
                   "citations": len(new_cites), "same": len(same), "changed": len(changed),
                   "new": len(new_cites) - len(same) - len(changed), "removed": len(lost), "removed_list": lost,
                   "renumbered": sum(1 for r in refs if r["identity"] in old_numbers and old_numbers[r["identity"]] != r["number"]),
                   "sources_new": [r["number"] for r in refs if r["identity"] not in old_numbers],
                   "sources_gone": [r["number"] for r in old_refs if r["identity"] not in numbers],
                   "fixes": fixes, "nearby": nearby, "was": was}

        say("Saving the new version")
        mark_finished(p)
        snap = p.dir / "versions" / f"v{number - 1}"
        shutil.rmtree(snap, ignore_errors=True)
        snap.mkdir(parents=True)
        for name in KEPT:
            if (p.data / f"{name}.json").exists():
                shutil.copy2(p.data / f"{name}.json", snap)
        write_json(snap / "project.json", p.manifest)
        target = free_path(p.thesis, pdf.name)
        shutil.move(str(pdf), str(target))
        changes = {"thesis_pdf": target.relative_to(p.thesis).as_posix(), "version": number}
        if bib:
            named = free_path(p.thesis, bib.name)
            shutil.move(str(bib), str(named))
            changes["bib"] = named.name
        elif p.tex and not p.bib:
            changes["tex_for_bib"] = p.tex.relative_to(p.thesis).as_posix()
        try:
            with review.WRITE:
                write_json(p.data / "claims.json", claims)
                write_json(p.data / "identities.json", kept)
                write_json(p.data / "keys.json", keys)
                write_json(p.data / "version.json", summary)
                for name in ("thesis", "references", "bib_check", "lookup_cache"):
                    if (stage.data / f"{name}.json").exists():
                        shutil.copy2(stage.data / f"{name}.json", p.data)
                (p.data / "latex_check.json").unlink(missing_ok=True)
                p.set(**changes)
        except BaseException:
            restore(p, snap, target)
            raise
        workflow.scan(p, say)
        say(f"Version {number}: {len(same)} citations unchanged, {len(changed)} changed, {summary['new']} new, {len(lost)} removed")
        return summary
    finally:
        shutil.rmtree(stage.data, ignore_errors=True)


def restore(p, snap, pdf=None):
    """Put the saved files of a version back."""
    for name in KEPT:
        (p.data / f"{name}.json").unlink(missing_ok=True)
        if (snap / f"{name}.json").exists():
            shutil.copy2(snap / f"{name}.json", p.data)
    write_json(p.dir / "project.json", read_json(snap / "project.json"))
    if pdf and pdf.exists() and pdf != p.pdf:
        incoming = p.dir / "incoming"
        incoming.mkdir(exist_ok=True)
        shutil.move(str(pdf), str(free_path(incoming, pdf.name)))


def undo(p, say=print):
    """Go back to the previous version. Decisions made since stay saved and come back if they apply again."""
    number = p.manifest.get("version", 1)
    snap = p.dir / "versions" / f"v{number - 1}"
    if number < 2 or not (snap / "project.json").exists():
        raise SystemExit("There is no earlier version to go back to.")
    current = p.pdf
    restore(p, snap, current)
    snap.rename(free_path(p.dir / "versions", f"v{number - 1} (restored)"))
    workflow.scan(p, say)
    say(f"Back to version {number - 1}. The PDF of version {number} is kept in the folder 'incoming'.")
