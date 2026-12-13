# Roadmap

The goal: a tool any student can install, use with the AI subscription they already have, and trust enough to
recommend. Ranked by what most stops people from using or recommending it today. Effort: **S** under an hour,
**M** about a day, **L** several days. Ideas and pull requests are welcome.

## Now

| What | Why | Effort |
|---|---|---|
| Estimate before Analyse | Say how many papers and roughly how many usage windows a run takes before it starts | S |
| Short GIF of the review flow | Shows what the app does in five seconds | S |

## Next: who can use it

| What | Why | Effort |
|---|---|---|
| Download open-access papers automatically | arXiv and many journals are free; only paywalled papers should need you | S–M |
| **Any AI subscription, not only Claude** | One engine interface with Claude Code, Codex and Gemini CLI, plus your own API key. The verdicts must stay checked against the paper whichever model answers | M–L |
| Author-year citations without links (APA, Harvard) | Today these need clickable links in the PDF; most students outside engineering use them | M–L |
| macOS and Linux | A start script, the Trash instead of the Recycle Bin, and tests on all three systems | M |
| Easier install | One command or a download, instead of Python, a venv and pip | M |

## Then: easy to recommend

| What | Why | Effort |
|---|---|---|
| Zotero collections | Point the app at a collection instead of copying PDFs in | M |
| Measured accuracy | Publish how many planted errors are caught and how often true claims are flagged, per model | M |
| First-run guidance | A short "what next" on each page, and the example thesis one click away | S |
| Word theses | Read citations that Zotero, Mendeley or EndNote put in a `.docx` | M |

## Later

- Text recognition (OCR) for scanned papers (M)
- Suggest better sources for citations marked "use a different source" (L)
- A static demo website with the example thesis (M)
- A hosted version with your own API key, only if people ask for it: it would have to store unpublished theses,
  keys and papers safely (L)

Design notes for two larger ideas: [a browser extension that collects papers](browser-extension.md) and
[a public website](public-website.md).
