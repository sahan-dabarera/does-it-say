import httpx
import pytest

from refcheck import freepdf, library, project
from refcheck.project import read_json

from test_refcheck import REFS, pdf, ref

TOBIN = "Domain Randomization for Transferring Deep Neural Networks\nJosh Tobin"
WITH_IDS = [REFS[0], {**REFS[1], "doi": "10.48550/arxiv.1703.06907"}, REFS[2]]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(freepdf, "PAUSE", {})
    monkeypatch.setattr(freepdf, "DEFAULT_PAUSE", 0)
    # the real scan also writes the sources list, which needs a fully read thesis
    monkeypatch.setattr(freepdf.workflow, "scan", lambda p, say: library.scan(p, p.load("references")))
    p = project.Project.create("T", pdf(tmp_path / "thesis.pdf", "My thesis"))
    return p


class Fake(freepdf.Fetcher):
    """Free copies from a table: number -> list of (url, text of the PDF, or a reason it fails)."""
    def __init__(self, table):
        self.table, self.asked = table, []

    def places(self, ref):
        self.asked.append(ref["number"])
        return [url for url, _ in self.table.get(ref["number"], [])]

    def download(self, url, path):
        for n, rows in self.table.items():
            for u, what in rows:
                if u == url:
                    if what.startswith("FAIL "):
                        return what[5:]
                    pdf(path, what)
                    return None


def saved(p, r):
    return library.folders(p)[library.identity(r)][1]


def test_files_sure_copies_and_asks_about_doubtful_ones(proj):
    proj.save("references", WITH_IDS)
    library.sync_folders(proj, WITH_IDS)
    fake = Fake({1: [("https://a/1.pdf", "A Cookbook of Soups\nSome Cook")], 2: [("https://arxiv.org/pdf/x", TOBIN)]})
    results = freepdf.find_free(proj, say=lambda s: None, fetcher=fake)
    assert fake.asked == [1, 2]  # [3] has no DOI or arXiv number
    assert results[2]["result"] == "filed" and saved(proj, WITH_IDS[1])["file"]["original_name"] == "free_002.pdf"
    assert results[1]["result"] == "question" and (proj.inbox / "free_001.pdf").exists()
    assert not saved(proj, WITH_IDS[0]).get("file")
    assert saved(proj, WITH_IDS[0])["free"]["result"] == "question"
    assert not list(proj.inbox.glob("*.part"))


def test_no_free_copy_and_failed_downloads_are_remembered(proj):
    proj.save("references", WITH_IDS)
    library.sync_folders(proj, WITH_IDS)
    fake = Fake({2: [("https://x/2", "FAIL the site gave a web page instead of the PDF")]})
    results = freepdf.find_free(proj, say=lambda s: None, fetcher=fake)
    assert results[1] == {"result": "none", "note": "No free copy is known."}
    assert results[2]["result"] == "failed" and "web page" in results[2]["note"]
    assert saved(proj, WITH_IDS[1])["free"]["result"] == "failed"
    assert not list(proj.inbox.glob("*.pdf"))


def test_papers_you_cannot_get_and_second_listings_are_skipped(proj):
    again = {**ref(4, "Domain Randomization (again)", "Tobin, Josh", 2017, "10.48550/arxiv.1703.06907"), "key": "k4"}
    twice = [*WITH_IDS, again]
    proj.save("references", twice)
    library.sync_folders(proj, twice)
    library.set_unavailable(proj, twice, 1, True)
    fake = Fake({})
    freepdf.find_free(proj, say=lambda s: None, fetcher=fake)
    assert fake.asked == [2]


def test_stops_when_asked(proj):
    proj.save("references", WITH_IDS)
    library.sync_folders(proj, WITH_IDS)
    fake = Fake({})
    assert freepdf.find_free(proj, say=lambda s: None, cancelled=lambda: True, fetcher=fake) == {}
    assert fake.asked == []


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_download_accepts_only_pdfs(tmp_path, monkeypatch):
    monkeypatch.setattr(freepdf, "DEFAULT_PAUSE", 0)
    good = pdf(tmp_path / "src.pdf", TOBIN).read_bytes()

    def handler(request):
        return {"/good": httpx.Response(200, content=good),
                "/html": httpx.Response(200, content=b"<html>Sign in</html>"),
                "/gone": httpx.Response(403)}[request.url.path]
    f = freepdf.Fetcher(client(handler))
    assert f.download("https://h/good", tmp_path / "a.pdf") is None and (tmp_path / "a.pdf").read_bytes() == good
    assert "web page" in f.download("https://h/html", tmp_path / "b.pdf") and not (tmp_path / "b.pdf").exists()
    assert "403" in f.download("https://h/gone", tmp_path / "c.pdf")
    monkeypatch.setattr(freepdf, "MAX_BYTES", 100)
    assert "80 MB" in f.download("https://h/good", tmp_path / "d.pdf") and not (tmp_path / "d.pdf").exists()
    assert not list(tmp_path.glob("*.part"))


def test_places_arxiv_first_then_open_access_pdfs(monkeypatch):
    monkeypatch.setattr(freepdf, "DEFAULT_PAUSE", 0)
    sent = []

    def handler(request):
        sent.append(str(request.url))
        if "doi:10.1/found" in request.url.path:
            return httpx.Response(200, json={
                "best_oa_location": {"is_oa": True, "pdf_url": "https://repo/a.pdf"},
                "locations": [{"is_oa": True, "pdf_url": "https://repo/a.pdf"},
                              {"is_oa": False, "pdf_url": "https://publisher/paywalled.pdf"},
                              {"is_oa": True, "pdf_url": None, "landing_page_url": "https://repo/landing"}]})
        return httpx.Response(404)
    f = freepdf.Fetcher(client(handler))
    assert f.places({"doi": "10.1/found"}) == ["https://repo/a.pdf"]
    assert f.places({"doi": "10.1/unknown"}) == []
    assert f.places({"doi": "10.48550/arXiv.1703.06907"}) == ["https://arxiv.org/pdf/1703.06907"]
    assert f.places({"arxiv": "2206.14176", "doi": None}) == ["https://arxiv.org/pdf/2206.14176"]
    assert all("api.openalex.org" in u for u in sent) and len(sent) == 2  # arXiv numbers need no lookup


def test_an_arxiv_record_gives_the_authors_but_not_the_year():
    from refcheck import workflow
    r = {"title": "A Survey", "authors": [], "year": 2023, "venue": None, "details_from": "pdf"}
    rec = {"title": "A Survey", "authors": ["Prudencio, Rafael"], "year": [2022], "venue": "arXiv"}
    workflow.adopt(r, {"status": "preprint", "record": rec})
    assert r == {"title": "A Survey", "authors": ["Prudencio, Rafael"], "year": 2023, "venue": None, "details_from": "pdf"}
    s = {"title": "T", "authors": [], "year": 2023, "venue": None, "details_from": "latex"}
    workflow.adopt(s, {"status": "preprint", "record": rec})
    assert s["authors"] == []  # details from LaTeX are the thesis's own
