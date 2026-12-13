# DoesItSay

**Check that every paper you cite in your thesis actually says what you claim it says.**

DoesItSay reads your thesis, finds every citation, and asks Claude whether the cited paper supports the
sentence. It then copies the exact supporting passage out of the paper. The app finds that passage in the PDF and
highlights it next to your sentence, so you check the evidence yourself instead of trusting the AI. You go
through the citations one by one (OK, needs fixing, or discuss it with Claude) and end with a report of
what to change in the thesis.

It runs on your own computer with your own Claude subscription. Your thesis and papers stay in the `projects`
folder on your disk; only the text being checked is sent to Claude.

## Status, honestly

- **Built and tested on Windows 11.** macOS and Linux should mostly work but are untested; `start.bat`, the
  Recycle Bin and the "a folder is open in Explorer" check are Windows-only.
- **Needs Claude Code** (the `claude` command), signed in to a Claude subscription. Codex and API keys are not
  supported yet.
- **Citations:** numbered styles like `[12]` work from any PDF. Author-year styles work only when the citations
  in the PDF are clickable links (as LaTeX with `hyperref` makes them).
- **Usage:** checking a whole thesis is a big job. For a master's thesis with about 200 citations and 80 papers it
  made about 150 Claude Opus requests, worth about 32 USD at API prices (on a subscription you pay nothing
  extra). On a Pro plan this can take several 5-hour usage windows; the app waits for the limit to reset and
  continues by itself.
- **It suggests, you decide.** The colours are Claude's opinion. A quote is only shown if it really is in
  the PDF, but whether it supports your sentence is your call.
- One person's project, shared as is. Issues and pull requests are welcome.

## Install

