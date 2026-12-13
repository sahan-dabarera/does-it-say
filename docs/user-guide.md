# User guide

Start the app with `start.bat` (or `.venv\Scripts\python -m refcheck serve --open`). It opens at
http://localhost:8765. Keep its window open while you work; everything is saved as you go.

- [1. Add a thesis](#1-add-a-thesis)
- [2. Check what was found](#2-check-what-was-found)
- [3. Collect the papers](#3-collect-the-papers)
- [4. Analyse](#4-analyse)
- [5. Review](#5-review)
- [6. Report](#6-report)
- [7. A new version of the thesis](#7-a-new-version-of-the-thesis)

## 1. Add a thesis

On the home page, give the thesis a name and upload its PDF. Add the `.bib` file too if you have one: it makes
reading the references more reliable. Each thesis can later be renamed or moved to the Recycle Bin from the same page.

## 2. Check what was found

The **Thesis** page shows how many references and citations were found, with warnings such as a reference that is
never cited, or details (DOI, year, authors) that differ from public records.

## 3. Collect the papers

The **Sources** page lists every reference, with a link to the paper (its DOI) or a Google search for it.

- **Download free copies:** the button looks up every missing paper that has a DOI or arXiv number on arXiv and
  OpenAlex, downloads the free (open-access) copies and files them. On one master's thesis about two thirds of
  the papers had a free copy. A copy the app is not sure about goes to "Needs your decision"; a paper with no
  free copy says so, and you get it yourself.
- **Add PDFs:** drop them on the page with any file name. The app works out which reference each one belongs to,
  renames it and files it. If it is not sure, it asks you. Exact duplicates are skipped. Removed PDFs go to
  "Set aside"; nothing is ever deleted.
- **A paper you cannot get** (paywall, no library access): choose "I cannot get this PDF". Its citations then wait
  for your own decision and are listed separately in the report.
- **A web page** (documentation, an online standard): choose "Use web page". The page is saved as a PDF with its
  address and the date, and then checked like a paper.
- **Scanned PDFs** have no text to compare quotes with, so their results always say "read the page yourself".

## 4. Analyse

Choose the papers and press **Analyse**. Claude reads each paper and judges every sentence that cites it, usually in
well under a minute per paper. If your usage limit is reached, the app waits until it resets and continues by itself,
as long as the computer and the app stay on. One thesis is analysed at a time.

## 5. Review

Each citation shows your sentence and the cited paper side by side, with the supporting passage highlighted and
Claude's verdict as a colour: supported, partly supported, contradicted, no supporting passage found, read it
yourself, source credit, or not checked.
The colours are only a suggestion; you decide.

| Key | Action |
|---|---|
| `Y` / `N` | OK / needs fixing (press again to clear) |
| `K` | Keep without a check (only for papers you cannot get) |
| `C` | Discuss this citation with Claude (`Esc` goes back) |
| `J` or `S` / `K` | Next / previous citation |
| `Space` | Next highlighted passage in the paper |
| `/` | Search the paper (`Enter` for the next hit) |
| `M` | Write a note |
| `H` | Hide or show the side panel |
| `Z` | Undo the last decision |

**Needs fixing** asks what to change: reword the sentence, use a different source (with a note on what it must
show), remove the citation, or remove the claim.

**Filters:** click a colour to show only those citations, click it again to show all, `Ctrl`+click to add a colour.

**Layout:** drag the edges of the middle panel and the line above the citation list; double-click a line to reset it.

### Discuss with Claude

`C` opens a chat about one citation. Claude gets your sentence and the text around it, the claim, the verdict, your
note and the paper (for long papers the pages already read, and it can ask for more). The quotes it gives are
checked against the paper and can be clicked to highlight them.

When Claude proposes a fix, **Use this** saves it and shows a short summary: the problem, the fix (still editable)
and a box for your note. **Next issue** (`J`, or `Ctrl+Enter` in the note) opens the next citation that has no
decision yet, within the colours you selected. A first question uses about 1-2% of a 5-hour usage window;
follow-ups use less.

## 6. Report

After the review, the **Report** page lists every fix in thesis order, with the new wording where you have one.
Save it as PDF or Markdown and tick each fix as you edit the thesis.

## 7. A new version of the thesis

After editing, upload the new PDF on the **Thesis** page under "Upload new version". Sources, results and decisions
that still apply are kept, even when the citation numbers change. The page shows which fixes were applied. Changed and
new citations become "Not checked"; analyse their papers again and only the new claims are sent to Claude.
"Go back to version N" undoes the upload.
