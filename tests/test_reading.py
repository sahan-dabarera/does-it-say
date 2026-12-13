"""Reading only what is needed: text instead of pictures, and the right pages of long sources."""
import pymupdf
import pytest
from test_refcheck import REFS, pdf, proj  # noqa: F401

from refcheck import checker, library, reading, review, sources

SMITH = "The Smith predictor uses a model of the plant to predict the undelayed response of the loop"


def book(path, pages=120, at=70, blank=False):
    """Chapter 5 starts at `at`; the passage is on the page after it."""
    with pymupdf.open() as d:
        for n in range(1, pages + 1):
            text = f"Ordinary words about many other things on sheet {n}. " * 12
            if n == 3:
                text = "Contents\n" + "\n".join(f"{i} Chapter number {i} title . . . {i * 9}" for i in range(1, 14))
            if n == at:
                text = "5 The Smith Predictor\n" + text
            if n == at + 1:
                text = SMITH + ".\n" + text
            page = d.new_page()
            page.insert_textbox((50, 50, 550, 800), "" if blank else text)
        path.parent.mkdir(parents=True, exist_ok=True)
        d.save(path)
    return path


def test_choosing_pages():
    assert reading.parse_pages("45-47, 110", 200) == [45, 46, 47, 110]
    assert reading.parse_pages(" 3 – 4;9 ", 10) == [3, 4, 9] and reading.parse_pages("", 10) == []
    for bad in ("0-3", "5-2", "11", "abc", "1-61"):
        with pytest.raises(SystemExit):
            reading.parse_pages(bad, 10 if bad == "11" else 100)
    assert reading.spans([1, 2, 3, 7]) == "1–3, 7"


def test_finds_the_right_pages(tmp_path):
    path = book(tmp_path / "b.pdf")
    texts = reading.page_texts(path)
    assert reading.listings(texts) == {3}
    assert "Chapter number 4" in reading.outline(path, texts)
    assert reading.sections(path, texts, "5 The Smith Predictor") == [70, 71]
    assert reading.rank(path, texts, {"sections": [], "terms": ["Smith predictor", "undelayed response"]})[0] == 71
    assert reading.pick([[1, 2, 3], [9, 8]], 3) == [1, 2, 9] and reading.pick([[1, 2]], 5, taken=[1]) == [2]


def test_garbled_text_counts_as_unreadable(tmp_path):
    assert reading.garbled(['!  "# $&% \'()*" $ + ,.- /#0 11 *" 2"34 '] * 60)
    assert not reading.garbled(["The loop gain is 3.2 and x = 4 for all of the cases shown here."] * 60)
    assert pymupdf.open("pdf", reading.pictures(pdf(tmp_path / "a.pdf", "x"), [1]))[0].get_text() == ""


@pytest.fixture
def source(proj, monkeypatch):  # noqa: F811
    """File a PDF as source 1 and check one claim about it. `say` decides what the fake model answers."""
    asked = []

    def check(path, say, pages=None):
        library.assign(proj, REFS, path, 1, replace=True)
        if pages:
            library.choose_pages(proj, REFS, 1, pages)

        def ask(prompt, schema, system, model="", effort="", pdf=None, timeout=0):
            what = "plan" if schema is checker.PLAN_SCHEMA else "pdf" if pdf else "text"
            asked.append((what, prompt, pdf))
            item = {"sections": ["The Smith Predictor"], "terms": ["nowhere"]} if what == "plan" else say(what, prompt)
            return {"items": [{"id": "q1", **item}]}, {"model": ["fake"], "cache_write": 10}
        monkeypatch.setattr(checker, "ask", ask)
        claim = {"id": "c", "reference": 1, "claim": "The Smith predictor uses a plant model.", "type": "factual"}
        return checker.check_source(proj, REFS[0], [claim], proj.data / "out.json")
    return check, asked, proj


def verdict(v, quote=None, page=1, look=()):
    return {"evidence": [{"quote": quote, "page": page}] if quote else [], "reason": "", "verdict": v, "look_at_pages": list(look)}


def test_long_source_is_searched_and_searched_again(source, tmp_path):
    check, asked, _ = source

    def say(what, prompt):
        return verdict("supported", SMITH, 71) if SMITH in prompt else verdict("not_found")
    done = check(book(tmp_path / "b.pdf"), say)
    assert [a[0] for a in asked] == ["plan", "text"] and done["results"][0]["verdict"] == "supported"
    assert 71 in done["pages_read"] and len(done["pages_read"]) <= reading.FIRST
    assert done["usage"]["cache_write"] == 20

    asked.clear()
    done = check(book(tmp_path / "c.pdf", at=80), lambda what, prompt: verdict("not_found"), "1-5")
    assert [a[0] for a in asked] == ["text"] and done["pages_read"] == [1, 2, 3, 4, 5] and SMITH not in asked[0][1]


def test_pictures_only_for_pages_that_need_them(source, tmp_path):
    check, asked, _ = source
    path = pdf(tmp_path / "a.pdf", SMITH)
    done = check(path, lambda what, prompt: verdict("partial", SMITH, 1, [1]) if what == "text" else verdict("supported", SMITH))
    assert [a[0] for a in asked] == ["text", "pdf"]
    assert done["results"][0]["verdict"] == "supported" and done["pages_read"] is None


def test_long_scan_needs_chosen_pages(source, tmp_path):
    check, asked, p = source
    library.assign(p, REFS, book(tmp_path / "s.pdf", blank=True), 1)
    _, saved = library.by_number(p, REFS, 1)
    assert "Choose the pages" in library.why_not(saved)
    done = check(book(tmp_path / "s2.pdf", pages=121, blank=True), lambda *a: verdict("supported", SMITH, 4), "3-5")
    _, saved = library.by_number(p, REFS, 1)
    assert library.why_not(saved) is None and len(pymupdf.open("pdf", asked[0][2])) == 3
    assert done["results"][0]["verdict"] == "unverified" and sources.estimate(saved, 1) < 1
    library.remove(p, REFS, 1)
    library.assign(p, REFS, pdf(tmp_path / "n.pdf", "new"), 1)
    assert library.by_number(p, REFS, 1)[1]["read_pages"] is None  # chosen for the old PDF


def test_choosing_pages_asks_for_a_new_check():
    claims, saved = [{"id": "c", "claim": "x", "type": "factual"}], {"file": {"sha256": "s"}}
    done = {"stamp": checker.stamp_of("s", claims)}
    assert review.up_to_date(done, saved, [1], claims)
    assert not review.up_to_date(done, {**saved, "read_pages": [4]}, [1], claims)
