# Command line and development

## Commands

Everything the app does can also be run without the browser. From the app folder (`My_Thesis` is a project name):

    .venv\Scripts\python -m refcheck scan My_Thesis

| Command | What it does |
|---|---|
| `serve` | Start the web app (`--open` opens the browser, `--port` changes the port; default 8765) |
| `new NAME PATH` | Create a project from a thesis folder or PDF (`--move` instead of copying) |
| `run NAME` | All steps below, in order. Use after changing the thesis |
| `read NAME` | Read references and citations from the PDF, checked against LaTeX if present |
| `lookup NAME` | Find DOIs and compare details with public records (`--refresh` ignores saved answers) |
| `scan NAME` | File new PDFs from `inbox` and update the list |
| `assign NAME FILE NUMBER` | Say which reference a PDF belongs to, e.g. `assign My_Thesis inbox/x.pdf 23` |
| `check NAME` | File new PDFs, then check every paper you have (`--only 10 40` for some) |
| `trial NAME` | Measure the checker on real claims mixed with planted wrong ones from `trial/planted.json` |
| `park NAME FILE` | Move an unrelated PDF to `_unmatched` |

A PDF is only filed when the match is certain; otherwise it stays in `inbox` and you are asked.

## Folders

    projects/<thesis>/
      thesis/       the thesis PDF (and LaTeX), and later versions next to them; never changed
      incoming/     files uploaded for a new version, and versions you went back from
      versions/     the reading of each earlier version (vN/)
      inbox/        new PDFs waiting to be filed
      sources/      one folder per reference, e.g. 023_Samson_1995_Control-Of-Chained-.../
      _unmatched/   PDFs you said are unrelated
      data/         the latest result of each step, your decisions and the chats
      runs/         every earlier result, by date, for comparing experiments
      trial/        planted claims and trial results
      output/       sources.html, a searchable list of the sources

`projects/` is ignored by git.

## Tests

    .venv\Scripts\python -m pytest tests

Set `REFCHECK_PROJECTS` to another folder to try things without touching your own projects. The tests never call
Claude.

## Code layout

| Module | Role |
|---|---|
| `refcheck/server.py`, `refcheck/web/` | The web app: FastAPI and plain HTML/JS pages |
| `refcheck/thesis_pdf.py`, `latex.py`, `bibcheck.py` | Reading the thesis and its references |
| `refcheck/lookup.py` | DOI lookup on Crossref and OpenAlex |
| `refcheck/library.py`, `sources.py`, `webpage.py` | Filing PDFs, the source list, saving web pages |
| `refcheck/checker.py`, `grounding.py`, `engine.py` | The claim check, quote matching and the `claude` call |
| `refcheck/review.py`, `chat.py`, `final_report.py` | Decisions, the chat and the report |
| `refcheck/versions.py` | Matching citations across thesis versions |
