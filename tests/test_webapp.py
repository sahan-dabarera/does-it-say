"""The web app: uploading, matching, background jobs and waiting for the usage limit."""
import time

import pymupdf
import pytest
from fastapi.testclient import TestClient
from test_refcheck import QUOTE, REFS, pdf, proj, ref, review_project  # noqa: F401

from refcheck import bibcheck, checker, engine, jobs, latex, library, project, sources, workflow
from refcheck.grounding import PaperText, ground
from refcheck.server import app

TOBIN = "Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin"


@pytest.fixture
def web(review_project, monkeypatch):  # noqa: F811
    p, _ = review_project
    monkeypatch.setattr(jobs, "jobs", {})
    workflow.scan(p, lambda t: None)
    return TestClient(app, base_url="http://localhost"), p


def send(web, path, file, **headers):
    return web.post(path, content=file.read_bytes(), headers={"Content-Type": "application/pdf", "X-Filename": file.name, **headers})


def rows(web):
    return {r["number"]: r for r in web.get("/api/T/sources").json()["rows"]}


def finish(name="T"):
    for _ in range(200):
        if not jobs.active(name):
            return jobs.view(name)
        time.sleep(.02)
    raise AssertionError("job did not finish")


# ---------- matching ----------
def scan_pdf(path, title=""):
    with pymupdf.open() as d:
        for _ in range(3):
            d.new_page().draw_rect((50, 50, 300, 300), fill=(0, 0, 0))
        d.set_metadata({"title": title})
        d.save(path)
    return path


def test_names_only_decide_together_with_the_author(tmp_path):
    body = "Vol. 3\nJosh Tobin\nAbstract"
    named = pdf(tmp_path / "Domain_Randomization_for_Transferring_Deep_Neural_Networks.pdf", body)
    assert library.identify(named, REFS)[0] is REFS[1]
    stranger = pdf(tmp_path / "x" / named.name, "Vol. 3\nAnn Other\nAbstract")
    match, _, likely = library.identify(stranger, REFS)
    assert match is None and likely[0]["number"] == 2
    scan = scan_pdf(tmp_path / "scan.pdf", REFS[1]["title"])
    match, why, likely = library.identify(scan, REFS)
    assert match is None and "scan" in why and likely[0]["number"] == 2


def test_arxiv_number_in_file_name(tmp_path):
    r = {**ref(1, "Proximal Policy Optimization Algorithms", "Schulman, John", 2017), "arxiv": "1707.06347"}
    path = pdf(tmp_path / "1707.06347v2.pdf", "Proximal Policy Optimisation Algorithms\nJohn Schulman")
    assert library.identify(path, [r])[0] is r
    assert library.identify(pdf(tmp_path / "1707.06348.pdf", "Proximal Policy Optimisation Algorithms\nJohn Schulman"), [r])[0] is None


def test_same_source_listed_twice_shares_one_pdf(proj):  # noqa: F811
    refs = [*REFS, {**REFS[1], "number": 4, "key": "again"}]
    assert library.duplicates(refs) == {2: [4], 4: [2]}
    library.sync_folders(proj, refs)
    pdf(proj.inbox / "a.pdf", TOBIN)
    result = library.scan(proj, refs)
    assert [f["number"] for f in result["filed"]] == [2, 4] and result["missing"] == [1, 3]
    library.remove(proj, refs, 4)
    assert library.scan(proj, refs)["missing"] == [1, 2, 3, 4]
    assert [f.name for f in proj.unmatched.iterdir()] == ["a.pdf"]


def test_damaged_pdf_in_a_source_folder_is_a_question(proj):  # noqa: F811
    folder, _ = library.folders(proj)[library.identity(REFS[0])]
    (folder / "x.pdf").write_text("<html>log in</html>")
    result = library.scan(proj, REFS)
    assert result["missing"] == [1, 2, 3] and "not a PDF" in result["questions"][0]["reason"]


