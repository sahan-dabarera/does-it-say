"""Where everything lives on disk. One folder per thesis, one subfolder per source."""
import hashlib
import json
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = Path(os.environ.get("REFCHECK_PROJECTS") or ROOT / "projects")
SCHEMA = 1  # bump when saved data changes shape, and add an upgrade step


FILES = threading.Lock()  # inside this app, a file is not read while it is replaced: Windows refuses that


def patiently(action):
    """Windows refuses to replace or read a file for a moment while another thread or a virus scanner has it open."""
    import time
    for wait in (.02, .05, .1, .2, .3, .5, .8, 1, 0):
        try:
            return action()
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def read_json(path, default=None):
    path = Path(path)
    try:
        with FILES:
            text = patiently(lambda: path.read_text("utf-8"))
        return json.loads(text)
    except FileNotFoundError:
        return default


def write_json(path, data):
    """Write through a temp file, so a crash cannot leave half a file behind."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")  # one per writer
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    try:
        with FILES:
            patiently(lambda: os.replace(tmp, path))
    finally:
        tmp.unlink(missing_ok=True)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe_name(name, fallback="file"):
    """A name Windows accepts, from whatever the browser sent."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name)
    name = " ".join(name.split()).strip(". ")[:120].strip(". ")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I):
        name = "_" + name
    return name or fallback


def free_path(folder, name):
    """folder/name, or folder/name (2) if that exists."""
    path, n = folder / name, 1
    while path.exists():
        n += 1
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
    return path


def settled(move):
    """Run a folder move while the app has no PDF open, trying again for a few seconds.

    Windows refuses to move a folder while any file in it is open, and virus scanners or the search index often
    hold a file for a moment.
    """
    import time

    from .grounding import PDF_LOCK
    for wait in (0, .3, .6, 1, 1.5, 2):
        time.sleep(wait)
        try:
            with PDF_LOCK:
                return move()
        except PermissionError:
            last = wait
    raise PermissionError(f"still in use after {last} s")


def explorer_windows(folder):
    """File Explorer windows showing this folder or one inside it: Windows does not let such a folder move."""
    import subprocess
    from urllib.parse import unquote, urlparse
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.LocationURL }"],
                             capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    inside = []
    for line in out.splitlines():
        if line.startswith("file:"):
            shown = Path(unquote(urlparse(line.strip()).path).lstrip("/"))
            if shown == folder or folder in shown.parents:
                inside.append(str(shown))
    return inside


def in_use(folder, what):
    windows = explorer_windows(Path(folder).resolve())
    if windows:
        return (f"Windows did not allow {what}, because File Explorer is showing this folder: {windows[0]}. "
                "Close that Explorer window (or open another folder in it) and try again.")
    return (f"Windows did not allow {what}, because a file of this thesis is open. Close its PDFs and its folder in "
            "other programs (a PDF viewer, an editor, a terminal) and try again.")


def recycle(folder):
    """Move a folder to the Windows Recycle Bin."""
    folder = Path(folder).resolve()

    def move():
        _recycle(folder)
        if folder.exists():
            raise PermissionError(folder)
    try:
        settled(move)
    except PermissionError:
        raise SystemExit(in_use(folder, "moving it to the Recycle Bin"))


def _recycle(folder):
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", ctypes.c_void_p)]
    folder = Path(folder).resolve()
    names = ctypes.create_unicode_buffer(f"{folder}\0")  # the list ends with two zeros
    # delete, with undo, silent, no questions, but ask before anything that does not fit into the Recycle Bin
    op = Operation(None, 3, ctypes.addressof(names), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
    ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))


