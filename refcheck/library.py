"""The sources folder: one subfolder per reference, and matching PDFs to references."""
import functools
import re
import shutil
import threading

import pymupdf
from rapidfuzz import fuzz

from . import reading
from .grounding import PDF_LOCK, is_scan
from .project import free_path, now, read_json, sha256, write_json
from .textutil import DOI_RE, clean_doi, fold, has_words, norm, surname


LOCK = threading.RLock()


def locked(f):
    """One change to the sources folder at a time; uploads and the analysis run side by side."""
    @functools.wraps(f)
    def inner(*a, **k):
        with LOCK:
            return f(*a, **k)
    return inner


def slug(s, words=99):
    found = re.findall(r"[A-Za-z0-9]+", re.sub(r"['’]", "", fold(s)))
    return "-".join(w.capitalize() if w.islower() else w for w in found[:words])


def standard_name(ref):
    """023_Smith_2020_Deep-Residual-Learning"""
    author = slug(surname(ref["authors"][0])) if ref.get("authors") else ""
    parts = [f"{ref['number']:03d}", author or "Unknown", str(ref.get("year") or "nd"), slug(ref.get("title"), 5)[:50]]
    return "_".join(p for p in parts if p)


def identity(ref):
    """Stays the same when the numbering changes."""
    return ref.get("identity") or ref.get("key") or norm(ref["raw"])[:120]


def folders(project):
    """{identity: (folder, saved source.json)}"""
    out = {}
    for f in sorted(project.sources.glob("*/source.json")):
        s = read_json(f)
        out[s["identity"]] = (f.parent, s)
    return out


@locked
def sync_folders(project, refs):
    """Create, refresh and rename source folders. Never deletes; returns folders no longer cited."""
    old, plan = folders(project), []
    for ref in refs:
        ident, target = identity(ref), project.sources / standard_name(ref)
        folder, saved = old.pop(ident, (None, {}))
        if folder and folder != target:
            # step aside first, so swapped numbers cannot collide
            temp = project.sources / f"~{folder.name}"
            folder.rename(temp)
            folder = temp
        plan.append((folder, target, {**saved, "identity": ident, "reference": ref}))
    for folder, _ in old.values():  # a source no longer cited must not stand where a cited one goes
        if any(folder == target for _, target, _ in plan):
            folder.rename(free_path(project.sources, f"_unused {folder.name}"))
    for folder, target, saved in plan:
        if folder and folder != target:
            folder.rename(target)
        target.mkdir(exist_ok=True)
        if saved.get("file"):
            current, name = target / saved["file"]["name"], target.name + ".pdf"
            if current.exists() and current.name != name:
                current.rename(target / name)
            saved["file"]["name"] = name
        write_json(target / "source.json", saved)
    return sorted(f.name for f in project.sources.iterdir() if f.is_dir() and f.name not in {t.name for _, t, _ in plan})


def first_pages(path):
    """(text, problem, metadata)"""
    try:
        with PDF_LOCK, pymupdf.open(path) as doc:
            if not doc.is_pdf:
                return "", "not a PDF", {}
            if doc.needs_pass:
                return "", "password protected", {}
            text = "\n".join(doc[i].get_text() for i in range(min(2, len(doc))))
            meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        return text, None if len(norm(text)) > 100 else "no readable text (probably a scan)", meta
    except Exception as e:  # damaged downloads, web pages saved as .pdf, ...
        return "", f"cannot be opened ({type(e).__name__})", {}


def facts(path):
    """What decides how a PDF can be checked. Raises SystemExit if it cannot be used at all."""
    problem = first_pages(path)[1]
    if problem and "scan" not in problem:
        raise SystemExit(f"{path.name} cannot be used: {problem}.")
    texts = reading.page_texts(path)
    count = [len(norm(t).replace(" ", "")) for t in texts]
    scanned = is_scan(count) or reading.garbled(texts)
    return {"pages": len(count), "scanned": scanned, "size": path.stat().st_size, "chars": sum(map(len, texts)),
            "filler": not scanned and reading.filler(texts)}