def test_scans_are_never_called_supported(tmp_path):
    paper = PaperText(scan_pdf(tmp_path / "s.pdf"))
    assert paper.scanned
    r = ground({"evidence": [{"quote": "a quote nobody can check in here", "page": 99}], "verdict": "supported", "reason": ""}, paper, "c")
    assert r["verdict"] == "unverified" and r["evidence"][0]["page"] == 3 and r["evidence"][0]["boxes"] == []


# ---------- bibliography ----------
def test_bib_check(tmp_path):
    f = tmp_path / "a.bib"
    f.write_text("""@article{a, title={Markov Decision Processes}, author={Doe, J}, year=2003}
@article{b, title={Markov Decision Processes}, author={Doe, J}, year=2003}
@article{c, title={Never Cited Anywhere}, author={Roe, R}}""", "utf-8")
    bib = latex.parse_bib(f)
    refs = [{"number": 1, "key": "a", "raw": "r", "details_from": "bib", "doi": "10.1/x", "lookup": {"status": "verified", "notes": []}, **{k: bib["a"][k] for k in ("title", "authors", "year")}},
            {"number": 2, "key": None, "raw": "Unknown entry", "details_from": "pdf", "doi": None, "title": None, "authors": [], "year": None, "lookup": {"status": "not_found", "notes": []}}]
    found = {c["kind"]: [i["id"] for i in c["items"]] for c in bibcheck.check(refs, bib)}
    assert found == {"not_found": ["[2]"], "no_entry": ["[2]"], "doi_available": ["a"], "bib_duplicate": ["a, b"], "never_cited": ["b", "c"]}
    assert "bib_duplicate" not in {c["kind"] for c in bibcheck.check(refs, {})}


# ---------- uploading ----------
def test_upload_match_replace_remove(web, tmp_path):
    web, p = web
    assert rows(web)[2]["status"] == "ready" and rows(web)[1]["status"] == "missing"
    filed = pdf(tmp_path / "copy.pdf", "x")
    folder, saved = library.folders(p)[library.identity(REFS[1])]
    filed.write_bytes((folder / saved["file"]["name"]).read_bytes())
    assert "already filed as [2]" in send(web, "/api/T/upload", filed).json()["duplicate"]

    login = tmp_path / "login.pdf"
    login.write_text("<html>Please log in</html>")
    assert send(web, "/api/T/upload", login).status_code == 422 and not list(p.inbox.iterdir())

    # a second version of the same paper is a question, not a guess
    assert "file" in send(web, "/api/T/upload", pdf(tmp_path / "v2.pdf", TOBIN + "\nsecond version")).json()
    web.post("/api/T/scan", json={})
    question, = web.get("/api/T/sources").json()["questions"]
    assert "already has a different PDF" in question["reason"] and question["likely"][0]["number"] == 2
    assert web.post("/api/T/assign", json={"file": question["file"], "number": 2}).status_code == 409
    assert web.post("/api/T/assign", json={"file": question["file"], "number": 2, "replace": True}).status_code == 200
    got = web.get("/api/T/sources").json()
    assert not got["questions"] and got["aside"] == ["_unmatched/a.pdf"] and rows(web)[2]["file"]["original_name"] == "v2.pdf"

    # uploaded for the wrong source: a warning first
    other = send(web, "/api/T/upload?source=1", pdf(tmp_path / "v3.pdf", TOBIN + "\nthird")).json()
    assert "looks like [2]" in other["doubt"]
    web.post("/api/T/aside", json={"file": other["file"]})
    assert web.post("/api/T/remove", json={"number": 2}).status_code == 200
    assert web.post("/api/T/remove", json={"number": 2}).status_code == 409


def test_files_outside_the_project_are_out_of_reach(web, tmp_path):
    web, p = web
    secret = pdf(tmp_path / "secret.pdf", "secret")
    for f in ("../../secret.pdf", str(secret), "thesis/thesis.pdf", "data/thesis.json"):
        assert web.get("/api/T/waiting", params={"file": f}).status_code == 404
        assert web.post("/api/T/aside", json={"file": f}).status_code == 404
    assert "file" in send(web, "/api/T/upload", secret, **{"X-Filename": "..%2F..%2Fevil%3A.pdf"}).json()
    assert [f.parent for f in tmp_path.rglob("*evil*")] == [p.inbox]
    assert project.safe_name("CON.pdf") == "_CON.pdf" and project.safe_name(" .. ") == "file"


