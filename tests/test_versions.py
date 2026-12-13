"""A new version of the thesis keeps what still applies."""
import json

from test_refcheck import QUOTE, pdf, proj, review_project  # noqa: F401  (fixtures)

from refcheck import checker, library, review, versions, workflow
from refcheck.project import read_json


def test_numbers_and_cross_references_do_not_count_as_changes():
    old = {3: "A", 4: "B"}
    new = {5: "A", 9: "B"}
    same = versions.plain
    assert same("Delay matters [3, 4], see Section 2.1 and Table 3.", old) == \
        same("Delay matters [5, 9], see Section 4.2 and Table 7.", new)
    assert same("Delay matters [3].", old) != same("Delay matters [4].", old)  # another source
    assert same("Delay matters [3].", old) != same("Delay matters a lot [5].", new)
    assert same("Eq. (3.1) holds [3, p.", old) == same("Eq. (4.2) holds [5, p.", new)  # cut-off marker
    assert same("Path-following works [3].", old) == same("Path following works [5].", new)
    assert versions.wording("Delay [4, 5] and noise [4] are (3.1) fine, see Section 2.") == "delayandnoisearefineseesection"


def test_sources_keep_their_identity_when_renumbered_or_rekeyed():
    def r(n, title, ident, author="Smith, A.", doi=None):
        return {"number": n, "title": title, "authors": [author], "year": 2020, "doi": doi, "raw": title, "key": ident, "identity": ident}
    old = [r(1, "Learning to walk in minutes", "smith2020walk"), r(2, "Domain randomization for robots", "tobin2017",
                                                                      "Tobin, J.", "10.1/x")]
    new = [r(1, "Domain randomization for robots", "tobin2017", "Tobin, J.", "10.1/x"),
           r(2, "Learning to walk in minutes", "walk_new_key"),  # same paper under another key
           r(3, "Something completely different about fish", "smith2020walk")]  # old key, other paper
    kept = versions.match_sources(old, new, {}, 2)
    assert [x["identity"] for x in new] == ["tobin2017", "smith2020walk", "smith2020walk#v2"]
    assert kept == {"walk_new_key": "smith2020walk", "smith2020walk": "smith2020walk#v2"}


def test_fix_status():
    old = {"sentence": "Delay and noise are classic problems [3, 4]."}
    reword = {"fix": {"kind": "reword", "sentence": "Delay [3, 4] and noise [3] are classic problems."}}
    text = versions.wording("Intro. Delay [5, 6] and noise [5] are classic problems. More.")
    assert versions.fix_status(reword, False, old, text) == "applied"
    assert versions.fix_status(reword, True, old, text) == "open"
    assert versions.fix_status({"fix": {"kind": "reword", "sentence": "Something else [3]."}}, False, old, text) == "different"
    assert versions.fix_status({"fix": {"kind": "remove_claim"}}, False, old, versions.wording("Intro. More.")) == "applied"
    assert versions.fix_status({"fix": {"kind": "remove_claim"}}, False, old, versions.wording(old["sentence"])) == "different"


def fake_model(monkeypatch):
    """Claims say what the sentence says; every check answer is 'partial' with the real quote."""
    asked = []

    def ask(prompt, schema, system, model="", effort="", pdf=None, timeout=0):
        if schema is checker.CLAIMS_SCHEMA:
            tasks = json.loads(prompt[len(checker.CLAIMS_PROMPT):])
            return {"items": [{"id": t["id"], "claim": "Claim: " + t["sentence"], "type": "factual"} for t in tasks]}, {"model": ["fake"]}
        ids = [i["id"] for i in json.loads(prompt[prompt.index("["):prompt.rindex("]") + 1])]
        asked.append(ids)
        return {"items": [{"id": a, "evidence": [{"quote": QUOTE, "page": 1}], "reason": "r", "verdict": "partial"} for a in ids]}, {"model": ["fake"]}
    monkeypatch.setattr(checker, "ask", ask)
    return asked


def cite(n, sentence, before=""):
    box = [{"page": 1, "rect": [50, 50, 90, 60]}]
    return {"reference": n, "marker": f"[{n}]", "page": 1, "sentence": sentence, "before": before, "after": "",
            "where": "body", "marker_boxes": box, "sentence_boxes": box}


def test_only_new_claims_are_asked(review_project, monkeypatch):
    p, _ = review_project
    asked = fake_model(monkeypatch)
    review.check_all(p, print)
    assert len(asked) == 1
    thesis = p.load("thesis")
    thesis["citations"].append(cite(2, "It also works on drones [2]."))
    p.save("thesis", thesis)
    review.check_all(p, print)
    assert len(asked[-1]) == 1  # only the new claim
    items = [i for i in review.load(p)["items"] if i["reference"] == 2]
    assert len(items) == 2 and all(i["verdict"] == "partial" for i in items)
    review.check_all(p, print)
    assert len(asked) == 2  # nothing left to ask