def why_not(saved):
    """Why the PDF of a source cannot be analysed, or None. Only scans have limits, as they are sent as pictures."""
    file = saved.get("file")
    if file and file.get("filler"):
        return ("Most pages of this PDF hold lists of unrelated keywords instead of the paper's text. It is probably a "
                "placeholder from a download site. Find the real PDF and replace it.")
    if not file or "chars" not in file or not file["scanned"] or saved.get("read_pages"):
        return None
    if file["pages"] > reading.WHOLE:
        return f"This scan has {file['pages']} pages and cannot be searched. Choose the pages to read."
    return None


def title_position(title, page):
    """Where the exact title sits in normalised text, ignoring spaces; -1 if absent."""
    squeezed, at = [], []
    for i, c in enumerate(page):
        if c != " ":
            squeezed.append(c)
            at.append(i)
    i = "".join(squeezed).find(title.replace(" ", ""))
    return at[i] if i >= 0 else -1


def duplicates(refs):
    """{number: numbers of the other references that are the same source}"""
    groups = {}
    for r in refs:
        title = norm(r.get("title"))
        if r.get("doi"):
            groups.setdefault(r["doi"], set()).add(r["number"])
        if len(title.split()) >= 3 and r.get("authors"):
            groups.setdefault((title, norm(surname(r["authors"][0])), r.get("year")), set()).add(r["number"])
    out = {}
    for g in groups.values():
        for n in g if len(g) > 1 else ():
            out.setdefault(n, set()).update(g - {n})
    return {n: sorted(v) for n, v in out.items()}


ARXIV_FILE = re.compile(r"(?<!\d)(\d{4}\.\d{4,5})(?:v\d+)?(?!\d)")


def identify(path, refs):
    """Return (reference or None, reason, likely references). Anything doubtful returns None.

    Sure means one of these, always together with the first author at the top of the paper:
    the exact title near the top; the reference's DOI or arXiv number with a similar title;
    or a file name or PDF title that is the reference's title.
    Looser title matching is only used to suggest likely references, never to decide.
    """
    text, problem, meta = first_pages(path)
    # "Tan1," is an author with a footnote mark
    page = norm(re.sub(r"(?<=[^\W\d_])\d+(?:,\d+)*", " ", text[:8000]))
    flat = re.sub(r"\s+", "", text).lower()
    printed = {clean_doi(m) for m in DOI_RE.findall(text + " " + " ".join(map(str, meta.values())))}
    names = [n for n in (norm(meta.get("title")), norm(path.stem)) if len(n.split()) >= 3]
    arxiv = ARXIV_FILE.search(path.stem)
    scored = []
    for ref in refs:
        doi = ref.get("doi") or ""
        number = (ref.get("arxiv") or (doi.split("arxiv.")[1] if doi.startswith("10.48550/arxiv.") else "")).lower()
        title = norm(re.sub(r"(?<=[^\W\d_])\d+(?:,\d+)*", " ", ref.get("title") or ""))
        long_enough = len(title.split()) >= 3
        lead = surname(ref["authors"][0]) if ref.get("authors") else ""
        by_doi = bool(doi) and doi in printed or bool(number) and (
            f"arxiv:{number}" in flat or bool(arxiv) and arxiv.group(1) == number)
        score = fuzz.partial_ratio(title, page[:1500]) if title and len(title) <= len(page[:1500]) else 0
        at = title_position(title, page[:2000]) if long_enough else -1
        beside = at >= 0 and has_words(lead, page[max(0, at - 300):at + len(title) + 600])
        named = long_enough and any(fuzz.ratio(title, n) >= 92 for n in names)
        sure = beside or ((named or (by_doi and score >= 70)) and has_words(lead, page[:1500]))
        if long_enough:  # for suggestions, a name may be cut off or have more in it
            score = max([score, *(fuzz.partial_ratio(title, n) for n in names)])
        scored.append((sure, by_doi, score, ref))
    scored.sort(key=lambda t: t[:3], reverse=True)
    likely = [{"number": r["number"], "title": r.get("title"), "score": round(s)}
              for _, d, s, r in scored[:3] if d or s >= 70]
    sure = [t for t in scored if t[0]]
    if len(sure) > 1 and sure[0][1] and not sure[1][1]:
        sure = sure[:1]  # its own DOI is printed on the page as well
    if len(sure) > 1:  # the same source listed twice is not a doubt
        same = duplicates(refs).get(sure[0][3]["number"], [])
        if all(t[3]["number"] in same for t in sure[1:]):
            sure = [min(sure, key=lambda t: t[3]["number"])]
    if len(sure) == 1:
        return sure[0][3], "DOI, title and author" if sure[0][1] else "title and author", likely
    return None, problem or ("fits more than one reference" if sure else "no certain match"), likely


