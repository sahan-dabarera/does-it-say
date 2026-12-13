"""The local web app. Only reachable from this computer."""
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, unquote

import pymupdf
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import chat, final_report, jobs, latex, library, review, sources, versions, webpage, workflow
from .grounding import PDF_LOCK, PaperText, letters
from . import project as store
from .project import Project, free_path, read_json, safe_name, sha256

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
LOCAL = re.compile(r"^(localhost|127\.0\.0\.1)(:\d+)?$")
WEB = Path(__file__).parent / "web"
# types a web form on another site cannot send without asking first
UPLOADS = ("application/json", "application/pdf", "application/x-bibtex")
MAX_UPLOAD = 300 * 10**6


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Other websites open in the browser must not be able to read or change anything here."""
    origin = request.headers.get("origin")
    if not LOCAL.match(request.headers.get("host", "")) or (
            origin and not LOCAL.match(re.sub(r"^https?://", "", origin))):
        return JSONResponse({"detail": "Only available on this computer."}, 403)
    if request.method == "POST" and not request.headers.get("content-type", "").startswith(UPLOADS):
        return JSONResponse({"detail": "This type of request is not accepted."}, 415)
    return await call_next(request)


def project(name):
    try:
        return Project.open(name)
    except SystemExit as e:
        raise HTTPException(404, str(e))


def attempt(f, *args, **kw):
    """Turn the app's own error messages into answers the page can show."""
    try:
        return f(*args, **kw)
    except (SystemExit, jobs.Busy) as e:
        raise HTTPException(409, str(e))
    except PermissionError:
        raise HTTPException(409, "Windows says this file is in use. Close it in other programs and try again.")


def changeable(name):
    """The project, if its sources may be changed right now."""
    p = project(name)
    if jobs.active(name, "prepare"):
        raise HTTPException(409, "The thesis is still being read. Try again in a moment.")
    if not p.ready:
        raise HTTPException(409, "The thesis has not been read yet.")
    return p


def not_being_checked(name, number):
    if jobs.active(name, "analyse") and jobs.jobs[name].papers.get(number, {}).get("state") == "checking":
        raise HTTPException(409, f"[{number}] is being analysed right now. Try again when it is finished.")


def project_file(p, file):
    """Only PDFs waiting in this project may be opened or moved."""
    path = (p.dir / file).resolve()
    if path.suffix.lower() != ".pdf" or not path.is_file() or not any(
            path.is_relative_to(d.resolve()) for d in (p.inbox, p.sources, p.unmatched)):
        raise HTTPException(404, "This file is no longer there. Reload the page.")
    return path


async def receive(request, folder):
    """Save an uploaded file under its own name. Returns its path."""
    name = safe_name(unquote(request.headers.get("x-filename", "")), "upload")
    size, path = 0, free_path(folder, name)
    try:
        with open(path, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"{name} is larger than {MAX_UPLOAD // 10**6} MB.")
                f.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def usable_pdf(path):
    problem = library.first_pages(path)[1]
    if problem and "scan" not in problem:
        hint = " The website may have saved a login page instead." if "password" not in problem else ""
        raise HTTPException(422, f"{path.name} cannot be used: {problem}.{hint}")


def pdf_path(p, which):
    """'thesis' or a reference number."""
    if which == "thesis":
        return p.pdf
    for folder, saved in library.folders(p).values():
        if str(saved["reference"]["number"]) == which and saved.get("file"):
            path = folder / saved["file"]["name"]
            if path.exists():
                return path
    raise HTTPException(404, "No PDF for this source.")


@lru_cache(400)
def render(path, mtime, number, width):
    with PDF_LOCK, pymupdf.open(path) as doc:
        page = doc[number - 1]
        zoom = width / page.rect.width
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("jpg", jpg_quality=92)


@lru_cache(8)
def paper_text(path, mtime):
    return PaperText(path)


def page_file(name):
    return FileResponse(WEB / name, headers={"Cache-Control": "no-store"})


@app.get("/")
def home():
    return page_file("home.html")


@app.get("/p/{name}")
def open_project(name: str):
    return RedirectResponse(f"/p/{name}/" + ("sources" if project(name).ready else "thesis"))


@app.get("/p/{name}/{tab}")
def tab(name: str, tab: str):
    if tab not in ("thesis", "sources", "review", "report"):
        raise HTTPException(404, "No such page.")
    project(name)
    return page_file(f"{tab}.html")


@app.get("/web/{file}")
def asset(file: str):
    if file not in ("common.css", "common.js"):
        raise HTTPException(404, "No such file.")
    return page_file(file)


