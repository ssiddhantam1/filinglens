# 04: One-command Docker Compose

**What to build:** `docker compose up` serves the whole app from a fresh clone, migrating the database on the way.

**Blocked by:** 01

**Status:** resolved

- [x] Starts without a `.env`; Provider keys are needed only to answer and to upload
- [x] Data survives a restart
- [x] Streamed Answers arrive piece by piece through the web server
- [x] Verified on a real Docker install

## Comments

2026-11-26. Built and run with Colima on an arm64 Mac, with and without a `.env`: sample corpus, accounts, restart, SEC data load, a real PDF upload through Docling, and an Answer streamed through the web server (fake Providers for the last two).
