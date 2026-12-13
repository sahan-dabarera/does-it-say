import pymupdf
import pytest

from refcheck import library, lookup, project, textutil, thesis_pdf


def ref(n, title, author, year, doi=None):
    return {"number": n, "key": f"k{title[:8]}", "raw": f"{author}. {title}. {year}", "title": title,
            "authors": [author], "year": year, "doi": doi}


REFS = [ref(1, "Markov Decision Processes with Delays and Asynchronous Cost Collection", "Katsikopoulos, K.", 2003, "10.1109/tac.2003.809799"),
        ref(2, "Domain Randomization for Transferring Deep Neural Networks", "Tobin, Josh", 2017),
        ref(3, "PID Control", "Åström, Karl", 2006)]


def pdf(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as d:
        d.new_page().insert_textbox((50, 50, 550, 800), text + "\n" + "body words " * 60)
        d.save(path)
    return path


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "PROJECTS", tmp_path / "projects")
    p = project.Project.create("T", pdf(tmp_path / "thesis.pdf", "My thesis"))
    library.sync_folders(p, REFS)
    return p


def test_text_helpers():
    assert textutil.clean_doi("https://doi.org/10.1016/S0004-3702(98)00023-X).") == "10.1016/s0004-3702(98)00023-x"
    text = "As Tan et al. [3] show, it works. Next one, cf. Fig. 2, fails."
    assert [text[a:b].strip() for a, b in textutil.sentence_spans(text)] == [
        "As Tan et al. [3] show, it works.", "Next one, cf. Fig. 2, fails."]


@pytest.mark.parametrize("raw,doi", [
    ("doi: 10. 1109/LRA.2016.2640362.", "10.1109/lra.2016.2640362"),
    ("doi: 10.1016/j.automatica.2013. 01.035.", "10.1016/j.automatica.2013.01.035"),
    ("doi: 10.1016/S0004-3702(98)00023- X.", "10.1016/s0004-3702(98)00023-x"),
    ("doi: 10.1109/37.375281. url: https://a.b/1", "10.1109/37.375281"),
    ("No identifier here, 2010.", None)])
def test_doi_broken_over_lines(raw, doi):
    assert thesis_pdf.printed_doi(raw) == doi


def test_citation_markers():
    assert thesis_pdf.expand("3, 5–7") == [3, 5, 6, 7]
    found = [m.group(1) for m in thesis_pdf.MARKER.finditer("a [3, Sec. 11.5] b [1, 4-6] c [0.5, 1] d [x]")]
    assert found == ["3", "1, 4-6"]


def record(**kw):
    return {"title": REFS[0]["title"], "authors": ["Katsikopoulos, K."], "year": [2003], "doi": None, **kw}


@pytest.mark.parametrize("change,status", [
    ({}, "verified"), ({"authors": []}, "incomplete"), ({"year": [1999]}, "check"),
    ({"authors": ["Smith, J."]}, "check"), ({"title": "Something else"}, "check"),
    ({"year": [2002], "doi": "10.48550/arxiv.1"}, "preprint")])
def test_status(change, status):
    rec = record(**change)
    assert lookup.judge(REFS[0], rec, lookup.compare(REFS[0], rec)) == status


def test_scan_files_sure_matches_and_asks_about_the_rest(proj):
    pdf(proj.inbox / "a.pdf", "Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin")
    pdf(proj.inbox / "b.pdf", "A Cookbook of Soups\nSome Cook")
    # cites reference 1 in passing, but is another paper
    pdf(proj.inbox / "c.pdf", "A Reply to Earlier Work\nJane Doe\nsee doi 10.1109/tac.2003.809799")
    (proj.inbox / "d.pdf").write_text("<html>Please log in</html>")
    result = library.scan(proj, REFS)
    assert [f["number"] for f in result["filed"]] == [2]
    assert {q["file"] for q in result["questions"]} == {"inbox/b.pdf", "inbox/c.pdf", "inbox/d.pdf"}
    assert result["missing"] == [1, 3]
    name = "002_Tobin_2017_Domain-Randomization-For-Transferring-Deep"
    assert (proj.sources / name / f"{name}.pdf").exists()


def test_swapped_numbers_keep_their_pdfs(proj):
    pdf(proj.inbox / "a.pdf", "Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin")
    library.scan(proj, REFS)
    swapped = [{**REFS[1], "number": 1}, {**REFS[0], "number": 2}, REFS[2]]
    assert library.sync_folders(proj, swapped) == []
    folder, saved = library.folders(proj)[library.identity(REFS[1])]
    assert folder.name.startswith("001_Tobin") and (folder / saved["file"]["name"]).exists()
    assert library.scan(proj, swapped)["missing"] == [2, 3]


def test_removed_pdf_becomes_missing_again(proj):
    pdf(proj.inbox / "a.pdf", "Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin")
    library.scan(proj, REFS)
    folder, saved = library.folders(proj)[library.identity(REFS[1])]
    (folder / saved["file"]["name"]).unlink()
    assert 2 in library.scan(proj, REFS)["missing"]


def test_similar_words_are_not_a_match(tmp_path):
    """Seen for real: a PPO paper was filed as Sutton's book."""
    book = ref(1, "Reinforcement Learning: An Introduction", "Sutton, Richard S.", 2018)
    paper = pdf(tmp_path / "x.pdf", "Implementation Matters\nLogan Engstrom\nprogress in deep reinforcement learning\n"
                                    "1 Introduction\nas shown by Sutton et al.")
    assert library.identify(paper, [book])[0] is None


