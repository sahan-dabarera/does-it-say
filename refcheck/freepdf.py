"""Download free (open-access) copies of the papers that are still missing.

Only references with a DOI or an arXiv number are tried. Where a free copy is comes from arXiv itself and from
the open-access locations OpenAlex lists; only the DOI is sent to OpenAlex. Each file goes to the inbox and is
then filed by the usual scan, which files a PDF only when its first page shows the reference's title or DOI
together with the first author. Anything less certain becomes a question for the user, as with an upload.

Results are kept in each source.json as "free": {when, result, note, url}. Results: filed, question (downloaded,
waiting for the user's decision), none (no free copy is known), failed (known, but it could not be downloaded).
"""
import time

import httpx

from . import library, workflow
from .project import now, write_json

AGENT = "DoesItSay (open-access PDF download; https://github.com/sahan-dabarera/does-it-say)"
MAX_BYTES = 80 * 1024 * 1024
PAUSE = {"arxiv.org": 3.0}  # arXiv asks for a few seconds between requests
DEFAULT_PAUSE = 1.0


def arxiv_number(ref):
    doi = (ref.get("doi") or "").lower()
    return ref.get("arxiv") or (doi.split("arxiv.", 1)[1] if doi.startswith("10.48550/arxiv.") else None)


def wanted(project, refs):
    """References without a PDF that can be looked up, in order. Papers the user cannot get are left alone."""
    places = library.folders(project)
    out = []
    for r in refs:
        saved = places.get(library.identity(r), (None, {}))[1]
        if not saved.get("file") and not saved.get("unavailable") and (r.get("doi") or arxiv_number(r)):
            out.append(r)
    seen, unique = set(), []
    for r in out:  # the same source listed twice is fetched once
        key = (arxiv_number(r) or r.get("doi") or "").lower()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


class Fetcher:
    def __init__(self, http=None):
        self.http = http or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": AGENT})
        self.last = {}

    def wait_turn(self, url):
        host = httpx.URL(url).host
        pause = next((v for k, v in PAUSE.items() if host == k or host.endswith("." + k)), DEFAULT_PAUSE)
        left = self.last.get(host, 0) + pause - time.monotonic()
        if left > 0:
            time.sleep(left)
        self.last[host] = time.monotonic()

    def places(self, ref):
        """Addresses that should give a free PDF of this reference, best first."""
        urls = []
        number = arxiv_number(ref)
        if number:
            urls.append(f"https://arxiv.org/pdf/{number}")
        doi = ref.get("doi")
        if doi and not doi.lower().startswith("10.48550/arxiv."):
            url = f"https://api.openalex.org/works/doi:{doi}"
            self.wait_turn(url)
            r = self.http.get(url, params={"select": "best_oa_location,locations"})
            if r.status_code == 200:
                w = r.json()
                found = [w.get("best_oa_location") or {}, *(w.get("locations") or [])]
                urls += [l["pdf_url"] for l in found if l and l.get("is_oa") and l.get("pdf_url")]
            elif r.status_code != 404:
                r.raise_for_status()
        return list(dict.fromkeys(u for u in urls if u.startswith(("https://", "http://"))))

    def download(self, url, path):
        """Save a PDF; returns None, or why it did not work."""
        self.wait_turn(url)
        part = path.with_name(path.name + ".part")
        try:
            with self.http.stream("GET", url) as r:
                if r.status_code != 200:
                    return f"the site answered {r.status_code}"
                size, first = 0, b""
                with open(part, "wb") as out:
                    for chunk in r.iter_bytes():
                        if not first:
                            first = chunk[:1024]
                            if b"%PDF" not in first:
                                return "the site gave a web page instead of the PDF"
                        size += len(chunk)
                        if size > MAX_BYTES:
                            return "the file is larger than 80 MB"
                        out.write(chunk)
                if not size:
                    return "the file was empty"
            part.replace(path)
            return None
        except httpx.HTTPError as e:
            return f"the download failed ({type(e).__name__})"
        finally:
            part.unlink(missing_ok=True)


def find_free(project, say=print, cancelled=lambda: False, track=lambda n, state, note="": None, fetcher=None):
    """Download free copies of the missing papers and file them. Returns {number: result}."""
    refs = project.load("references")
    library.sync_folders(project, refs)
    fetcher = fetcher or Fetcher()
    todo = wanted(project, refs)
    for r in todo:
        track(r["number"], "waiting")
    results, files = {}, {}
    project.inbox.mkdir(parents=True, exist_ok=True)
    for r in todo:
        n = r["number"]
        if cancelled():
            break
        track(n, "looking")
        try:
            places = fetcher.places(r)
        except httpx.HTTPError as e:
            results[n] = {"result": "failed", "note": f"OpenAlex could not be reached ({type(e).__name__})."}
            track(n, "failed", results[n]["note"])
            continue
        if not places:
            results[n] = {"result": "none", "note": "No free copy is known."}
            track(n, "done", results[n]["note"])
            continue
        track(n, "downloading")
        path, why = project.inbox / f"free_{n:03d}.pdf", None
        for url in places:
            why = fetcher.download(url, path)
            if not why:
                files[n] = path
                results[n] = {"result": "downloaded", "note": "", "url": url}
                break
        if why:
            results[n] = {"result": "failed", "note": f"A free copy is listed, but {why}.", "url": places[0]}
            track(n, "failed", results[n]["note"])
        else:
            say(f"Downloaded [{n}] from {httpx.URL(results[n]['url']).host}")
            track(n, "done")
    by_number = {r["number"]: r for r in refs}
    if files:
        workflow.scan(project, say)
        places = library.folders(project)
        for n, path in files.items():
            file = places[library.identity(by_number[n])][1].get("file") or {}
            if file.get("original_name") == path.name:
                results[n].update(result="filed", note="")
            elif path.exists():
                results[n].update(result="question", note="Downloaded, but not certain it is this paper: see "
                                  "\"Needs your decision\".")
            else:
                results[n].update(result="failed", note="The free copy turned out to be another of your sources, "
                                  "and was filed there.")
    places = library.folders(project)
    for n, res in results.items():
        folder, saved = places[library.identity(by_number[n])]
        saved["free"] = {"when": now(), **res}
        write_json(folder / "source.json", saved)
    got = sum(r["result"] == "filed" for r in results.values())
    ask = sum(r["result"] == "question" for r in results.values())
    say(f"Free copies: {got} filed, {ask} to confirm, {len(results) - got - ask} not available"
        + (" (stopped)" if cancelled() else ""))
    return results
