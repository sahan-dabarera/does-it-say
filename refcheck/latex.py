"""Optional accuracy boost: read .tex and .bib when the thesis comes with them."""
import re

import bibtexparser
from bibtexparser.bparser import BibTexParser
from pylatexenc.latex2text import LatexNodes2Text

from .textutil import clean_doi

_CITE = re.compile(r"\\([a-zA-Z]*cite[a-zA-Z]*)\*?\s*((?:\[[^\]]*\]\s*){0,2})\{([^}]*)\}")
_INPUT = re.compile(r"\\(?:input|include|subfile)\s*\{([^}]+)\}")


def to_text(s):
    return " ".join(LatexNodes2Text().latex_to_text(s or "").split())


def flatten(tex, root=None, seen=None):
    """Follow \\input and \\include from the main file. Unused files are never read."""
    root, seen = root or tex.parent, seen if seen is not None else set()
    if tex in seen or not tex.exists():
        return ""
    seen.add(tex)
    src = re.sub(r"(?<!\\)%.*", "", tex.read_text("utf-8", errors="replace"))

    def sub(m):
        f = root / m.group(1).strip()
        return flatten(f if f.suffix == ".tex" else f.with_name(f.name + ".tex"), root, seen)
    return _INPUT.sub(sub, src)


def citations(tex):
    """Every (command, keys) in document order."""
    out = []
    for m in _CITE.finditer(flatten(tex)):
        if m.group(1).lower() == "nocite":
            continue
        out += [{"key": k.strip(), "command": m.group(1)} for k in m.group(3).split(",") if k.strip()]
    return out


def bibliography(tex):
    """Every .bib entry loaded by the main file, keyed by citation key."""
    src, out = flatten(tex), {}
    names = re.findall(r"\\addbibresource(?:\[[^\]]*\])?\{([^}]+)\}", src)
    for group in re.findall(r"\\bibliography\{([^}]+)\}", src):
        names += [n.strip() + ".bib" for n in group.split(",")]
    for name in names:
        if (tex.parent / name).exists():
            out.update(parse_bib(tex.parent / name))
    return out


def parse_bib(path):
    """Every entry of one .bib file, keyed by citation key."""
    out = {}
    if path.exists():
        parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False, interpolate_strings=True)
        for e in bibtexparser.loads(path.read_text("utf-8", errors="replace"), parser).entries:
            eprint = e.get("eprint", "")
            arxiv = eprint if "arxiv" in (e.get("eprinttype", "") + e.get("archiveprefix", "")).lower() else None
            year = re.search(r"\d{4}", e.get("year") or e.get("date") or "")
            people = re.split(r"\s+and\s+", (e.get("author") or e.get("editor") or "").replace("\n", " "))
            out[e["ID"]] = {
                "type": e["ENTRYTYPE"].lower(),
                "title": to_text(e.get("title")),
                "authors": [to_text(a) for a in people if a.strip()],
                "year": int(year.group()) if year else None,
                "venue": to_text(e.get("journal") or e.get("journaltitle") or e.get("booktitle")
                                 or e.get("institution") or e.get("publisher")) or None,
                "doi": clean_doi(e.get("doi") or e.get("url")),
                "arxiv": arxiv,
                "url": e.get("url"),
            }
    return out