def test_new_thesis(web, tmp_path, monkeypatch):
    web, _ = web
    monkeypatch.setattr(workflow, "prepare", lambda p, say: say("read"))
    thesis = pdf(tmp_path / "My thesis.pdf", "text")
    assert send(web, "/api/new", thesis, **{"X-Name": "New%20one"}).json() == {"name": "New one"}
    assert finish("New one")["state"] == "done"
    assert send(web, "/api/new", thesis, **{"X-Name": "New%20one"}).status_code == 409
    assert send(web, "/api/new", thesis, **{"X-Name": "..%2F"}).status_code == 422
    assert web.post("/api/New one/scan", json={}).status_code == 409
    assert {x["name"] for x in web.get("/api/projects").json()} == {"T", "New one"}
    for page in ("/", "/p/T/thesis", "/p/T/sources", "/p/T/review", "/web/common.js"):
        assert web.get(page).status_code == 200
    assert web.get("/web/..%2Fserver.py").status_code == 404


# ---------- analysing ----------
def test_analyse_marks_papers_done(web):
    web, p = web
    assert not rows(web)[2]["checked"]
    assert web.post("/api/T/check", json={"only": []}).status_code == 422
    web.post("/api/T/check", json={"only": [2]})
    assert finish()["papers"] == [{"number": 2, "state": "done", "note": ""}]
    assert rows(web)[2]["checked"] and sources.counts(p)["ready"] == 1


def limited(monkeypatch, window, fails=1):
    real, left = checker.ask, [fails]

    def ask(*a, **k):
        if left[0]:
            left[0] -= 1
            raise engine.LimitReached("used up", window, time.time() + 1)
        return real(*a, **k)
    monkeypatch.setattr(checker, "ask", ask)


def test_waits_for_the_limit_and_continues(web, monkeypatch):
    web, _ = web
    limited(monkeypatch, "five_hour")
    monkeypatch.setattr(jobs, "GRACE", 0)
    web.post("/api/T/check", json={"only": [2]})
    job = finish()
    assert job["state"] == "done" and any("Waiting for the limit" in line for line in job["log"])


@pytest.mark.parametrize("window,auto", [("seven_day", True), ("five_hour", False)])
def test_does_not_wait_when_it_should_not(web, monkeypatch, window, auto):
    web, _ = web
    limited(monkeypatch, window)
    web.post("/api/T/check", json={"only": [2], "auto": auto})
    job = finish()
    assert job["state"] == "limit" and job["papers"][0]["state"] == "waiting" and job["resume_at"]
    web.post("/api/T/check", json={"only": [2]})
    assert finish()["state"] == "done"


def test_waiting_can_be_cancelled(web, monkeypatch):
    web, _ = web
    limited(monkeypatch, "five_hour")
    web.post("/api/T/check", json={"only": [2]})
    for _ in range(100):
        if jobs.view("T")["state"] == "waiting":
            break
        time.sleep(.02)
    assert web.post("/api/T/check", json={"only": [2]}).status_code == 409
    web.post("/api/T/stop", json={})
    assert finish()["state"] == "stopped"


def test_again_asks_again_once(web, review_project):  # noqa: F811
    web, _ = web
    _, calls = review_project
    for again in (False, False, True):
        web.post("/api/T/check", json={"only": [2], "again": again})
        finish()
    assert calls == ["claims", "check", "check"]


def test_which_limit_was_hit():
    info = {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": 100,
            "unifiedWindows": {"five_hour": {"status": "rejected", "resetsAt": 100}, "seven_day": {"status": "allowed", "resetsAt": 900}}}
    assert engine.reset_time([info]) == ("five_hour", 100)
    info["unifiedWindows"]["seven_day"]["status"] = "rejected"
    assert engine.reset_time([info]) == ("seven_day", 900)
    assert engine.reset_time([]) == (None, None)