def test_new_version_keeps_and_goes_back(review_project, monkeypatch, tmp_path):
    p, _ = review_project
    fake_model(monkeypatch)
    refs = p.load("references")
    for r in refs:
        r["identity"] = library.identity(r)
    p.save("references", refs)
    thesis = p.load("thesis")
    thesis["citations"] = [cite(2, "It works on robots [2].", "Robots are hard."), cite(1, "Delays matter [1]."),
                           cite(2, "Old wording about cats [2].")]
    p.save("thesis", thesis)
    review.check_all(p, print)
    items = {i["sentence"]: i for i in review.load(p)["items"]}
    kept_key = items["It works on robots [2]."]["key"]
    review.decide(p, kept_key, "ok", "fine", items["It works on robots [2]."]["claim"], "partial")
    cats = items["Old wording about cats [2]."]
    review.decide(p, cats["key"], "fix", "", cats["claim"], "partial",
                  {"kind": "reword", "sentence": "New wording about cats and dogs [2]."})
    before = {i["key"]: i["verdict"] for i in review.load(p)["items"]}

    # version 2: sources 1 and 2 swap numbers, one sentence is reworded as agreed, one is new
    new_refs = [{**refs[1], "number": 1}, {**refs[0], "number": 2}, {**refs[2], "number": 3}]
    for r in new_refs:
        r.pop("identity")
    new_thesis = {"citations": [cite(1, "It works on robots [1].", "Robots are hard."), cite(2, "Delays matter [2]."),
                                cite(1, "New wording about cats and dogs [1]."), cite(3, "PID is common [3].")],
                  "tables": {}, "references": [dict(r) for r in new_refs]}

    def read(stage, say):
        kept = read_json(stage.data / "identities.json", {})
        rs = [{**r, "identity": kept.get(library.identity(r), library.identity(r))} for r in new_refs]
        stage.save("thesis", new_thesis)
        stage.save("references", rs)
    monkeypatch.setattr(workflow, "read", read)
    monkeypatch.setattr(workflow, "lookup", lambda stage, say: None)
    incoming = p.dir / "incoming"
    v2 = pdf(incoming / "thesis v2.pdf", "My thesis, second version")
    summary = versions.new_version(p, v2, None, print)

    assert (summary["same"], summary["changed"], summary["new"], summary["removed"], summary["renumbered"]) == (2, 1, 1, 0, 2)
    assert summary["fixes"][0]["status"] == "applied"
    assert p.manifest["version"] == 2 and p.pdf.name == "thesis v2.pdf" and not v2.exists()
    now = {i["key"]: i for i in review.load(p)["items"]}
    assert now[kept_key]["decision"]["decision"] == "ok" and now[kept_key]["verdict"] == "partial"
    assert now[kept_key]["reference"] == 1  # renumbered, still the same citation
    assert sum(1 for k in before if k in now and now[k]["verdict"] == before[k]) == 2
    changed = next(i for i in now.values() if "dogs" in i["sentence"])
    assert changed["was"]["sentence"] == "Old wording about cats [2]." and changed["was"]["fix_status"] == "applied"
    assert changed["verdict"] is None and changed["decision"] is None

    # analysing again asks only about the changed and the new claim
    asked = fake_model(monkeypatch)
    review.check_all(p, print)
    assert [len(a) for a in asked] == [1]  # only the reworded claim; source 3 has no PDF here
    assert [i["verdict"] for i in review.load(p)["items"] if i["reference"] == 1] == ["partial"] * 2

    versions.undo(p, print)
    assert p.manifest.get("version", 1) == 1 and p.pdf.name == "thesis.pdf"
    assert (incoming / "thesis v2.pdf").exists()
    back = {i["key"]: i for i in review.load(p)["items"]}
    assert set(back) == set(before) and back[kept_key]["decision"]["decision"] == "ok"
    assert back[cats["key"]]["decision"]["decision"] == "fix"


def test_a_different_thesis_is_refused(review_project, monkeypatch):
    p, _ = review_project
    refs = p.load("references")
    for r in refs:
        r["identity"] = library.identity(r)
    p.save("references", refs)
    other = {"citations": [cite(3, f"Unrelated sentence number {n} [3].") for n in range(3)], "tables": {}, "references": refs}
    monkeypatch.setattr(workflow, "read", lambda stage, say: (stage.save("thesis", other), stage.save("references", refs)))
    monkeypatch.setattr(workflow, "lookup", lambda stage, say: None)
    v2 = pdf(p.dir / "incoming" / "other.pdf", "Another thesis")
    try:
        versions.new_version(p, v2, None, print)
        raise AssertionError("should refuse")
    except SystemExit as e:
        assert "same thesis" in str(e)
    assert p.manifest.get("version", 1) == 1 and v2.exists() and not (p.dir / "versions" / "_incoming").exists()


def test_unused_folder_steps_aside(review_project):
    p, _ = review_project
    refs = p.load("references")
    old = p.sources / library.standard_name(refs[2])
    (old / "notes.txt").write_text("mine")
    # source 3 is replaced by another work whose folder would get exactly the same name
    other = {**refs[2], "key": "another", "doi": "10.9/another"}
    assert library.identity(other) != library.identity(refs[2]) and library.standard_name(other) == old.name
    gone = library.sync_folders(p, [*refs[:2], other])
    assert read_json(old / "source.json")["identity"] == library.identity(other) and not (old / "notes.txt").exists()
    assert len(gone) == 1 and (p.sources / gone[0] / "notes.txt").read_text() == "mine"
