# How it works

## Reading the thesis

The app reads references and citations from the thesis PDF. Clickable citations (as LaTeX with `hyperref` makes
them) are followed to the exact reference; without them, numbered styles like `[12]` are parsed from the text.
A `.bib` file, if given, is used to check the result. DOIs are looked up on Crossref and OpenAlex and accepted
only when title, authors and year agree.

## Checking a citation

1. Claude rewrites each citation as a self-contained claim, using the paragraph around it.
2. Claude reads the cited paper, with no tools, and returns a verdict for each claim with quotes copied from the
   paper.
3. The app looks up every quote in the PDF. A quote that is not there is discarded, and a verdict left without
   quotes becomes "read it yourself". The position of each quote that is found is what gets highlighted.

Step 3 is the guard against made-up evidence: nothing is shown as support unless it really is in the paper.

Claude reads the text of a paper rather than pictures of its pages, which costs about half as much; only pages
where a figure or table matters are sent as pictures. For a source over 40 pages, the app first picks the pages
that fit the claims (about 25, and up to 15 more for claims still open). The result says which pages were read,
and you can choose others on the Sources page.

## Cost

The checks run through the `claude` command on your own subscription, so there is no extra bill. As a guide, a
master's thesis with about 200 citations and 80 papers took about 150 Claude Opus requests, worth about 32 USD at
API prices. On a Pro plan that spans several 5-hour usage windows; the app waits for each reset and continues.
Finished papers are saved, so nothing is checked twice.

## What is sent where

- **To Claude** (through Claude Code): the sentences being checked, the text around them, and the cited papers.
- **To doi.org, Crossref and OpenAlex:** titles, authors, years and DOIs of the references (the printed reference
  entry if it has no title). The thesis text is never sent there.
- **Download free copies** asks OpenAlex where a free copy of each missing paper is, sending only its DOI, and
  downloads it from arXiv or the site OpenAlex lists.
- **Everything else stays on your computer** in the `projects` folder: the thesis, the papers, the results, your
  decisions (`data/decisions.json`, with every change logged in `data/decisions_log.jsonl`) and the chats.

## Similar tools

- [scite](https://scite.ai) Reference Check shows how *other* papers cite your references (supporting,
  contrasting, retracted), not whether a paper backs *your* sentence.
- [citefact](https://github.com/hearthresearch/citefact) checks claims against the full text of the sources in a
  Zotero library, with an API key, for Markdown manuscripts with author-year citations.
- [SemanticCite](https://github.com/sebhaan/semanticcite) is a research project that classifies citations as
  supported, partially supported, unsupported or uncertain.
- [sourceror](https://pypi.org/project/sourceror/) and similar tools check that references exist and their details
  are right, not what the paper says.

DoesItSay starts from the thesis PDF, files your downloaded papers, shows each verdict next to the highlighted
passage, and turns your decisions into a list of fixes that carries over to the next version of the thesis.
