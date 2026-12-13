# DoesItSay

**Check that every paper you cite in your thesis actually says what you claim it says.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey.svg)

DoesItSay reads your thesis, finds every citation, and asks Claude whether the cited paper supports the sentence.
The passage Claude relies on is highlighted in the paper itself, so you judge the evidence, not the AI's opinion.
It runs on your own computer with your own Claude subscription.

![The review screen: a thesis sentence flagged as contradicted, next to the passage in the cited paper that contradicts it](docs/images/review.jpg)

<sub>The [example thesis](examples/) checked against DayDreamer (Wu et al., 2022, CC BY 4.0). The highlighted
sentence says the robot used a simulator; the highlighted passage in the paper says it did not.</sub>

## Features

- **Reads your thesis PDF**: references, citations, DOIs, and warnings about the bibliography.
- **Collects your papers**: downloads the free (open-access) ones for you, and files the PDFs you drop in under the
  right reference, whatever their names.
- **Checks every citation**: supported, partly supported, contradicted, or no supporting passage found.
- **Shows the evidence**: your sentence and the paper side by side, with the supporting passage highlighted.
- **Discuss with Claude**: a chat about one citation, with the paper as context, that can propose a fix.
- **A list of fixes**: your decisions become a report in thesis order, exported as PDF or Markdown.
- **New versions**: upload the corrected thesis and your decisions carry over, even when the numbering changes.

## How it works

1. Claude reads each cited paper and returns a verdict with quotes copied from it.
2. DoesItSay looks up every quote in the PDF. A quote that is not in the paper is thrown away.
3. You review each citation next to the highlighted passage and decide: OK or needs fixing.

Nothing is shown as support unless it really is in the paper. More in [How it works](docs/how-it-works.md).

## Requirements

- Windows 10 or 11 (macOS and Linux are untested)
- Python 3.12 or newer
- [Claude Code](https://code.claude.com/docs), signed in to a Claude subscription (other AI subscriptions are
  [planned](docs/roadmap.md))

## Quick start

```powershell
git clone https://github.com/sahan-dabarera/does-it-say.git
cd does-it-say
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Then double-click `start.bat`. The app opens in your browser at http://localhost:8765.

If `py` is not found, use `python -m venv .venv`. On macOS or Linux: `python3 -m venv .venv`,
`.venv/bin/pip install -r requirements.txt`, then `.venv/bin/python -m refcheck serve --open`.

<details>
<summary><b>Or let Claude Code set it up</b></summary>

Open Claude Code in the folder where you want the app and paste:

```text
Set up DoesItSay for me from https://github.com/sahan-dabarera/does-it-say on this computer.
1. Check that git and Python 3.12 or newer are installed. If one is missing, tell me how to
   install it and stop; do not install system software yourself.
2. Clone the repository into a folder called does-it-say here, unless it already exists.
3. Create a virtual environment in does-it-say/.venv and install requirements.txt into it.
4. Run the tests with: .venv/Scripts/python -m pytest -q tests (on macOS or Linux: .venv/bin/python).
   Report the result. A failing test is a reason to stop and show me the output.
5. Check that the `claude` command works (claude --version) and remind me that I must be
   signed in to a Claude subscription for the checks to run.
6. Start the app with: .venv/Scripts/python -m refcheck serve --open, and tell me the address.
   Leave it running.
Do not change any of the app's files, and do not create or edit anything outside the does-it-say folder.
Finally, tell me in a few lines how to start it again next time.
```

</details>

To try it first without your own thesis, use the [example thesis](examples/).

## Usage

1. **Add your thesis** PDF (and `.bib` file, if you have one) on the home page.
2. **Collect the papers** on the Sources page: download the free ones with one click, drop in the rest, or mark
   a paper you cannot get.
3. **Analyse** the papers. If you hit a usage limit, the app waits for the reset and continues.
4. **Review** each citation: `Y` for OK, `N` for needs fixing, `C` to discuss it with Claude.
5. **Export the report** and fix your thesis. Upload the new version to check only what changed.

![Reviewing citations with the keyboard: next passage, needs fixing, next issue](docs/images/review.gif)

See the [user guide](docs/user-guide.md) for every page and keyboard shortcut.

## Limitations

- Author-year citations are read only when they are clickable links in the PDF; numbered `[12]` styles always work.
- Scanned PDFs have no text to match quotes against, so you check those yourself.
- A whole thesis is a large job: expect it to span several usage windows on a Pro plan.
  See [cost](docs/how-it-works.md#cost).
- The verdicts are suggestions. Read the highlighted passage before you decide.

## Privacy

Your thesis, papers and decisions stay in the `projects` folder on your computer, which git ignores. The sentences
being checked and the cited papers are sent to Claude; reference titles and DOIs are looked up on Crossref and
OpenAlex. Details in [what is sent where](docs/how-it-works.md#what-is-sent-where).

## Documentation

- [User guide](docs/user-guide.md)
- [How it works](docs/how-it-works.md), including similar tools
- [Command line and development](docs/command-line.md)
- [Roadmap](docs/roadmap.md): any AI subscription (Codex, Gemini), macOS and Linux, Zotero collections

## Contributing

DoesItSay is maintained in my spare time. Issues and pull requests are welcome, but replies may take a while. Run the tests with `.venv\Scripts\python -m pytest tests`; they never call
Claude.

## License

[MIT](LICENSE)