@locked
def file_into(project, path, ref, how):
    folder, saved = folders(project)[identity(ref)]
    name, known = folder.name + ".pdf", facts(path)
    if path.resolve() != (folder / name).resolve():
        if (folder / name).exists():
            raise SystemExit(f"[{ref['number']}] already has a PDF: {folder / name}")
        shutil.move(str(path), str(folder / name))
    saved["read_pages"] = None  # chosen for another PDF
    saved.pop("unavailable", None)
    saved["file"] = {"name": name, "original_name": path.name, "sha256": sha256(folder / name),
                     "matched_by": how, "added": now(), **known}
    write_json(folder / "source.json", saved)


def by_number(project, refs, number):
    ref = next((r for r in refs if r["number"] == number), None)
    if not ref:
        raise SystemExit(f"No reference [{number}]")
    return folders(project)[identity(ref)]


@locked
def set_aside(project, path):
    """Move a PDF out of the way. Nothing is ever deleted."""
    target = free_path(project.unmatched, path.name)
    shutil.move(str(path), str(target))
    return target


@locked
def remove(project, refs, number):
    """Take the PDF away from a source, and from the same source listed under another number."""
    folder, saved = by_number(project, refs, number)
    if not saved.get("file"):
        raise SystemExit(f"[{number}] has no PDF.")
    file = saved["file"]
    path = folder / file["name"]
    if path.exists():
        named = free_path(project.unmatched, file["original_name"])
        shutil.move(str(path), str(named))
    saved["file"] = None
    write_json(folder / "source.json", saved)
    for n in duplicates(refs).get(number, []):
        folder, saved = by_number(project, refs, n)
        if saved.get("file") and saved["file"]["sha256"] == file["sha256"]:
            (folder / saved["file"]["name"]).unlink(missing_ok=True)  # an identical copy
            saved["file"] = None
            write_json(folder / "source.json", saved)


@locked
def assign(project, refs, path, number, replace=False):
    """The user says which source a PDF belongs to."""
    ref = next((r for r in refs if r["number"] == number), None)
    if not ref:
        raise SystemExit(f"No reference [{number}]")
    facts(path)  # refuse damaged files before touching anything
    if folders(project)[identity(ref)][1].get("file"):
        if not replace:
            raise SystemExit(f"[{number}] already has a PDF.")
        remove(project, refs, number)
    file_into(project, path, ref, "assigned by you")


@locked
def choose_pages(project, refs, number, text):
    """Pages the user wants checked, instead of the ones the app would pick. Empty goes back to automatic."""
    folder, saved = by_number(project, refs, number)
    if not saved.get("file"):
        raise SystemExit(f"[{number}] has no PDF.")
    saved["read_pages"] = reading.parse_pages(text, saved["file"]["pages"]) or None
    write_json(folder / "source.json", saved)


@locked
def set_unavailable(project, refs, number, yes):
    """The user cannot get this PDF. Its citations are then decided by hand."""
    for n in {number, *duplicates(refs).get(number, [])}:
        folder, saved = by_number(project, refs, n)
        if yes and saved.get("file"):
            raise SystemExit(f"[{n}] has a PDF.")
        saved["unavailable"] = bool(yes)
        write_json(folder / "source.json", saved)


@locked
def from_web(project, refs, number, path, page):
    """File a saved web page, and remember where and when it was saved."""
    assign(project, refs, path, number, replace=True)
    folder, saved = by_number(project, refs, number)
    saved["file"].update(web=page, matched_by="saved from its web page")
    write_json(folder / "source.json", saved)


