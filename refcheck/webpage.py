"""Save a public web page as a PDF, so it can be searched, highlighted and checked like any paper."""
import html
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pymupdf

from .grounding import PDF_LOCK, letters
from .project import safe_name

BROWSERS = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ReferenceChecker/1.0"
BY_HAND = "Open it in your browser, save it as a PDF with Ctrl+P and upload that."


def printed_link(raw):
    """A link in a printed bibliography entry, also if the PDF put spaces into it."""
    raw = re.sub(r"\s+([:/.\-_?=&#~%])\s*", r"\1", raw or "")
    m = re.search(r"https?://[^\s<>\"]+", raw)
    return m.group().rstrip(".,;)") if m else None


def suggest(ref):
    for link in (ref.get("url"), printed_link(ref.get("raw"))):
        if link and re.match(r"https?://", link) and "doi.org/" not in link:
            return link
    return None


def browser():
    for root in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for b in BROWSERS:
            path = Path(os.environ.get(root) or "C:/nowhere") / b
            if path.exists():
                return str(path)
    found = shutil.which("msedge") or shutil.which("chrome") or shutil.which("chromium")
    if not found:
        raise SystemExit(f"Neither Edge nor Chrome was found. {BY_HAND}")
    return found


def look(url):
    """Open the address and make sure that the page really exists."""
    try:
        with httpx.Client(follow_redirects=True, timeout=40, headers={"User-Agent": AGENT}) as web:
            r = web.get(url)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise SystemExit(f"The page could not be opened ({type(e).__name__}). Check the link and your connection.")
    if r.status_code >= 400:
        raise SystemExit(f"The website answered with error {r.status_code}. " + (
            "The link may be wrong." if r.status_code in (404, 410) else BY_HAND))
    return r


def print_page(url, path):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        try:
            subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-sync",
                            f"--user-data-dir={profile}", "--no-pdf-header-footer", f"--print-to-pdf={path}", url],
                           capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise SystemExit(f"The page took too long to load. {BY_HAND}")


def save(url, folder):
    """Save the page in `folder`. Returns (path, {url, title, saved})."""
    url = url.strip()
    try:
        parts = urlsplit(url)
        proper = parts.scheme in ("http", "https") and parts.hostname and not re.search(r"[\s\"<>\x00-\x1f]", url)
    except ValueError:
        proper = False
    if not proper:
        raise SystemExit("Enter a full link that starts with https://")
    response = look(url)
    kind, path = response.headers.get("content-type", "").lower(), Path(folder) / "page.pdf"
    if "pdf" in kind:
        path.write_bytes(response.content)
        title = Path(parts.path).stem
    elif "html" in kind:
        found = re.search(r"<title[^>]*>(.*?)</title>", response.text, re.I | re.S)
        title = " ".join(html.unescape(found.group(1)).split()) if found else parts.hostname
        print_page(url, path)
        if not path.exists():
            raise SystemExit(f"The page could not be saved. {BY_HAND}")
        with PDF_LOCK, pymupdf.open(path) as doc:
            if sum(len(letters(p.get_text())) for p in doc) < 200:
                raise SystemExit(f"The saved page has almost no text. {BY_HAND}")
    else:
        raise SystemExit(f"This link is not a web page or a PDF ({kind or 'unknown type'}).")
    named = path.rename(path.with_name(safe_name(title, "Web page")[:100].strip(". ") + ".pdf"))
    return named, {"url": url, "title": title, "saved": date.today().isoformat()}
