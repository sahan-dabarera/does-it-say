"""Build output/sources.html: one self-contained, searchable page."""
import html
import json
from pathlib import Path
from urllib.parse import quote, quote_plus

from .library import folders, identity


def find_link(r):
    if r.get("doi"):
        return "https://doi.org/" + quote(r["doi"], safe="/")
    if (r.get("url") or "").startswith(("http://", "https://")):
        return r["url"]
    return "https://www.google.com/search?q=" + quote_plus(r.get("title") or r["raw"][:150])


def build(project, refs, cites, scan):
    saved, rows = folders(project), []
    for r in refs:
        folder, s = saved[identity(r)]
        rows.append({
            "n": r["number"], "title": r.get("title") or r["raw"], "authors": r.get("authors") or [],
            "year": r.get("year"), "venue": r.get("venue"), "doi": r.get("doi"), "manual": r["manual"],
            "status": r["lookup"]["status"], "notes": r["lookup"]["notes"],
            "suggested": r["lookup"].get("suggested_doi"), "link": find_link(r),
            "pdf": f"../sources/{folder.name}/{s['file']['name']}" if s.get("file") else None,
            "cites": [{"p": c["page"], "s": c["sentence"], "t": c["where"] == "table"}
                      for c in cites if c["reference"] == r["number"]]})
    data = json.dumps({"rows": rows, "questions": scan["questions"]}, ensure_ascii=False).replace("<", "\\u003c")
    page = (Path(__file__).parent / "sources.html").read_text("utf-8")
    out = project.output / "sources.html"
    out.write_text(page.replace("__NAME__", html.escape(project.name)).replace("__DATA__", data), "utf-8")
    return out
