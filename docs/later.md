# Agreed, not built yet

Built on 2026-12-12: upload, sources, analysis, books. Built on 2026-12-13: final report, new thesis version,
chat about one citation, web pages as sources, sources you cannot get, filters, resizable panels, rename and remove.

Next, as agreed: finding better sources for the citations marked "Use a different source" is a task for a later
session, when correcting the whole thesis.

Later, if needed: text recognition (OCR) for scans, compiling LaTeX, the browser extension, the public website.

## Roadmap after publishing (2026-12-13)

Published at https://github.com/sahan-dabarera/does-it-say. `main` stays the local app.

1. **Pluggable engine:** Claude Code (today), Codex, and the Claude API with your own key. This brings Codex
   support and a local API-key mode, and is the part a hosted version needs anyway.
2. **macOS and Linux:** a start script, moving to the Trash instead of the Recycle Bin, and skipping the
   Explorer check; then test on both.
3. **Zotero collection as the source of papers:** instead of copying PDFs in, point the app at one Zotero
   collection. Zotero already knows each item's title, authors, DOI and attached PDF, so most references can
   be matched by DOI or title without guessing, and the PDF is read where Zotero keeps it (no copy). Two ways
   in: the local Zotero API while Zotero is open (Zotero 7, read-only, no key needed), or Zotero's web API with a
   key. Unmatched references would still be filed by hand as today.
4. **Website:** start with a static demo (a sample thesis already checked) and a link to clone the repository.
   A hosted version with your own API key only if people ask for it: it would hold unpublished theses, keys and
   copyrighted papers, and long checks do not fit free hosting.