def doubt(path, refs, number):
    """Why this PDF may be the wrong one for a source, or None."""
    match, _, likely = identify(path, refs)
    if match:
        same = [match["number"], *duplicates(refs).get(match["number"], [])]
        return None if number in same else f"This looks like [{match['number']}] {match.get('title')}."
    if first_pages(path)[1] or number in [x["number"] for x in likely]:
        return None  # a scan cannot be compared; a similar title is good enough
    return f"The title of [{number}] was not found at the start of this PDF."


def scan_source_folder(project, folder, saved, ref, refs, report):
    """Notice PDFs the user added, renamed or removed inside one source folder."""
    known = saved.get("file")
    if known and not (folder / known["name"]).exists():
        same = [p for p in folder.glob("*.pdf") if sha256(p) == known["sha256"]]
        if same:
            same[0].rename(folder / known["name"])
        else:
            saved["file"] = known = None
            write_json(folder / "source.json", saved)
    for pdf in sorted(folder.glob("*.pdf")):
        if known and pdf.name == known["name"]:
            continue
        match, why, likely = identify(pdf, refs)
        wrong = match is not None and match["number"] != ref["number"]
        if known or wrong:
            report["questions"].append({
                "file": pdf.relative_to(project.dir).as_posix(), "likely": likely,
                "reason": f"looks like [{match['number']}], not [{ref['number']}]" if wrong else "extra PDF in this folder"})
            continue
        if "scan" not in why and first_pages(pdf)[1]:
            report["questions"].append({"file": pdf.relative_to(project.dir).as_posix(), "likely": [], "reason": why})
            continue
        how = why if match else "placed in its folder by you"
        file_into(project, pdf, ref, how)
        known = {"name": folder.name + ".pdf"}
        report["filed"].append({"number": ref["number"], "original": pdf.name, "by": how})


@locked
def add_missing_facts(project):
    """For PDFs that were filed before these facts were recorded."""
    for folder, saved in folders(project).values():
        if saved.get("file") and "filler" not in saved["file"] and (folder / saved["file"]["name"]).exists():
            saved["file"].update(facts(folder / saved["file"]["name"]))
            write_json(folder / "source.json", saved)


@locked
def scan(project, refs):
    """File every PDF we are sure about. Doubtful ones stay where they are and are reported."""
    report = {"filed": [], "questions": [], "missing": []}
    by_ident = {identity(r): r for r in refs}
    for ident, (folder, saved) in folders(project).items():
        if ident in by_ident:
            scan_source_folder(project, folder, saved, by_ident[ident], refs, report)
    filed = {i: s["file"]["sha256"] for i, (_, s) in folders(project).items() if s.get("file")}
    for pdf in sorted([*project.inbox.rglob("*.pdf"), *project.sources.glob("*.pdf")]):
        rel, digest = pdf.relative_to(project.dir).as_posix(), sha256(pdf)
        if digest in filed.values():
            report["questions"].append({"file": rel, "reason": "duplicate of a PDF already filed", "likely": []})
            continue
        ref, why, likely = identify(pdf, refs)
        if ref and identity(ref) in filed:
            ref, why = None, f"[{ref['number']}] already has a different PDF"
        if not ref:
            report["questions"].append({"file": rel, "reason": why, "likely": likely})
            continue
        file_into(project, pdf, ref, why)
        filed[identity(ref)] = digest
        report["filed"].append({"number": ref["number"], "original": pdf.name, "by": why})
    for a, others in duplicates(refs).items():
        folder, saved = by_number(project, refs, a)
        for b in others if not saved.get("file") else ():
            other, has = by_number(project, refs, b)
            if not has.get("file"):
                continue
            how, name = f"same source as [{b}]", folder.name + ".pdf"
            shutil.copy2(other / has["file"]["name"], folder / name)
            saved.pop("unavailable", None)
            saved["file"] = {**has["file"], "name": name, "matched_by": how, "added": now()}
            write_json(folder / "source.json", saved)
            filed[saved["identity"]] = has["file"]["sha256"]
            report["filed"].append({"number": a, "original": has["file"]["original_name"], "by": how})
            break
    add_missing_facts(project)
    report["missing"] = [r["number"] for r in refs if identity(r) not in filed]
    return report