You need [Python](https://www.python.org/downloads/) 3.12 or newer (tested on 3.12, 3.13 and 3.14) and
[Claude Code](https://code.claude.com/docs), signed in (run `claude` once and log in).

In PowerShell:

    git clone https://github.com/sahan-dabarera/does-it-say.git DoesItSay
    cd DoesItSay
    py -m venv .venv
    .venv\Scripts\pip install -r requirements.txt

Then double-click `start.bat` (or run `.venv\Scripts\python -m refcheck serve --open`). The app opens in your
browser at http://localhost:8765. Your theses are kept in the `projects` folder, which git ignores.

If `py` is not found, use `python -m venv .venv`. On macOS or Linux use `python3 -m venv .venv` and `.venv/bin/pip`, and start with
`.venv/bin/python -m refcheck serve --open`.

## Let Claude Code set it up

If you have Claude Code, open it in the folder where you want the app and paste this prompt:

```text
Set up DoesItSay for me from https://github.com/sahan-dabarera/does-it-say on this computer.
1. Check that git and Python 3.12 or newer are installed. If one is missing, tell me how to
   install it and stop; do not install system software yourself.
2. Clone the repository into a folder called DoesItSay here, unless it already exists.
3. Create a virtual environment in DoesItSay/.venv and install requirements.txt into it.
4. Run the tests with: .venv/Scripts/python -m pytest -q tests (on macOS or Linux: .venv/bin/python).
   Report the result. A failing test is a reason to stop and show me the output.
5. Check that the `claude` command works (claude --version) and remind me that I must be
   signed in to a Claude subscription for the checks to run.
6. Start the app with: .venv/Scripts/python -m refcheck serve --open, and tell me the address.
   Leave it running.
Do not change any of the app's files, and do not create or edit anything outside the DoesItSay folder.
Finally, tell me in a few lines how to start it again next time.
```

## Step by step

**Starting:** double-click `start.bat` (or run `.venv\Scripts\python -m refcheck serve --open`). A browser tab
opens at http://localhost:8765. Keep the black window open while you work; closing it stops the app. Your work is
saved as you go, so you can stop and continue any time.

1. **Add your thesis (Home).** Give it a name and upload the thesis PDF. Add the `.bib` file too if you have it:
   it makes reading the references more reliable. The app reads every reference and every citation.
2. **Check what was found (Thesis).** The number of references and citations, and warnings, for example a
   reference that is never cited or details that differ from public records (the DOI, year or authors).
3. **Collect the papers (Sources).** Each reference has a row with a link to the paper (its DOI) or a Google search for it. Download the PDFs with any
   file name and drop them on the page: the app works out which reference each one is, renames it and files it.
   If it is not sure, it asks you. For a paper behind a paywall choose "I cannot get this PDF"; for documentation
   or a standard on a website choose "Use web page".
4. **Check them (Sources, Analyse).** Choose the papers and press Analyse. Claude reads each paper and judges every
   sentence that cites it, usually in well under a minute per paper. If a usage limit is reached, the app waits until it
   resets and continues by itself, as long as the computer and the app stay on.
5. **Review (Review).** For each citation you see your sentence on the left and the paper on the right, with the
   supporting passage highlighted and Claude's verdict in colour. Press **Y** if it is fine or **N** if it needs
   fixing, and say what to change. Not sure? Press **C** to discuss that citation with Claude, then "Use this" to
   take its suggestion. **J** goes to the next issue.
6. **Get the to-do list (Report).** Every fix in thesis order, with the new wording. Save it as PDF or Markdown and
   tick the fixes off as you edit the thesis.
7. **Upload the corrected thesis (Thesis, New version).** Your decisions are kept, even if the numbering changed.
   Only changed and new citations need checking again.

On the home page each thesis can be renamed or moved to the Recycle Bin.

## More about each page

1. **Home:** upload the thesis PDF and, if you have it, the `.bib` file.
2. **Thesis:** what was found, and warnings about the bibliography.
3. **Sources:** drop in PDFs with any file name. Sure matches are filed and renamed, doubtful ones become a
   question, exact duplicates are skipped. Removed PDFs go to "Set aside"; nothing is deleted.
   **Analyse** checks the papers you choose. After a 5-hour limit it can wait and continue by itself, as long as
   the computer is on and the app is running. Only one thesis can be analysed at a time.
4. **Review:** confirm each citation.
5. **Report:** after the review, a list of what to change in the thesis, in thesis order. Save it as a PDF or as
   Markdown, and tick each fix when it is done.
6. **New version:** after editing, upload the new PDF on the Thesis page. Sources, PDFs, results and decisions that
   still apply are kept, also when the numbering changes. Changed and new citations become "Not checked"; analyse
   their papers again (only the new claims are sent to Claude). "Go back to version N" undoes it.

**A paper you cannot get** (paywall, no library access): under Sources choose "I cannot get this PDF". Its citations
then wait for your own decision: "Checked it myself" (with a note on how), "Needs fixing", or "Keep, not verified".
They are listed separately in the report.
**A web page** (documentation, a standard online): "Use web page" saves the page as a PDF, with its address and
the date, and it is then checked like a paper.

A scanned PDF has no text to compare quotes with, so its results always say "read the page yourself".

## Review screen

| Key | Action |
|---|---|
| Y / N | Citation is OK / needs fixing (press again to clear) |
| K | Keep without a check (only for papers you cannot get) |
| C | Discuss this citation with Claude; Esc goes back to the list, J to the next citation |
| S or J / K | Next / previous |
| Space | Next passage in the paper |
| / | Search the paper; Enter for the next hit |
| H | Hide or show the side panel |
| M | Write a note |
| Z | Undo the last decision |

Click a colour to show only those citations, click it again to show all; Ctrl+click adds a colour.
Both edges of the middle panel can be dragged, and so can the line above the citation list in the side panel:
the list keeps that height while the part above it scrolls. Double-click a line to reset it. "Needs fixing" asks what to change: reword the sentence, use a
different source (with a note on what it must show), remove the citation or remove the claim.

**Discuss with Claude** opens a chat about one citation. Claude gets the sentence, the text around it, the claim,
the result, your note and the paper (for long sources the pages that were read, and it can ask for more). Its
quotes are checked against the paper and can be clicked to highlight them. "Use this" saves its suggestion as the fix
and shows a short summary: the problem, the fix (still editable) and a box for your note. "Next issue" (J, or
Ctrl+Enter in the note) then opens the next citation without a decision, within the colours you selected.
A first question costs about 1-2% of a 5-hour window; follow-ups are cheaper.

The colours are only Claude's suggestion. Your decisions are saved separately in `data/decisions.json`,
and every change is also logged in `data/decisions_log.jsonl`.

## Command line

The same steps without the browser. Run from this folder in PowerShell. `My_Thesis` is the project name.

    .venv\Scripts\python -m refcheck scan My_Thesis

| Command | What it does |
|---|---|
| `new NAME PATH` | Create a project from a thesis folder or PDF (`--move` instead of copying) |
| `run NAME` | Everything below, in order. Use after changing the thesis |
| `read NAME` | Read references and citations from the PDF, checked against LaTeX if present |
| `lookup NAME` | Find DOIs and compare details with public records (`--refresh` ignores saved answers) |
| `scan NAME` | File new PDFs and update the list |
| `assign NAME FILE NUMBER` | Say which reference a PDF belongs to, e.g. `assign My_Thesis inbox/x.pdf 23` |
| `check NAME` | File new PDFs, then check every paper you have (`--only 10 40` for some). Same as the button on the screen |
| `trial NAME` | Test the claim check on real claims mixed with the planted wrong ones in `trial/planted.json` |
| `park NAME FILE` | Move an unrelated PDF to `_unmatched` |

To add papers, drop PDFs with any file name into `inbox`, then run `scan`.
A PDF is only filed when the match is certain; otherwise it stays put and you are asked.

## Folders

    projects/<thesis>/
      thesis/       the thesis PDF and LaTeX, and later versions next to them; never changed
      incoming/     files uploaded for a new version, and versions you went back from
      versions/     the reading of each earlier version (vN/)
      inbox/        drop new PDFs here
      sources/      one folder per reference: 023_Samson_1995_Control-Of-Chained-.../
                      source.json and the PDF under the same name
      _unmatched/   PDFs you said are unrelated
      data/         latest result of each stage
      runs/         every earlier result, by date, for comparing experiments
      trial/        planted claims and the results of each trial
      output/       sources.html, the searchable list

## How a claim is checked

1. Claude rewrites each citation as a self-contained claim (`data/claims.json`).
2. Claude reads the cited paper, with no tools, and returns a verdict with copied quotes.
3. The app looks up every quote in the PDF. A quote that is not there is discarded, and a verdict left
   without quotes becomes `unverified`. The quote's position is what gets highlighted.

Claude reads the text of a paper, not pictures of its pages, which costs about half as much. Where a figure or table
has to be seen, only those pages are sent as pictures. In a source with more than 40 pages, the app first finds the
pages that fit the claims: about 25, and up to 15 more for claims that are still open. The result then says which pages were read,
and you can choose other pages under Sources. Scans have no text to search, so long ones need you to choose the pages.

This runs through the `claude` command on your own subscription. Finished papers are saved, so after a
usage limit the same command or button continues where it stopped. The thesis sentences and the papers are sent to Claude.

## Limits

- Without clickable citations, only numbered `[1]` styles can be read, not author-year.
- Lookup sends titles, authors, years and DOIs to doi.org, Crossref and OpenAlex.
  If a reference has no title field, its printed bibliography entry is sent. Thesis text is never sent.

## Similar tools

As far as I know, nothing else does exactly this. The closest:

- **[scite](https://scite.ai) Reference Check** shows how *other* papers cite your references (supporting,
  contrasting, retracted). It does not read the cited paper to see whether it backs *your* sentence.
- **[citefact](https://github.com/hearthresearch/citefact)** checks claims against the full text of the sources in
  your Zotero library, with an API key. It reads Markdown manuscripts with author-year citations.
- **[SemanticCite](https://github.com/sebhaan/semanticcite)** is a research project that classifies citations as
  supported, partially supported, unsupported or uncertain.
- Tools such as **[sourceror](https://pypi.org/project/sourceror/)** check that references *exist* and their details
  are right, which DoesItSay also does in a simpler way, but not what the paper says.

What DoesItSay adds: it starts from the thesis PDF you already have, files your downloaded papers for you, shows
each verdict next to the highlighted passage in the paper, and turns your decisions into a list of fixes that
carries over to the next version of the thesis. It runs on a Claude subscription, so there is no API bill.

## Ideas and plans

Next steps are in `docs/later.md`; a public website with your own API key in `docs/public-website.md`;
a browser extension that collects papers in `docs/browser-extension.md`.

## Tests

    .venv\Scripts\python -m pytest tests

Set `REFCHECK_PROJECTS` to another folder to try things without touching your own projects.