@app.get("/api/projects")
def projects():
    out = []
    for f in sorted(store.PROJECTS.glob("*/project.json")):
        p = Project(f.parent.name)
        try:
            counts = sources.counts(p)
        except (SystemExit, KeyError, ValueError) as e:  # one broken project must not hide the others
            counts, _ = None, print(f"{p.name}: {e}")
        out.append({"name": p.name, "created": p.manifest["created"], "counts": counts, "job": jobs.view(p.name)["state"]})
    return sorted(out, key=lambda x: x["created"], reverse=True)


class NewName(BaseModel):
    name: str


def idle(name):
    """The project, if nothing is working on it."""
    p = project(name)
    if jobs.active(name) or chat.busy(name):
        raise HTTPException(409, "This thesis is being worked on. Wait until that is finished, or stop it first.")
    return p


@app.post("/api/{name}/rename")
def rename(name: str, n: NewName):
    p, new = idle(name), safe_name(n.name, "")[:60].strip(". ")
    if not new:
        raise HTTPException(422, "Give the thesis a name.")
    if new != p.name:
        attempt(p.rename, new)
        jobs.forget(p.name)
    return {"name": new}


@app.post("/api/{name}/recycle")
def recycle(name: str):
    attempt(store.recycle, idle(name).dir)
    jobs.forget(name)
    return {}


# ---------- thesis ----------
@app.post("/api/new")
async def new_project(request: Request):
    name = safe_name(unquote(request.headers.get("x-name", "")), "")[:60].strip(". ")
    if not name:
        raise HTTPException(422, "Give the thesis a name.")
    if (store.PROJECTS / name).exists():
        raise HTTPException(409, f"You already have a thesis called {name}.")
    with tempfile.TemporaryDirectory() as temp:
        path = await receive(request, Path(temp))

        def create():
            usable_pdf(path)
            return attempt(Project.create, name, path, move=True)
        p = await run_in_threadpool(create)
    if request.headers.get("x-wait") != "1":  # a .bib file follows first
        attempt(jobs.prepare, p)
    return {"name": p.name}


@app.post("/api/{name}/thesis")
async def replace_thesis(name: str, request: Request):
    """Only while nothing was read from the first file. Updating a finished thesis is a later step."""
    p = project(name)
    if p.ready or jobs.active(name):
        raise HTTPException(409, "This thesis has been read already.")
    with tempfile.TemporaryDirectory() as temp:
        path = await receive(request, Path(temp))

        def swap():
            usable_pdf(path)
            target = free_path(p.thesis, path.name)
            library.shutil.move(str(path), str(target))
            p.set(thesis_pdf=target.name)
        await run_in_threadpool(swap)
    attempt(jobs.prepare, p)
    return {}


@app.post("/api/{name}/bib")
async def add_bib(name: str, request: Request):
    p = project(name)
    if jobs.active(name):
        raise HTTPException(409, "Wait until the current work on this thesis is finished.")
    with tempfile.TemporaryDirectory() as temp:
        path = await receive(request, Path(temp))

        def add():
            try:
                found = latex.parse_bib(path)
            except Exception as e:
                raise HTTPException(422, f"{path.name} could not be read: {type(e).__name__}")
            if not found:
                raise HTTPException(422, f"No entries found in {path.name}. Is it a .bib file?")
            target = free_path(p.thesis, path.name)
            library.shutil.move(str(path), str(target))
            p.set(bib=target.name)
        await run_in_threadpool(add)
    attempt(jobs.prepare, p)
    return {}


@app.post("/api/{name}/incoming")
async def incoming(name: str, request: Request):
    """A file for the next version: its PDF or its .bib file."""
    p = project(name)
    if not p.ready:
        raise HTTPException(409, "The thesis has not been read yet.")
    folder = p.dir / "incoming"
    folder.mkdir(exist_ok=True)
    bib = request.headers.get("content-type", "").startswith("application/x-bibtex")
    with tempfile.TemporaryDirectory() as temp:
        path = await receive(request, Path(temp))

        def keep():
            if bib:
                if not latex.parse_bib(path):
                    raise HTTPException(422, f"No entries found in {path.name}. Is it a .bib file?")
            else:
                usable_pdf(path)
            target = free_path(folder, path.name)
            library.shutil.move(str(path), str(target))
            return {"file": target.name}
        return await run_in_threadpool(keep)


class Version(BaseModel):
    pdf: str
    bib: str | None = None


@app.post("/api/{name}/version")
def new_version(name: str, v: Version):
    p = idle(name)
    if not p.ready:
        raise HTTPException(409, "The thesis has not been read yet.")
    folder = (p.dir / "incoming").resolve()
    files = []
    for file, suffix in ((v.pdf, ".pdf"), (v.bib, ".bib")):
        path = (folder / file).resolve() if file else None
        if path and (path.parent != folder or path.suffix.lower() != suffix or not path.is_file()):
            raise HTTPException(404, "This file is no longer there. Upload it again.")
        files.append(path)
    attempt(jobs.new_version, p, *files)
    return {}


