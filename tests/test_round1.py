"""Deciding, fixes, chat, report, web pages and managing theses."""
import os
import time

import pytest
from fastapi.testclient import TestClient
from test_reading import SMITH, book
from test_refcheck import QUOTE, REFS, pdf, proj, review_project  # noqa: F401

from refcheck import chat, engine, final_report, jobs, library, project, reading, review, sources, webpage, workflow
from refcheck.server import app


@pytest.fixture
def web(review_project, monkeypatch):  # noqa: F811
    p, _ = review_project
    monkeypatch.setattr(jobs, "jobs", {})
    workflow.scan(p, lambda t: None)
    client = TestClient(app, base_url="http://localhost")
    client.post("/api/T/check", json={"only": [2]})
    for _ in range(200):
        if not jobs.active("T"):
            break
        time.sleep(.02)
    return client, p


def items(client):
    return client.get("/api/T/review").json()["items"]


def decide(client, item, decision, note="", fix=None):
    return client.post("/api/T/decision", json={"key": item["key"], "decision": decision, "note": note, "fix": fix,
                                                 "claim": item["claim"], "verdict": item["verdict"]})


def test_fix_details_and_done(web):
    client, p = web
    first = next(i for i in items(client) if i["verdict"])
    fix = {"kind": "reword", "sentence": "  A  new\nsentence [2]. ", "needs": ""}
    saved = decide(client, first, "fix", fix=fix).json()
    assert saved["fix"] == {"kind": "reword", "sentence": "A new sentence [2].", "needs": ""}
    assert decide(client, first, "fix", fix={"kind": "magic"}).status_code == 409
    client.post("/api/T/done", json={"keys": [first["key"]], "done": True})
    report = client.get("/api/T/report").json()
    assert report["fixes"][0]["new"] == ["A new sentence [2]."] and report["fixes"][0]["done"]
    assert report["counts"]["fix"] == 1 and report["counts"]["left"] == len(items(client)) - 1
    # a changed fix is not done any more; switching to OK and back keeps the text
    decide(client, first, "fix", fix={**fix, "sentence": "Other."})
    assert not client.get("/api/T/report").json()["fixes"][0]["done"]
    decide(client, first, "ok", fix={**fix, "sentence": "Other."})
    assert client.get("/api/T/report").json()["fixes"] == []
    assert next(i for i in items(client) if i["key"] == first["key"])["decision"]["fix"]["sentence"] == "Other."
    text = client.get("/api/T/report.md").text
    assert "## Checked and OK" in text and "Other." not in text.split("## Checked and OK")[0].split("## Fixes")[1]


def test_report_groups_one_sentence(review_project):  # noqa: F811
    p, _ = review_project
    review.check_all(p, lambda t: None)
    one, other = review.load(p)["items"][:2]
    other = {**other, "page": one["page"], "sentence": one["sentence"]}
    for i, kind in ((one, "reword"), (other, "source")):
        review.decide(p, i["key"], "fix", "a note", i["claim"], i["verdict"], {"kind": kind, "sentence": "New.", "needs": "x" if kind == "source" else ""})
    real = review.load
    p_items = real(p)
    for i in p_items["items"]:
        if i["key"] == other["key"]:
            i.update(page=one["page"], sentence=one["sentence"])
    review.load = lambda project: p_items
    try:
        r = final_report.build(p)
    finally:
        review.load = real
    assert len(r["fixes"]) == 1 and r["fixes"][0]["new"] == ["New."] and len(r["fixes"][0]["items"]) == 2
    assert r["replace"][0]["uses"][0]["needs"] == "x"
    md = final_report.markdown(r)
    assert "Use a different source" in md and "Change the wording" in md and "LaTeX key" in md


def test_sources_without_a_pdf_are_decided_by_hand(web, tmp_path):
    client, p = web
    assert client.post("/api/T/unavailable", json={"number": 2, "yes": True}).status_code == 409  # it has a PDF
    client.post("/api/T/unavailable", json={"number": 1, "yes": True})
    row = next(r for r in client.get("/api/T/sources").json()["rows"] if r["number"] == 1)
    assert row["status"] == "hand" and row["unavailable"]
    mine = [i for i in items(client) if i["reference"] == 1]
    assert mine and all(i["by_hand"] for i in mine)
    assert decide(client, mine[0], "hand").status_code == 409  # where was it checked?
    assert decide(client, mine[0], "hand", "library copy p. 3").status_code == 200
    report = client.get("/api/T/report").json()
    assert report["hand"][0]["note"] == "library copy p. 3"
    # kept without a check, then the PDF arrives and it is checked: decide again
    decide(client, mine[0], "keep")
    assert next(i for i in items(client) if i["key"] == mine[0]["key"])["reviewed"]
    library.assign(p, REFS, pdf(tmp_path / "k.pdf", "Markov Decision Processes with Delays\nKatsikopoulos " + QUOTE), 1)
    assert not library.by_number(p, REFS, 1)[1].get("unavailable")
    review.check_all(p, lambda t: None, only=[1])
    now = next(i for i in items(client) if i["key"] == mine[0]["key"])
    assert now["verdict"] and now["outdated"] and not now["reviewed"]


