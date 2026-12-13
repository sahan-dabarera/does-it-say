# Browser extension: ideas for later

Status: not started, postponed on 2026-12-12. Until then, papers are added by putting PDFs into a
project's `inbox` folder and choosing **Check new papers**.

## Goal

Make collecting the missing papers fast. The app knows which papers are missing; the extension helps
find each one and saves it into the right project with one click.

## Version 1: one click per paper

1. **Connected to the app.** The extension reads the missing list straight from the local app, so both always
   show the same to-do list. No copy and paste; a "Copy list" button already exists in `sources.html` as a backup.
2. **Missing list in the popup.** Title, authors, year and DOI, searchable by each.
3. **Open the next 5.** Opens a small, adjustable batch of tabs. With a DOI it opens `https://doi.org/...`,
   which leads straight to the paper. Without one it opens a Google search for the title.
4. **Save this PDF.** A button or shortcut on an open PDF. The extension fetches it again with the browser's own
   session, so access through the university network or login keeps working, and sends it to the app.
5. **Automatic filing.** The app identifies, renames and files it, then the item is struck off the list:
   "Saved as [23] Samson 1995, 41 of 66 collected".
6. **Ask when unsure.** If the match is not certain, show the likely references and let the user pick. Never guess.
7. **Fallback.** Some sites use one-time links or embedded viewers that cannot be fetched again. Then the user
   downloads normally and puts the file into `inbox`.

## Version 2: less clicking

- **Search box picker.** On any open website, the user points at its search box once. The extension remembers it
  for that site, then searches for the missing papers there and downloads what it finds.
- **Always started by the user**, because papers can be anywhere and access depends on the network.
- **One paper at a time, with pauses.** Publishers can block a whole university network for bulk downloading.
- **Stop and hand over** when a site shows a login or a CAPTCHA.
- **Search by** DOI first, then title, then title with first author.
- **Full list.** Work through all missing papers and report at the end which were not found.

## Technical notes

- Chrome extensions cannot write to any folder they like, so PDFs go to the local app, which saves them.
- What already exists in the app: `library.scan` (identify, rename, file), `library.identify` (strict matching with
  likely candidates), `data/scan.json` (missing list), and the local server in `refcheck/server.py`.
- What the server still needs:
  - an endpoint for the missing list,
  - an endpoint that receives a PDF, saves it to `inbox` and returns the filing result,
  - an endpoint for "this PDF is reference N" (same as the `assign` command),
  - permission for the extension's own origin. The server currently refuses every origin except localhost;
    allow only this extension's ID, not all extensions.
- Check that the received file really is a PDF (`%PDF` at the start) and limit its size. Login pages are often
  saved as `.pdf`.
- Manifest V3 needs `activeTab`, `storage` and access to `http://localhost:8765`. Fetching PDFs from publisher sites
  needs host access; ask for it per site when it is first used instead of for all sites at install.

## Open questions

- Chrome only, or Edge and Firefox too?
- Should supplementary material be stored next to the paper?
- If both a preprint and the published version are found, keep both or replace?
