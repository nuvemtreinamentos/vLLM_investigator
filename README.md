# InvestigatorAgent (Local Retail Theft Agent)

## Run

```powershell
cd C:\nuvem\vLLM_investigator
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```
### vLLM on Windows (Docker recommended)

If the local vLLM server fails due to `uvloop` on Windows, run via Docker. Prefer the provided script which uses `.env` and sets a larger context window suitable for vision prompts.

#### Start vLLM with the script (recommended)

```powershell
# GPU image (replace with your local CUDA image if needed)
./scripts/start_vllm_gpu.ps1 -Image vllm/vllm-openai:latest -Port 8001

# Or using your custom CUDA 12.6 build
./scripts/start_vllm_gpu.ps1 -Image local/vllm-openai:cu126 -Port 8001
```

This starts vLLM with:
- `--model Qwen/Qwen3-VL-4B-Instruct`
- `--max-model-len 4096`
- `--gpu-memory-utilization 0.90`
- `--max-num-seqs 1`
- `--dtype float16`
- `.env` passed via `--env-file .env` (e.g., `HUGGING_FACE_HUB_TOKEN`)

- Manual CPU-only (slower):
```powershell
docker pull vllm/vllm-openai:latest
docker run -it --rm -e VLLM_DEVICE=cpu -p 8001:8001 `
	vllm/vllm-openai:latest `
	--device cpu `
	--port 8001 `
	--model Qwen/Qwen3-VL-4B-Instruct `
	--max-model-len 1024
```

- Manual GPU (NVIDIA + WSL2):
```powershell
docker run --gpus all -it --rm -p 8001:8001 `
	vllm/vllm-openai:latest `
	--port 8001 `
	--model Qwen/Qwen3-VL-4B-Instruct `
	--dtype float16 `
	--gpu-memory-utilization 0.90 `
	--max-model-len 4096 `
	--max-num-seqs 1
```

Health check:
```powershell
Invoke-WebRequest -Uri http://localhost:8001/v1/models | Select-Object -ExpandProperty StatusCode
```

Then run the app (defaults to `http://localhost:8001/v1` in `.env`):
```powershell
python main.py
```

If running CPU-only with Qwen/Qwen3-VL-4B-Instruct, you may disable vision to reduce load (CPU inference will be slow). Set values in `.env`:

- INVESTIGATOR_VLLM_MODEL=Qwen/Qwen3-VL-4B-Instruct
- INVESTIGATOR_ENABLE_VISION=0

Then run:

```powershell
python main.py
```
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

### vLLM configuration

Set via `.env` only (preferred and supported):

- `INVESTIGATOR_ANALYZER=vllm`
- `INVESTIGATOR_VLLM_BASE_URL=http://localhost:8001/v1`
- `INVESTIGATOR_VLLM_MODEL=Qwen/Qwen3-VL-4B-Instruct`

Additional prompt/context budgets (keep in sync with server):

- `INVESTIGATOR_SERVER_MAX_MODEL_LEN=4096` (total server window)
- `INVESTIGATOR_IMAGE_TOKEN_BUDGET=1200` (approx. reservation when vision enabled)
- `INVESTIGATOR_PROMPT_MARGIN_TOKENS=128` (safety margin)
- `INVESTIGATOR_MAX_OUTPUT_TOKENS=512` (completion length)

Example `.env` entries:

- INVESTIGATOR_ANALYZER=vllm
- INVESTIGATOR_VLLM_BASE_URL=http://localhost:8001/v1
- INVESTIGATOR_VLLM_MODEL=Qwen/Qwen3-VL-4B-Instruct
- INVESTIGATOR_SERVER_MAX_MODEL_LEN=4096
- INVESTIGATOR_IMAGE_TOKEN_BUDGET=1200
- INVESTIGATOR_PROMPT_MARGIN_TOKENS=128
- INVESTIGATOR_MAX_OUTPUT_TOKENS=512

Then run:

```powershell
python main.py
```

Use the deterministic mock analyzer (no LLM calls):

In `.env`:

- INVESTIGATOR_ANALYZER=mock

Then run:

```powershell
python main.py
```

To avoid any external vision calls, use the local image loader by setting in `.env`:

- INVESTIGATOR_IMAGE_LOADER=local

Then run:

```powershell
python main.py
```

### Parallel processing

Set processing mode via `.env`:

- `INVESTIGATOR_PROCESSING_MODE=parallel` to enable concurrency
- `INVESTIGATOR_MAX_WORKERS` controls thread count (default up to 4 for vLLM/mock)

To run cases in parallel, in `.env`:

- INVESTIGATOR_PROCESSING_MODE=parallel

Then run:

```powershell
python main.py
```

Environment configuration is controlled via `.env`. Update values there and re-run.

If you want `main.py` to wipe and re-seed the DB on startup, set in `.env`:

- INVESTIGATOR_RESET_DB=1

## What it does

- Seeds a local SQLite DB at `data/fake_db.sqlite` from `scripts/seeddb.json`
- Loads a case + local image path + transactions
- Runs vLLM (or deterministic mock analyzer)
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