def test_placeholder_pdfs_are_refused(proj, tmp_path):  # noqa: F811
    salad = "Brain ventricles Plastics industry Sorting Computer security Speech synthesis Very large scale integration " * 8
    path = tmp_path / "f.pdf"
    with __import__("pymupdf").open() as d:
        for _ in range(3):
            d.new_page().insert_textbox((50, 50, 550, 800), salad)
        d.save(path)
    assert reading.filler(reading.page_texts(path))
    assert not reading.filler(["The robot follows the path, and it is in the lab for the test of the controller. " * 5] * 3)
    assert not reading.filler(["Der Roboter folgt dem Pfad, und die Regelung ist in dem Labor mit einer Kamera. " * 5] * 3)
    library.assign(proj, REFS, path, 2)
    assert "placeholder" in library.why_not(library.by_number(proj, REFS, 2)[1])


def test_web_pages(web, tmp_path, monkeypatch):
    client, p = web
    assert webpage.printed_link("Ref. https : / / mujoco . readthedocs . io / en / stable / XML . html. Entry for x") == \
        "https://mujoco.readthedocs.io/en/stable/XML.html"
    assert webpage.suggest({"url": None, "raw": "See https://doi.org/10.1/x"}) is None
    for bad in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "mujoco.org", "https://a b.org"):
        with pytest.raises(SystemExit):
            webpage.save(bad, tmp_path)

    class Page:
        status_code, headers, text = 200, {"content-type": "text/html"}, "<title>MuJoCo &amp; XML</title>"
    real_look = webpage.look
    monkeypatch.setattr(webpage, "look", lambda url: Page)
    monkeypatch.setattr(webpage, "print_page", lambda url, path: pdf(path, "MuJoCo XML Reference\ntimestep: real, 0.002"))
    got = client.post("/api/T/web-page", json={"number": 3, "url": "https://example.org/x"})
    assert got.status_code == 200 and got.json()["title"] == "MuJoCo & XML"
    saved = library.by_number(p, REFS, 3)[1]["file"]
    assert saved["web"]["url"] == "https://example.org/x" and saved["original_name"] == "MuJoCo & XML.pdf"
    assert client.get("/api/T/report").json()["web"][0]["reference"] == 3
    Page.status_code = 403
    monkeypatch.setattr(webpage, "look", real_look)
    monkeypatch.setattr(webpage.httpx.Client, "get", lambda self, url: Page)
    assert "Ctrl+P" in client.post("/api/T/web-page", json={"number": 3, "url": "https://example.org/y"}).json()["detail"]


def test_rename_and_remove(web, monkeypatch):
    client, p = web
    assert client.post("/api/T/rename", json={"name": " "}).status_code == 422
    assert client.post("/api/T/rename", json={"name": "Renamed: v2"}).json() == {"name": "Renamed v2"}
    assert not p.dir.exists() and client.get("/api/Renamed v2/review").status_code == 200
    project.Project.create("Other", pdf(p.dir.parent.parent / "o.pdf", "x"))
    assert client.post("/api/Renamed v2/rename", json={"name": "Other"}).status_code == 409
    gone = []
    monkeypatch.setattr(project, "recycle", lambda folder: gone.append(folder))
    monkeypatch.setattr(chat, "running", {("Other", "k")})
    assert client.post("/api/Other/recycle", json={}).status_code == 409
    monkeypatch.setattr(chat, "running", set())
    assert client.post("/api/Other/recycle", json={}).status_code == 200 and gone[0].name == "Other"


@pytest.mark.skipif(not os.environ.get("REFCHECK_REAL_RECYCLE"), reason="puts a folder in the real Recycle Bin")
def test_recycle_bin_for_real(tmp_path):
    folder = tmp_path / "Recycle me"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "a.txt").write_text("x")
    project.recycle(folder)
    assert not folder.exists()


def wait(p, key):
    for _ in range(300):
        if not chat.busy(p.name):
            return chat.view(p, key)
        time.sleep(.02)
    raise AssertionError("no answer")


