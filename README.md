# Fat Loss Tracker

A weight and calorie tracker for macOS based on the method from Layne Norton and Peter Baker's
book "Fat Loss Forever". It works in **4-week cycles**: weight and calories every day, a weekly
average with achievements and a "what to do next" verdict every week, and a month summary with
a forecast at the end of the cycle.

All data stays on your Mac. No internet connection and no accounts are needed.

<p align="center"><img src="assets/icon.png" width="128" alt="Fat Loss Tracker icon"></p>

## Features

- **28-day cycle** made of two kinds of weeks — "deficit" and "maintenance" (diet break).
  One-click presets: 3 + 1, 4 deficit weeks, 2 + 1 + 1, maintenance.
- **Daily table**: weight, body fat %, calories, protein/fat/carbs, Garmin expenditure, steps, note.
  Days are highlighted against the calorie and protein targets.
- **Weekly averages** instead of single weigh-ins, so daily swings of 1–2% do not mislead you.
- **Weekly achievements** (5 badges): Weigh-ins, Logging, Calories, Protein, Pace — plus 5 badges per cycle.
- **Weekly verdict** following the book's rules: on plan, first-week water, too fast,
  one slow week — hold the plan, "this is not a plateau, it is adherence", plateau — here are the new calories.
- **Week budget**: how many calories per day are left to hit the weekly target.
- **Chart**: daily weight, weekly averages, the plan line and the trend with its projection.
- **Forecast**: weight at the end of the cycle, actual maintenance calories from your own data,
  and the date you reach your goal weight at the planned and at the actual rate.
- **History** for 6 months, a year or all time; a **calculator** for maintenance, deficit and macros.
- **Built-in explanations**: a "?" next to every term and field, hints on table headers and badges,
  and a glossary in Settings — no prior knowledge of the method is needed.
- **Backup** to a single file and restore on another Mac.

## Installation

1. Open `FatLossTracker-<version>.dmg` and drag the app into Applications.
2. Launch it. On first run enter your sex, birth year, height and activity level —
   the app suggests maintenance calories and creates your first cycle.

Requires macOS 11 or later; the build is universal (Apple Silicon and Intel).

### The macOS warning on first launch

The app is not signed with an Apple Developer ID certificate, so on someone else's Mac
macOS shows a one-time warning about an unverified developer:

- click "Done", open System Settings → Privacy & Security and click **"Open Anyway"**
  next to Fat Loss Tracker at the bottom;
- on macOS 14 and earlier: right-click the app → "Open" → "Open";
- or with one command: `xattr -dr com.apple.quarantine "/Applications/Fat Loss Tracker.app"`.

The same instructions are inside the disk image (`How to open.txt`). Removing the warning
altogether requires Developer ID signing and notarization — see "Building".

## How to use it

1. **Every morning** — your weight (after the bathroom, before eating). **Every evening** — calories and protein.
   Decimal comma and point both work; Enter and the ↑↓ arrows move between rows.
2. **Once a week** look at the week card: the average, the change from the previous week,
   the badges and the verdict. One slow week is not a reason to change the plan.
3. **At the end of the cycle** — the month summary: was the plan met, what your actual maintenance turned out to be.
   "New cycle" pre-fills it together with the last week's average weight.

What counts as a completed week:

| Badge | Condition |
|---|---|
| Weigh-ins | at least 6 weigh-ins |
| Logging | at least 6 days with calories logged |
| Calories | average no higher than target + 5% (on maintenance: within the ±5% band) |
| Protein | average at least 95% of target |
| Pace | at least 50% of the weekly goal (on maintenance: weight within ±0.5%) |

The method and the formulas are described in [docs/REVIEW.md](docs/REVIEW.md).

## Data and backups

- Data folder: `~/Library/Application Support/Fat Loss Tracker`
  (Settings → "Show data folder"): `log.csv` is the daily log (opens in Numbers and Excel),
  `settings.json` holds the profile and cycles, `backups/` keeps daily copies of the log for 14 days.
- Settings → "Save backup" writes a single `.json` file with everything;
  "Restore from backup…" brings it back on another Mac.
- Deleting or updating the app does not touch the data.

## Development

The calculation core and the server use only the Python 3.10+ standard library.

```bash
python3 app.py                               # run in the browser, http://127.0.0.1:8765
python3 -m unittest discover -s tests        # formula tests (numeric examples from the book)
FLT_DATA_DIR=/tmp/flt-demo python3 app.py    # a separate data folder for experiments
```

Or double-click `Run Tracker.command`.

| Path | What it is |
|---|---|
| `flt/core.py` | all formulas and the cycle logic, no I/O |
| `flt/store.py` | storage: CSV log, JSON settings, backups |
| `app.py` | local HTTP server (127.0.0.1 only) and the API |
| `static/index.html` | the single-file interface: table, SVG charts, dialogs |
| `desktop.py` | the app window (system WebKit via pywebview) |
| `packaging/` | building the `.app` and the `.dmg` |
| `tools/import_numbers.py` | one-off import of history from a Numbers spreadsheet |
| `tools/make_icon.py` | icon generator |
| `tests/` | core tests |

### Building

```bash
packaging/build.sh
```

The script creates an environment with PyInstaller and pywebview outside the project
(`~/Library/Caches/FatLossTracker-build`), runs the tests, builds a universal app,
signs it, runs a self-test of the built binary and puts the disk image into `dist/`.

Distributing without Gatekeeper warnings requires a paid Apple Developer account:

```bash
FLT_SIGN_ID="Developer ID Application: Name (TEAMID)" packaging/build.sh
xcrun notarytool submit dist/FatLossTracker-<version>.dmg --keychain-profile <profile> --wait
xcrun stapler staple dist/FatLossTracker-<version>.dmg
```

The version is set in `flt/__init__.py`.

### Importing from Numbers

```bash
python3 -m venv .venv && .venv/bin/pip install numbers-parser
.venv/bin/python tools/import_numbers.py "/path/to/WeightLossTable.numbers" --dry-run
```

The importer expects one particular spreadsheet layout (cycle sheets with a parameters table
and a daily table, Russian column headers); the Numbers file is only read.

## Disclaimer

The tracker is a logging tool, not medical advice. With a medical condition, pregnancy or an
eating disorder, discuss your diet plan with a doctor. "Fat Loss Forever" belongs to its authors;
this project uses only the formulas and calculation rules, and contains no text from the book.

## License

The code is released under the [MIT License](LICENSE).
