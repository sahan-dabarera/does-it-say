"""Command line: python -m refcheck <command> <project> ..."""
import argparse
import shutil
import sys
import threading
import webbrowser
from pathlib import Path

from . import checker, library, review, trial, workflow
from .engine import EngineError, LimitReached
from .project import Project, read_json

def do_trial(p, models, effort, label=""):
    planted = read_json(p.dir / "trial" / "planted.json")
    if not planted:
        raise SystemExit("No trial/planted.json in this project.")
    thesis, refs = p.load("thesis"), p.load("references")
    numbers = {x["reference"] for x in planted}
    claims = checker.make_claims(p, refs, [c for c in thesis["citations"] if c["reference"] in numbers], thesis["tables"])
    trial.run(p, refs, claims, planted, models, effort, label)


def project_file(p, file):
    """Only PDFs inside this project may be moved, and never the thesis itself."""
    path = (p.dir / file).resolve()
    if not any(path.is_relative_to(d.resolve()) for d in (p.inbox, p.sources, p.unmatched)) or not path.is_file():
        raise SystemExit(f"No such PDF in inbox, sources or _unmatched: {file}")
    return path


def do_assign(p, file, number):
    path = project_file(p, file)
    ref = next((r for r in p.load("references") if r["number"] == number), None)
    if not ref:
        raise SystemExit(f"No reference [{number}]")
    library.file_into(p, path, ref, "assigned by you")
    workflow.scan(p)


def do_park(p, file):
    path = project_file(p, file)
    target = p.unmatched / path.name
    if target.exists():
        raise SystemExit(f"{target} already exists.")
    shutil.move(str(path), str(target))
    workflow.scan(p)


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="refcheck")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, text):
        s = sub.add_parser(name, help=text)
        s.add_argument("project")
        return s
    s = add("new", "create a project from a thesis folder or PDF")
    s.add_argument("thesis", type=Path)
    s.add_argument("--move", action="store_true", help="move the thesis in instead of copying it")
    s.add_argument("--pdf", help="name of the thesis PDF, if there are several")
    add("read", "read references and citations from the thesis")
    add("lookup", "find DOIs and check details").add_argument("--refresh", action="store_true")
    add("scan", "file new PDFs and list what is missing")
    add("run", "read, lookup and scan")
    s = add("assign", "say which reference a PDF belongs to")
    s.add_argument("file")
    s.add_argument("number", type=int)
    s = add("check", "check every paper you have (uses your Claude subscription)")
    s.add_argument("--only", nargs="+", type=int, metavar="NUMBER", help="only these references")
    s = sub.add_parser("serve", help="open the app in the browser")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="open the browser as well")
    s = add("trial", "compare models on real claims mixed with planted wrong ones")
    s.add_argument("--models", nargs="+", default=["opus", "sonnet"])
    s.add_argument("--effort", default="medium")
    s.add_argument("--label", default="", help="keep the results apart from earlier trials")
    add("park", "move an unrelated PDF to _unmatched").add_argument("file")
    a = ap.parse_args()
    if a.cmd == "new":
        print("Created", Project.create(a.project, a.thesis, a.move, a.pdf).dir)
        return
    if a.cmd == "serve":
        import pymupdf
        import uvicorn

        pymupdf.TOOLS.mupdf_display_errors(False)  # damaged parts of some PDFs; the rest of the file still reads fine

        from .server import app
        if a.open:
            threading.Timer(1.5, webbrowser.open, [f"http://localhost:{a.port}"]).start()
        print(f"DoesItSay: http://localhost:{a.port}  (Ctrl+C to stop)")
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
        return
    p = Project.open(a.project)
    if a.cmd == "check":
        review.check_all(p, lambda m: print(m, flush=True), only=a.only)
    if a.cmd in ("read", "run"):
        workflow.read(p)
    if a.cmd in ("lookup", "run"):
        workflow.lookup(p, refresh=getattr(a, "refresh", False))
    if a.cmd in ("scan", "run"):
        workflow.scan(p)
    if a.cmd == "assign":
        do_assign(p, a.file, a.number)
    if a.cmd == "trial":
        try:
            do_trial(p, a.models, a.effort, a.label and f"-{a.label}")
        except LimitReached as e:
            raise SystemExit(f"Usage limit reached, progress is saved. Run the same command later. ({e})")
        except EngineError as e:
            raise SystemExit(f"Claude could not answer: {e}")
    if a.cmd == "park":
        do_park(p, a.file)


if __name__ == "__main__":
    main()