class Project:
    def __init__(self, name):
        if not name or Path(name).name != name or name.startswith("."):
            raise SystemExit(f"Not a valid project name: {name!r}")
        self.name = name
        self.dir = PROJECTS / name
        self.thesis = self.dir / "thesis"
        self.sources = self.dir / "sources"
        self.inbox = self.dir / "inbox"
        self.unmatched = self.dir / "_unmatched"
        self.data = self.dir / "data"
        self.runs = self.dir / "runs"
        self.output = self.dir / "output"
        self._run = None

    @classmethod
    def open(cls, name):
        p = cls(name)
        if not (p.dir / "project.json").exists():
            have = ", ".join(sorted(x.parent.name for x in PROJECTS.glob("*/project.json"))) or "none yet"
            raise SystemExit(f"No project called {name!r}. Projects: {have}")
        if p.manifest["schema"] != SCHEMA:
            raise SystemExit(f"Project uses data format {p.manifest['schema']}, this app expects {SCHEMA}.")
        return p

    @classmethod
    def create(cls, name, src, move=False, pdf=None):
        p = cls(name)
        src = Path(src).resolve()
        if p.dir.exists():
            raise SystemExit(f"{p.dir} already exists.")
        if not src.exists():
            raise SystemExit(f"{src} does not exist.")
        if src.is_dir():
            main = find_thesis_pdf(src, pdf)
            rel = main.relative_to(src)
            p.dir.mkdir(parents=True)
            (shutil.move if move else shutil.copytree)(str(src), str(p.thesis))
        else:
            rel = Path(src.name)
            p.thesis.mkdir(parents=True)
            (shutil.move if move else shutil.copy2)(str(src), str(p.thesis / src.name))
        for d in (p.sources, p.inbox, p.unmatched, p.data, p.runs, p.output):
            d.mkdir(exist_ok=True)
        write_json(p.dir / "project.json", {
            "schema": SCHEMA, "name": name, "created": now(), "thesis_pdf": rel.as_posix()})
        return p

    def rename(self, new):
        """Give the thesis and its folder another name."""
        target = Project(new)
        if target.dir.exists() and not target.dir.samefile(self.dir):
            raise SystemExit(f"You already have a thesis called {new}.")
        try:
            settled(lambda: self.dir.rename(target.dir))
        except PermissionError:
            raise SystemExit(in_use(self.dir, "renaming"))
        target.set(name=new)
        return target

    @property
    def manifest(self):
        return read_json(self.dir / "project.json")

    @property
    def pdf(self):
        return self.thesis / self.manifest["thesis_pdf"]

    @property
    def tex(self):
        t = self.pdf.with_suffix(".tex")
        return t if t.exists() else None

    @property
    def bib_tex(self):
        """The LaTeX file of an earlier version, whose bibliography is still used."""
        name = self.manifest.get("tex_for_bib")
        return self.thesis / name if name and (self.thesis / name).exists() else None

    @property
    def bib(self):
        """The .bib file uploaded in the web app, if any."""
        name = self.manifest.get("bib")
        return self.thesis / name if name and (self.thesis / name).exists() else None

    def set(self, **changes):
        write_json(self.dir / "project.json", {**self.manifest, **changes})

    @property
    def ready(self):
        return all((self.data / f"{s}.json").exists() for s in ("thesis", "references", "scan"))

    def save(self, stage, data):
        """Save a stage's result twice: data/ holds the latest, runs/ keeps every attempt."""
        if self._run is None:
            self._run = self.runs / datetime.now().strftime("%Y-%m-%d_%H%M%S")
        write_json(self._run / f"{stage}.json", data)
        write_json(self.data / f"{stage}.json", data)

    def load(self, stage):
        data = read_json(self.data / f"{stage}.json")
        if data is None:
            raise SystemExit(f"No {stage} data yet. Run `read` first.")
        return data


def now():
    return datetime.now().isoformat(timespec="seconds")


def find_thesis_pdf(folder, name=None):
    """The thesis is the PDF sitting next to a .tex of the same name, or the only top-level PDF."""
    if name:
        if not (folder / name).is_file():
            raise SystemExit(f"{folder / name} does not exist.")
        return folder / name
    top = sorted(folder.glob("*.pdf"))
    compiled = [p for p in top if p.with_suffix(".tex").exists()]
    for group in (compiled, top):
        if len(group) == 1:
            return group[0]
    raise SystemExit(f"Cannot tell which PDF in {folder} is the thesis. Pass --pdf NAME.")