@app.post("/api/{name}/undo-version")
def undo_version(name: str):
    p = idle(name)
    if p.manifest.get("version", 1) < 2:
        raise HTTPException(409, "There is no earlier version to go back to.")
    attempt(jobs.undo_version, p)
    return {}


@app.post("/api/{name}/prepare")
def prepare(name: str):
    attempt(jobs.prepare, project(name))
    return {}


@app.get("/api/{name}/thesis")
def thesis_info(name: str):
    p = project(name)
    out = {"name": p.name, "pdf": p.pdf.name, "bib": p.bib.name if p.bib else None, "latex": bool(p.tex),
           "ready": p.ready, "job": jobs.view(name)}
    if p.ready:
        t, refs = p.load("thesis"), p.load("references")
        out.update(pages=t["pages"], references=len(refs), citations=len(t["citations"]), method=t["method"],
                   uncited=[r["number"] for r in refs if r["number"] not in {c["reference"] for c in t["citations"]}],
                   unplaced=len(t["unplaced_links"]), with_doi=sum(bool(r["doi"]) for r in refs),
                   lookup_errors=sum(r["lookup"]["status"] == "error" for r in refs))
        checks = read_json(p.data / "bib_check.json")
        out["checks"] = checks if checks is not None else workflow.bibcheck.check(refs, workflow.bibliography(p))
        out["version"] = read_json(p.data / "version.json") or {"number": 1}
    return out


# ---------- sources ----------
class File(BaseModel):
    file: str


class Assign(File):
    number: int
    replace: bool = False


class Number(BaseModel):
    number: int


def scanned(p):
    """File what we are sure about and return what happened."""
    return attempt(workflow.scan, p, lambda text: None)


@app.get("/api/{name}/sources")
def get_sources(name: str):
    return {**attempt(sources.load, project(name)), "job": jobs.view(name)}


@app.post("/api/{name}/upload")
async def upload(name: str, request: Request, source: int | None = None):
    """Put one PDF into the inbox. `scan` files it, or `assign` if it was uploaded for one source."""
    p = changeable(name)
    with tempfile.TemporaryDirectory() as temp:
        path = await receive(request, Path(temp))

        def take():
            usable_pdf(path)
            digest, refs = sha256(path), p.load("references")
            if source is None:
                for _, saved in library.folders(p).values():
                    if saved.get("file") and saved["file"]["sha256"] == digest:
                        return {"duplicate": f"already filed as [{saved['reference']['number']}]"}
                for f in p.inbox.rglob("*.pdf"):
                    if sha256(f) == digest:
                        return {"duplicate": f"a copy of {f.name}"}
            named = path if path.suffix.lower() == ".pdf" else path.rename(path.with_name(path.name + ".pdf"))
            target = free_path(p.inbox, named.name)
            library.shutil.move(str(named), str(target))
            return {"file": f"inbox/{target.name}", "doubt": library.doubt(target, refs, source) if source else None}
        return await run_in_threadpool(attempt, take)


@app.post("/api/{name}/scan")
def scan(name: str):
    result = scanned(changeable(name))
    return {"filed": result["filed"], "questions": len(result["questions"])}


@app.post("/api/{name}/assign")
def assign(name: str, a: Assign):
    p = changeable(name)
    not_being_checked(name, a.number)
    attempt(library.assign, p, p.load("references"), project_file(p, a.file), a.number, a.replace)
    scanned(p)
    return {}


@app.post("/api/{name}/aside")
def aside(name: str, f: File):
    p = changeable(name)
    attempt(library.set_aside, p, project_file(p, f.file))
    scanned(p)
    return {}


@app.post("/api/{name}/restore")
def restore(name: str, f: File):
    p = changeable(name)
    path = project_file(p, f.file)
    attempt(library.shutil.move, str(path), str(free_path(p.inbox, path.name)))
    result = scanned(p)
    return {"filed": result["filed"]}


@app.post("/api/{name}/remove")
def remove(name: str, n: Number):
    p = changeable(name)
    not_being_checked(name, n.number)
    attempt(library.remove, p, p.load("references"), n.number)
    scanned(p)
    return {}


class Pages(Number):
    pages: str


@app.post("/api/{name}/choose-pages")
def choose_pages(name: str, c: Pages):
    p = changeable(name)
    not_being_checked(name, c.number)
    attempt(library.choose_pages, p, p.load("references"), c.number, c.pages)
    return {}


class Link(Number):
    url: str


@app.post("/api/{name}/web-page")
def web_page(name: str, l: Link):
    """Save a web page as the PDF of a source."""
    p = changeable(name)
    not_being_checked(name, l.number)
    with tempfile.TemporaryDirectory() as temp:
        path, page = attempt(webpage.save, l.url, temp)
        usable_pdf(path)
        attempt(library.from_web, p, p.load("references"), l.number, path, page)
    scanned(p)
    return page