def test_chat(web, monkeypatch):
    client, p = web
    item = next(i for i in items(client) if i["reference"] == 2)
    sent = []

    def ask(content, schema, system, model, effort):
        sent.append(content)
        need = {"pages": [1] if len(sent) == 1 else [], "sections": [], "terms": []}
        return {"reply": "It is fine.", "quotes": [{"quote": QUOTE[:60], "page": 1}, {"quote": "words that are nowhere in it at all", "page": 1}],
                "suggestion": {"kind": "reword", "sentence": " New [2]. ", "needs": ""}, "need": need}, {"cache_write": 1}
    monkeypatch.setattr(chat, "ask", ask)
    assert client.post("/api/T/chat", json={"key": item["key"], "text": "Is it fine?"}).json()["busy"]
    got = wait(p, item["key"])
    assert [m["role"] for m in got["messages"]] == ["you", "claude"] and not got["error"]
    quotes = got["messages"][1]["quotes"]
    assert quotes[0]["match"] == "exact" and quotes[0]["boxes"] and quotes[1]["match"] is None
    assert got["messages"][1]["suggestion"]["sentence"] == "New [2]."
    # it asked to see page 1: shown as a picture, then asked again; the second request starts like the first
    assert len(sent) == 2 and sent[1][:len(sent[0])] == sent[0] and sent[1][-1]["type"] == "document"
    sent.clear()
    client.post("/api/T/chat", json={"key": item["key"], "text": "And now?"})
    wait(p, item["key"])
    assert "Is it fine?" in str(sent[0]) and "It is fine." in str(sent[0])
    assert next(i for i in items(client) if i["key"] == item["key"])["chat"]

    def fail(*a, **k):
        raise engine.LimitReached("used up", "five_hour", 2000000000)
    monkeypatch.setattr(chat, "ask", fail)
    client.post("/api/T/chat", json={"key": item["key"], "text": "Third"})
    got = wait(p, item["key"])
    assert "limit" in got["error"] and got["messages"][-1]["text"] == "Third"
    monkeypatch.setattr(chat, "ask", ask)
    client.post("/api/T/chat", json={"key": item["key"], "text": "Fourth"})
    got = wait(p, item["key"])
    assert got["messages"][-2]["text"] == "Third\n\nFourth" and not got["error"]
    assert client.post("/api/T/chat", json={"key": "0" * 16, "text": "x"}).status_code == 409
    assert client.get("/api/T/chat/..%2Fthesis").status_code == 404
    client.post("/api/T/chat-clear", json={"key": item["key"]})
    assert wait(p, item["key"])["messages"] == [] and list(p.runs.glob("chat_*.json"))


def test_chat_without_a_pdf(web, monkeypatch):
    client, p = web
    item = next(i for i in items(client) if i["reference"] == 1)
    sent = []
    monkeypatch.setattr(chat, "ask", lambda content, *a: (sent.append(content) or {
        "reply": "No copy.", "quotes": [], "suggestion": {"kind": "none", "sentence": "", "needs": ""},
        "need": {"pages": [3], "sections": [], "terms": ["x"]}}, {}))
    client.post("/api/T/chat", json={"key": item["key"], "text": "What does it say?"})
    got = wait(p, item["key"])
    assert "no readable copy" in sent[0][0]["text"] and got["messages"][-1]["suggestion"] is None
    assert "no further pages" in sent[1][-1]["text"]


def test_chat_finds_more_pages_of_a_long_source(proj, tmp_path, monkeypatch):  # noqa: F811
    path = book(tmp_path / "b.pdf")
    c = {"pages": [1, 2, 3], "messages": []}
    found = chat.more(c, {"pages": [5, 999], "sections": [], "terms": ["Smith predictor"]}, path, False)
    assert found == [{"role": "pages", "pages": [70, 71]}, {"role": "pictures", "pages": [5]}]  # the chapter starts on 70
    c["messages"] += found
    assert chat.more(c, {"pages": [5], "sections": [], "terms": ["Smith predictor"]}, path, False) == []
    sent = chat.parts({**c, "context": "{}"}, path, False)
    assert SMITH in sent[-3]["text"] and sent[-2]["text"].startswith("Page 5 of") and sent[-1]["type"] == "document"


def test_rename_waits_for_a_file_that_is_open_for_a_moment(proj):
    import threading
    held = open(proj.pdf, "rb")  # Windows does not let a folder move while a file in it is open
    threading.Timer(.4, held.close).start()
    renamed = proj.rename("Renamed")
    assert renamed.dir.exists() and not proj.dir.exists() and renamed.manifest["name"] == "Renamed"


def test_saving_while_another_thread_reads(tmp_path):
    """The chat page reads a chat every 1.5 s while the answer is being saved; on Windows that used to fail."""
    import threading
    from refcheck.project import read_json, write_json
    path, errors, failed, stop = tmp_path / "chat.json", [], [], threading.Event()
    write_json(path, {"n": 0})

    def reader():
        while not stop.is_set():
            try:
                assert "n" in read_json(path)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

    threads = [threading.Thread(target=reader) for _ in range(3)]
    [t.start() for t in threads]
    try:
        def writer(k):
            try:
                for n in range(150):
                    write_json(path, {"n": n, "k": k, "text": "x" * 20000})
            except Exception as e:  # noqa: BLE001
                failed.append(e)
        writers = [threading.Thread(target=writer, args=(k,)) for k in range(2)]
        [t.start() for t in writers]
        [t.join() for t in writers]
    finally:
        stop.set()
        [t.join() for t in threads]
    assert not errors and read_json(path)["n"] == 149 and list(tmp_path.glob("*.tmp")) == []
    assert not failed
