# PLSI: personal longevity research, private to this machine

A local take on the "Personal Longevity Superintelligence" idea (Insilico's LongevityGrok). That project runs on a
cloud chatbot and can share data with its makers. This one keeps everything on your own machine: your blood work, your
tracker data, the model, and the research library it draws on. Nothing is sent anywhere.

- App: `http://127.0.0.1:8097/` on the machine itself, or through `tailscale serve --bg --https=8456 http://127.0.0.1:8097` from your own devices
- Code: `~/plsi/plsi/`   Data: `~/plsi/data/` (the vault is `vault.sqlite`)

![Overview screen, showing a synthetic demo person](docs/overview-demo.png)

*The screenshot shows made-up demo data (`python3 -m plsi.cli demo`), not a real person.*

## Setup

`pip install -r requirements.txt`, install `poppler-utils` (for `pdftotext`) and, for the wording and research features, a local model through [Ollama](https://ollama.com) (`ollama pull qwen2.5:7b`). Then `python3 -m plsi.server` and open http://127.0.0.1:8097/. Service files are in `deploy/`.

## The rule it is built on

**Code computes every verdict. The model only words them.** Trends, the aging clock, experiment results and
patterns are arithmetic in `stats.py`, `clocks.py` and `analyze.py`, covered by tests. The local language model
writes the plain-words note, answers questions and plays Proposer and Skeptic over library passages, and any number
it writes that is not in the computed findings gets the text dropped or flagged (`llm.check_numbers`).

## What it does

| Part | What it is |
|---|---|
| **Vault** | One SQLite file: blood values (one name and unit per marker), daily tracker values, experiments, projections. |
| **Importers** | Lab PDFs (Quest/Labcorp-style text reports), lab CSVs (long, wide, or sideways), Apple Health `export.zip`, daily CSVs from Oura/Whoop/Garmin/Fitbit, and Forkcast (read-only). Odd units and impossible values are held for review, not used. |
| **Biological age** | PhenoAge (Levine 2018) from nine routine markers, at every draw that has them, with a sensitivity table. |
| **Trends** | Per marker: straight-line trend with a 95% interval; "improving"/"worsening" only when the interval excludes zero. |
| **Body** | Weekly averages for each tracker measure; last 30 days against the 90 before, adjusted for day-to-day correlation. |
| **Daily order** | Move, sunlight, sleep and "eat a little less" (against the CALERIE trial's ~12%) over the last 30 days. |
| **Experiments** | Register what you expect first; PLSI compares before and after and says supported / inconclusive / went the other way. |
| **Patterns** | "Yesterday's habit, today's reading" links, shown only if they hold in a held-back 40% of the data after false-discovery correction. |
| **Projections** | Before each draw it writes down what it expects; when the draw arrives the guess is scored, and the hit rate is shown. |
| **Research (autoresearch)** | Nightly: picks the topics your numbers raise, pulls peer-reviewed abstracts from PubMed (cached locally; optionally add your own SQLite index via `PLSI_LIBRARY`), and writes a balanced summary to `data/research/<profile>/`. |
| **Brief** | A dated plain-words summary in `data/briefs/<profile>/`. |

## Using it

- **Add data:** the Data tab (drag files in), or drop files in `data/inbox/<profile>/` and they are imported at night.
- **Command line:** `cd ~/plsi && python3 -m plsi.cli <command> --profile Me`
  - `ingest [files]`, `forkcast`, `status`, `brief`, `research`, `nightly`, `demo`
  - `profile --dob 1980-06-15 --sex M --maintenance 2200`
  - `experiment --name "Morning Walk" --metric hrv --direction up --start 2026-01-01 --hypothesis "30m morning walk improves HRV"`
- **Tests:** `python3 tests/test_all.py` (18 tests on synthetic data: every imported value is checked against what
  was written, the clock against the published equation, and the statistics against planted effects and pure noise).
- **Services:** `systemctl --user status plsi plsi-nightly.timer` (nightly run at 03:30).

## Honest limits

- **PhenoAge is a population estimate.** One draw can swing a year or two. Read the trend.
- **One person is not a trial.** No blinding, no control; an experiment result is a lead, not proof.
- **The before/after test** calls pure noise a "real change" about 5 to 8% of the time (measured in the tests).
- **The local model is small** (`qwen2.5:7b` by default; set `PLSI_MODEL`/`PLSI_LLM_URL` in the service for a bigger
  one). It words findings and argues over passages; it does not decide anything.
- **Lab PDFs vary.** Scanned (image) PDFs are not read. Anything not recognised is listed so you can see what was skipped.
- **Reference ranges** are typical adult lab ranges for orientation, not your lab's own.
- **Not medical advice.** It does not diagnose or tell you to take or stop anything.