class Unavailable(Number):
    yes: bool


@app.post("/api/{name}/unavailable")
def unavailable(name: str, u: Unavailable):
    p = changeable(name)
    attempt(library.set_unavailable, p, p.load("references"), u.number, u.yes)
    return {}


@app.get("/api/{name}/waiting")
def waiting_pdf(name: str, file: str):
    return FileResponse(project_file(project(name), file), media_type="application/pdf", content_disposition_type="inline")


# ---------- review ----------
@app.get("/api/{name}/review")
def get_review(name: str):
    try:
        return review.load(project(name))
    except SystemExit as e:
        raise HTTPException(409, str(e))


@app.get("/api/{name}/pdf/{which}")
def whole_pdf(name: str, which: str):
    return FileResponse(pdf_path(project(name), which), media_type="application/pdf", content_disposition_type="inline")


@app.get("/api/{name}/pages/{which}")
def pages(name: str, which: str):
    with PDF_LOCK, pymupdf.open(pdf_path(project(name), which)) as doc:
        return [[round(p.rect.width, 1), round(p.rect.height, 1)] for p in doc]


@app.get("/api/{name}/page/{which}/{number}")
def page_image(name: str, which: str, number: int, width: int = 1200):
    path = pdf_path(project(name), which)
    try:
        image = render(str(path), path.stat().st_mtime_ns, max(1, number), min(max(width, 300), 2600))
    except IndexError:
        raise HTTPException(404, "No such page.")
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@app.get("/api/{name}/search/{which}")
def search(name: str, which: str, q: str):
    """Every place a text appears, ignoring case, spacing and hyphens."""
    path, want, hits = pdf_path(project(name), which), letters(q), []
    if len(want) < 2:
        return hits
    text = paper_text(str(path), path.stat().st_mtime_ns)
    at = text.text.find(want)
    while at >= 0 and len(hits) < 200:
        boxes = text.boxes(at, at + len(want))
        hits.append({"page": boxes[0]["page"], "boxes": boxes})
        at = text.text.find(want, at + len(want))
    return hits


class Decision(BaseModel):
    key: str
    decision: str | None = None
    note: str = ""
    claim: str | None = None
    verdict: str | None = None
    fix: dict[str, str | None] | None = None


class ClaimEdit(BaseModel):
    key: str
    claim: str


class Start(BaseModel):
    only: list[int]
    again: bool = False
    auto: bool = True


@app.post("/api/{name}/decision")
def post_decision(name: str, d: Decision):
    if d.decision is not None and d.decision not in review.DECISIONS:
        raise HTTPException(422, "Unknown decision.")
    return attempt(review.decide, project(name), d.key, d.decision, d.note.strip(), d.claim, d.verdict, d.fix)


@app.post("/api/{name}/claim")
def post_claim(name: str, e: ClaimEdit):
    review.edit_claim(project(name), e.key, e.claim.strip())
    return {}


# ---------- chat ----------
class Message(BaseModel):
    key: str
    text: str = ""


@app.get("/api/{name}/chat/{key}")
def get_chat(name: str, key: str):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise HTTPException(404, "No such citation.")
    return chat.view(project(name), key)


@app.post("/api/{name}/chat")
def post_chat(name: str, m: Message):
    p = changeable(name)
    attempt(chat.say, p, m.key, m.text.strip())
    return chat.view(p, m.key)


@app.post("/api/{name}/chat-clear")
def clear_chat(name: str, m: Message):
    p = project(name)
    attempt(chat.find, p, m.key)  # only for citations that exist
    attempt(chat.clear, p, m.key)
    return {}


# ---------- report ----------
class Tick(BaseModel):
    keys: list[str]
    done: bool


@app.get("/api/{name}/report")
def get_report(name: str):
    return attempt(final_report.build, project(name))


@app.get("/api/{name}/report.md")
def report_file(name: str):
    text = final_report.markdown(attempt(final_report.build, project(name)))
    return Response(text, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}%20report.md"})


@app.post("/api/{name}/done")
def tick(name: str, t: Tick):
    final_report.tick(project(name), t.keys, t.done)
    return {}


# ---------- analysis ----------
@app.post("/api/{name}/check")
def start_check(name: str, s: Start):
    p = changeable(name)
    if not s.only:
        raise HTTPException(422, "Choose at least one paper.")
    return attempt(jobs.analyse, p, s.only, s.again, s.auto).view()


@app.post("/api/{name}/free")
def start_free(name: str):
    return attempt(jobs.download, changeable(name)).view()


@app.post("/api/{name}/stop")
def stop_check(name: str):
    jobs.stop(name)
    return jobs.view(name)


@app.get("/api/{name}/check")
def check_status(name: str):
    return jobs.view(name)
