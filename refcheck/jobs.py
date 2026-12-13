"""Background work: reading a thesis, and analysing papers. One job per thesis, one analysis at a time."""
import threading
import time
import traceback
from datetime import datetime

from . import freepdf, review, versions, workflow

LOCK = threading.Lock()
GRACE = 60  # seconds to wait after the limit renews, because clocks differ; also stops instant retries
jobs = {}  # project name: latest job


class Busy(Exception):
    pass


class Job:
    def __init__(self, project, kind, papers=()):
        self.project, self.kind, self.state = project, kind, "running"  # running, waiting, done, stopped, limit, failed
        self.log, self.error, self.resume_at = [], None, None
        self.papers = {n: {"number": n, "state": "waiting", "note": ""} for n in papers}
        self.cancel = threading.Event()

    @property
    def active(self):
        return self.state in ("running", "waiting")

    def track(self, number, state, note=""):
        self.papers[number] = {"number": number, "state": state, "note": note}

    def view(self):
        return {"kind": self.kind, "state": self.state, "active": self.active, "log": self.log[-50:],
                "error": self.error, "resume_at": self.resume_at, "stopping": self.active and self.cancel.is_set(),
                "papers": list(self.papers.values())}


def view(name):
    job = jobs.get(name)
    return job.view() if job else {"kind": None, "state": None, "active": False, "log": [], "error": None,
                                   "resume_at": None, "stopping": False, "papers": []}


def active(name, kind=None):
    job = jobs.get(name)
    return bool(job and job.active and kind in (None, job.kind))


def forget(name):
    """The thesis was renamed or removed."""
    with LOCK:
        jobs.pop(name, None)


def start(job, work):
    with LOCK:
        if active(job.project):
            raise Busy("This thesis is already being worked on. Wait for that to finish, or stop it.")
        other = next((j for j in jobs.values() if j.active and j.kind == job.kind == "analyse"), None)
        if other:
            raise Busy(f"{other.project} is being analysed. Only one analysis can run at a time.")
        jobs[job.project] = job

    def run():
        try:
            job.state = work(job)
        except (Exception, SystemExit) as e:
            traceback.print_exc()
            job.error = str(e) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
            job.state = "failed"
    threading.Thread(target=run, daemon=True).start()
    return job


def prepare(project):
    def work(job):
        workflow.prepare(project, job.log.append)
        return "done"
    return start(Job(project.name, "prepare"), work)


def new_version(project, pdf, bib=None):
    def work(job):
        versions.new_version(project, pdf, bib, job.log.append)
        return "done"
    return start(Job(project.name, "prepare"), work)


def undo_version(project):
    def work(job):
        versions.undo(project, job.log.append)
        return "done"
    return start(Job(project.name, "prepare"), work)


def analyse(project, numbers, again=False, auto=True):
    """Check the given papers. With auto, wait for the 5-hour limit to renew and go on."""
    redo = set(numbers) if again else set()

    def work(job):
        while True:
            left = [n for n, p in job.papers.items() if p["state"] not in ("done", "failed")]
            limit = review.check_all(project, job.log.append, job.cancel.is_set, left, redo, job.track)
            if not limit:
                unfinished = any(p["state"] not in ("done", "failed") for p in job.papers.values())
                return "stopped" if unfinished else "done"
            job.resume_at = limit.resets_at
            if not auto or limit.window != "five_hour" or not limit.resets_at:
                job.error = ("Your weekly limit is used up." if limit.window == "seven_day" else
                             "Your usage limit is used up.") + " Finished papers are saved."
                return "limit"
            until = max(limit.resets_at, time.time()) + GRACE
            job.state = "waiting"
            job.log.append(f"Waiting for the limit to renew, continues at {datetime.fromtimestamp(until):%H:%M}")
            while time.time() < until:  # short waits, so it also wakes up on time after the computer slept
                if job.cancel.wait(min(20, max(0.1, until - time.time()))):
                    return "stopped"
            job.state, job.resume_at = "running", None
    return start(Job(project.name, "analyse", numbers), work)


def download(project):
    """Download free copies of the missing papers."""
    def work(job):
        freepdf.find_free(project, job.log.append, job.cancel.is_set, job.track)
        return "stopped" if job.cancel.is_set() else "done"
    return start(Job(project.name, "download"), work)


def stop(name):
    if active(name, "analyse") or active(name, "download"):
        jobs[name].cancel.set()