def test_author_with_footnote_mark(tmp_path):
    r = ref(1, "Sim-to-Real: Learning Agile Locomotion For Quadruped Robots", "Tan, Jie", 2018)
    paper = pdf(tmp_path / "x.pdf", "Sim-to-Real: Learning Agile Locomotion For\nQuadruped Robots\nJie Tan1, Tingnan Zhang1,2")
    assert library.identify(paper, [r])[0] is r


def test_only_real_quotes_survive(tmp_path):
    from refcheck.grounding import PaperText, ground
    paper = PaperText(pdf(tmp_path / "x.pdf", "The learned gaits consume signifi-\ncantly less power, with a 35% reduction for "
                                              "galloping and 23% for trotting on the robot."))
    real = {"quote": "gaits consume significantly less power, with a 35% reduction for galloping", "page": 1}
    changed = {"quote": "gaits consume significantly less power, with a 45% reduction for galloping", "page": 1}
    invented = {"quote": "the robot was also tested on ice and gravel outdoors", "page": 1}

    def run(*evidence, verdict="supported", claim="It saves 35% power."):
        return ground({"evidence": list(evidence), "verdict": verdict, "reason": ""}, paper, claim)
    good = run(real)
    assert good["verdict"] == "supported" and good["evidence"][0]["match"] == "exact" and not good["look_closer"]
    assert len({b["page"] for b in good["evidence"][0]["boxes"]}) == 1
    assert run(changed)["verdict"] == "unverified"
    assert run(invented)["verdict"] == "unverified"
    assert len(run(real, invented)["dropped"]) == 1
    assert run(real, claim="It saves 50% power.")["look_closer"]
    assert run(verdict="not_found")["verdict"] == "not_found"


def test_greek_and_section_numbers_do_not_trip_the_quote_check():
    from refcheck.grounding import letters, numbers
    assert letters("Clipping, ϵ = 0.2 0.82") == letters("Clipping,  = 0.2 0.82")
    assert numbers("clip(r, 1 − ϵ) uses 64 units (Sec. 6.1, Table 3)") == {"64"}


QUOTE = "Randomizing the simulator lets a detector trained without real images work on a real robot"


@pytest.fixture
def review_project(proj, monkeypatch):
    """One paper on file, one missing, and a fake model that always answers 'partial'."""
    from refcheck import checker
    pdf(proj.inbox / "a.pdf", f"Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin\n{QUOTE}.")
    refs = [{**r, "manual": False, "lookup": {"status": "verified", "notes": []}} for r in REFS]
    box = [{"page": 1, "rect": [50, 50, 90, 60]}]

    def cite(n, sentence):
        return {"reference": n, "marker": f"[{n}]", "page": 1, "sentence": sentence, "before": "", "after": "",
                "where": "body", "marker_boxes": box, "sentence_boxes": box}
    proj.save("thesis", {"citations": [cite(2, "It works on robots [2]."), cite(1, "Delays matter [1].")], "tables": {}})
    proj.save("references", refs)
    calls = []

    def ask(prompt, schema, system, model="", effort="", pdf=None, timeout=0):
        calls.append("claims" if schema is checker.CLAIMS_SCHEMA else "check")
        if schema is checker.CLAIMS_SCHEMA:
            items = [{"id": "c1", "claim": "Randomization works on robots.", "type": "factual"}]
        else:
            items = [{"id": "q1", "evidence": [{"quote": QUOTE, "page": 1}], "reason": "r", "verdict": "partial"}]
        return {"items": items}, {"model": ["fake"]}
    monkeypatch.setattr(checker, "ask", ask)
    return proj, calls


def test_check_review_and_resume(review_project):
    from refcheck import review
    p, calls = review_project
    log = []
    review.check_all(p, log.append)
    assert calls == ["claims", "check"] and log[-1].startswith("Done: 1 papers")
    first, second = review.load(p)["items"]
    assert (first["colour"], second["colour"]) == ("yellow", "grey") and first["evidence"][0]["boxes"]
    review.check_all(p, log.append)
    assert calls == ["claims", "check"]  # nothing is asked twice

    review.decide(p, first["key"], "fix", "reword", first["claim"], first["verdict"])
    review.edit_claim(p, first["key"], "Another claim.")
    item = next(i for i in review.load(p)["items"] if i["key"] == first["key"])
    assert item["stale"] and item["changed"] and item["colour"] == "grey" and item["decision"]["note"] == "reword"
    review.edit_claim(p, first["key"], "")
    item = review.load(p)["items"][0]
    assert item["colour"] == "yellow" and not item["changed"]


def test_limit_keeps_progress(review_project, monkeypatch):
    from refcheck import checker, engine, review
    p, calls = review_project
    real = checker.ask

    def limited(prompt, schema, *a, **k):
        if schema is not checker.CLAIMS_SCHEMA:
            raise engine.LimitReached("resets 5pm")
        return real(prompt, schema, *a, **k)
    monkeypatch.setattr(checker, "ask", limited)
    log = []
    review.check_all(p, log.append)
    assert "Usage limit reached" in log[-1] and review.load(p)["items"][0]["claim"]


def test_server_is_local_only(review_project):
    from fastapi.testclient import TestClient

    from refcheck.server import app
    web = TestClient(app, base_url="http://localhost")
    assert len(web.get("/api/T/review").json()["items"]) == 2
    assert web.get("/api/T/page/thesis/1").headers["content-type"] == "image/jpeg"
    assert web.get("/api/T/page/1/1").status_code == 404
    assert web.get("/api/Nope/review").status_code == 404
    assert web.get("/api/T/review", headers={"Host": "evil.com"}).status_code == 403
    assert web.post("/api/T/stop", json={}, headers={"Origin": "https://evil.com"}).status_code == 403
    assert web.post("/api/T/stop", content="{}").status_code == 415
    assert web.post("/api/T/decision", json={"key": "k", "decision": "maybe"}).status_code == 422
