# InvestigatorAgent (Local Retail Theft Agent)

## Run

```powershell
cd C:\Panoptyc\InvestigatorAgent
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\# (one-time) ollama pull qwen3-vl:4b
.\# ensure Ollama is running on http://localhost:11434
.\.venv\Scripts\python main.py
```

## Review page

```powershell
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn review_app:app --reload
```

Open: http://127.0.0.1:8000/cases

To run without Ollama (use deterministic mock analyzer):

```powershell
$env:INVESTIGATOR_ANALYZER = "mock"
.\.venv\Scripts\python main.py
```

## What it does

- Seeds a local SQLite DB at `data/fake_db.sqlite` (first run only)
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
- Either name your files to match those paths, or update `cases.image_path` to your filenames.

## Seed only

```powershell
.\.venv\Scripts\python scripts\seed_database.py
```
