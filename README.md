# InvestigatorAgent (Local Retail Theft Agent)

## Run

```powershell
cd C:\nuvem\vLLM_investigator
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# (one-time) ollama pull qwen3-vl:4b
# ensure Ollama is running on http://localhost:11434
python main.py
```

## Review page

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn review_app:app --reload
```

Open: http://127.0.0.1:8000/cases (legacy HTML) or http://localhost:3000 (React app)

To run the React frontend:

```powershell
cd frontend
npm start
```

Ensure the backend is running on port 8000 for the React app to fetch data.

To run without Ollama (use deterministic mock analyzer):

```powershell
$env:INVESTIGATOR_ANALYZER = "ollama"
.\.venv\Scripts\python main.py
```

To run without Ollama *at all* (no vision calls), also switch to the local image loader:

```powershell
$env:INVESTIGATOR_ANALYZER = "ollama"
$env:INVESTIGATOR_IMAGE_LOADER = "ollama"
.\.venv\Scripts\python main.py
```

To run **Ollama for the reasoning step** (LLM) but avoid Ollama vision calls, use:

```powershell
$env:INVESTIGATOR_ANALYZER = "ollama"
$env:INVESTIGATOR_IMAGE_LOADER = "local"
.\.venv\Scripts\python main.py
```

To run cases in **parallel** instead of sequentially, use:

```powershell
$env:INVESTIGATOR_PROCESSING_MODE = "parallel"
.\.venv\Scripts\python main.py
```

This will process up to 4 cases concurrently using threads. Default is "sequential".

If you previously set env vars and want to go back to defaults in the current PowerShell session:

```powershell
Remove-Item Env:INVESTIGATOR_ANALYZER -ErrorAction SilentlyContinue
Remove-Item Env:INVESTIGATOR_IMAGE_LOADER -ErrorAction SilentlyContinue
Remove-Item Env:INVESTIGATOR_RESET_DB -ErrorAction SilentlyContinue
Remove-Item Env:INVESTIGATOR_PROCESSING_MODE -ErrorAction SilentlyContinue
```

If you want `main.py` to wipe and re-seed the DB on startup, set:

```powershell
$env:INVESTIGATOR_RESET_DB = "1"
```

## What it does

- Seeds a local SQLite DB at `data/fake_db.sqlite` from `scripts/seeddb.json`
- Loads a case + local image path + transactions
- Runs a deterministic mock analyzer
- Persists a decision into the `decisions` table

The `decisions` table also stores review artifacts (nullable): `prompt`, `raw_model_output`, `image_description`, `transactions_json`, `model`.

## Quick DB check

```powershell
.\.venv\Scripts\python -c "import sqlite3; conn=sqlite3.connect('data/fake_db.sqlite'); print(conn.execute('select case_id, decision, confidence from decisions order by decided_at desc limit 5').fetchall()); conn.close()"
```

## Images

- The DB stores image paths like `images/case_CASE_001.jpg`.
- Place your image files in the `images/` folder with filenames matching the paths in the database, or update `cases.image_path` in the seed file to match your filenames.

## Seed only

```powershell
.\.venv\Scripts\python scripts\seed_database.py
```

## Seed data format

Edit [scripts/seeddb.json](scripts/seeddb.json). Each case has a `case` identifier and a list of `transactions`.

Supported transaction types:
- `item_scanned` with `item_description`, `price`, `timestamp`
- `order_fulfilled` with `total`, `timestamp`
- `order_cancelled` with `total`, `timestamp` (indicates payment not completed)

Notes:
- `case: "1"` becomes `CASE_001`, `case: "2"` becomes `CASE_002`, etc.
- Timestamps with `Z` are treated as UTC.
- The seeder is tolerant of the relaxed syntax in this repo's seed file (unquoted keys, `key=value`, and `//` comments).

## Reset DB (fresh seed)

The local SQLite DB is `data/fake_db.sqlite`. To get a completely fresh DB, delete it and re-seed.

```powershell
# From repo root
Remove-Item -Force .\data\fake_db.sqlite


.\.venv\Scripts\python scripts\seed_database.py
```

Note: running `.\.venv\Scripts\python main.py` also calls the seeder on startup.
