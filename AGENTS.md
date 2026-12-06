# Working on Fat Loss Tracker

Instructions for AI coding agents. User documentation is in [README.md](README.md); the method,
the formulas and the reasons behind the design are in [docs/REVIEW.md](docs/REVIEW.md).

## What this is

A macOS weight and calorie tracker built around 28-day cycles, following the rules of the book
"Fat Loss Forever". One user, one machine, no network. A local Python HTTP server does the
maths and serves a single HTML page; the packaged app shows that page in a pywebview window.

## Commands

```bash
python3 -m unittest discover -s tests                                   # tests, a few seconds
FLT_DATA_DIR="$(mktemp -d)" python3 app.py --no-open --port 8799        # server on scratch data
FLT_DATA_DIR="$(mktemp -d)" python3 app.py --today 2026-09-15           # pin "today" for a scenario
packaging/build.sh                                                      # .app + .dmg (minutes; only when asked)
```

## Never touch the user's data

The real log lives in `~/Library/Application Support/Fat Loss Tracker` and holds years of
personal health records. Any run of `app.py`, `desktop.py`, `tools/import_numbers.py` or code
that imports `flt.store` writes there unless `FLT_DATA_DIR` is set. Always set it to a temp
folder. Do not read, print, copy or commit real data; `*.numbers`, `data/` and `*.local.md`
are ignored by git on purpose.

## Layout

| Path | Role | Constraint |
|---|---|---|
| `flt/core.py` | every formula, week verdicts, badges, forecasts | pure functions: no I/O; `today` is passed in |
| `flt/store.py` | `log.csv`, `settings.json`, backups | the only module that touches disk; atomic writes |
| `app.py` | HTTP API on 127.0.0.1, input validation | standard library only |
| `static/index.html` | the whole UI: markup, CSS, JS, SVG charts | one file, no build step, no framework, no external URLs |
| `desktop.py`, `packaging/` | native window and the build | the only place third-party packages are allowed |
| `tools/` | one-off scripts (Numbers import, icon) | not shipped in the app |
| `tests/` | `test_core.py`: the book's numeric examples and week logic; `test_store_app.py`: storage and the HTTP API | `unittest`, no dependencies, temp data folder only |

## Rules that are decisions, not accidents

- **Standard library only** for `flt/`, `app.py` and the tests (Python 3.10+). Do not add
  dependencies, a web framework, a database or a JS toolchain.
- **The book is the specification.** A formula, threshold or table in `flt/core.py` must match
  docs/REVIEW.md. Changing one means changing both and adding or updating a test with a
  number worked out by hand. Do not "improve" the method with rules from other sources.
- **The server computes, the page displays.** Numbers shown in the UI come from the API. The
  one exception is the live preview in the cycle dialog, which must use the same formula as
  `cycle_params`.
- **The server validates.** Ranges live in `store.LIMITS` and `app.clean_cycle`; errors are
  raised as `ApiError`/`ValueError` and reach the user as plain English sentences.
- **Local only.** The server binds to 127.0.0.1 and rejects foreign `Host`/`Origin` headers.
  Keep that guard on every new route.
- **Escape on output.** User text (notes, anything from a restored backup) goes through
  `esc()` before `innerHTML`.
- **Every term is explained.** A new field, badge or term in the UI gets an entry in `HELP`
  in `static/index.html` and a `data-help` attribute; glossary-level terms also go into `GLOSSARY`.
- **Stored formats are stable.** `log.csv` columns (`store.COLUMNS`) and the backup JSON
  (`"format": 1`) are read by old and new versions; add fields, do not rename or remove them.
- **English everywhere** in the app, code, comments, docs and commit messages. Numbers use a
  decimal point; input also accepts a decimal comma.

## Making a change

1. Run the tests before and after.
2. For anything visible, start the server on scratch data and look at the page; the tests do
   not cover the UI.
3. A user-visible change bumps `__version__` in `flt/__init__.py` (the only place the version
   is set) and updates README.md if it describes the behaviour.
4. Commit subject: an imperative sentence ending with the version, e.g.
   `Add plain-language help throughout the app (1.2.0)`; details as a short bullet list.
   Commit and build only when the owner asks.

## Code review

Five read-only reviewer agents are defined in `.claude/agents/` (local, not in git):
`review-core`, `review-server`, `review-store`, `review-ui`, `review-tests-docs`. Each covers
one zone and returns a ranked list of findings; their reports are leads to verify, not facts.
