# Future idea: public website with bring-your-own API key

Status: postponed (decided 2026-12-12). The local web app comes first, to find out
whether the workflow is actually usable.

## Goal

A public website where anyone can upload a thesis and its sources, enter their own
Claude API key, and run the same check: Upload, Sources, Analyse, Review.

## What has to change from the local app

- **Engine:** `refcheck/engine.py` calls `claude -p` on the owner's subscription. That is
  for personal use only and cannot serve visitors. Add a second engine that calls the
  Claude API with the visitor's key. Prompts and quote checking stay the same.
- **API keys:** decide between keeping the key only for the running job and storing it
  encrypted. Never write it to logs, run files or error messages.
- **Cost:** show an estimate before the run, and let the visitor set a spending limit.
- **Accounts and storage:** one private area per user, with delete and automatic expiry.
  Today there is one folder per thesis and no users.
- **Jobs:** a queue with limits per user, which survives a server restart.
- **LaTeX:** compiling a stranger's files can run commands or read server files. Compile
  in an isolated container without network access, or accept only PDF plus .bib.
- **Uploads:** size and page limits, file type checks, safe ZIP extraction.
- **Server security:** the local server has no login and accepts localhost only. A public
  one needs login, HTTPS and rate limits.

## Open questions

- Copyright: users would upload papers they may not be allowed to share. Keep them private
  to the user, never shared between users, and get advice before launch.
- Privacy: unpublished theses are sensitive. Needs a privacy policy, a hosting region and
  a retention period (GDPR if there are users in the EU).
- Free or paid, and who pays for hosting?

## Keep in mind while building the local app

- Keep all model calls behind `refcheck/engine.py`.
- Keep all file access behind the `Project` class.
- Treat uploads as untrusted even locally.
