from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib.request
import urllib.error
import time
from pathlib import Path
from dotenv import load_dotenv

from adapters.local_image_loader import LocalImageLoader
from scripts.vllm_llm_analyzer import VLLMLLMAnalyzer, VLLMConfig
from adapters.mock_llm_analyzer import MockLLMAnalyzer
from adapters.sqlite_case_query_repository import SqliteCaseQueryRepository
from adapters.sqlite_case_repository import SqliteCaseRepository
from adapters.sqlite_decision_repository import SqliteDecisionRepository
from adapters.sqlite_transaction_repository import SqliteTransactionRepository
from application.agent import RetailTheftAgent
from application.state import AgentState
from scripts.seed_database import SeedConfig, seed_database


def _check_vLLM_response_ok(url: str, timeout_seconds: float) -> None:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        if resp.status != 200:
            raise RuntimeError(f"vLLM endpoint responded with status {resp.status}: {url}")


def _check_vllm_available(base_url: str, timeout_seconds: float = 5.0) -> None:
    """Raise RuntimeError if vLLM OpenAI-compatible server is not reachable."""
    # Try /models first
    url_models = f"{base_url.rstrip('/')}/models"
    try:
        _check_vLLM_response_ok(url_models, timeout_seconds)
        return
    except Exception as e:
        # Treat any connection-related exception as not reachable yet.
        raise RuntimeError(
            f"vLLM is not reachable at {url_models}. Ensure the server is running and accessible. Error: {e}"
        ) from e
    except RuntimeError:
        # Fallback: try the root (some deployments proxy differently)
        url_root = base_url.rstrip('/')
        try:
            _check_vLLM_response_ok(url_root, timeout_seconds)
        except Exception as e:
            raise RuntimeError(
                f"vLLM base URL not reachable at {url_root}. Check port and path. Error: {e}"
            ) from e


def _wait_for_vllm(base_url: str, timeout_seconds: float = 5.0, attempts: int = 20, delay_seconds: float = 1.5) -> None:
    """Retry until vLLM API is reachable or raise after attempts.

    This helps when the server is starting up and the connection is
    temporarily closed during model loading.
    """
    last_err: RuntimeError | None = None
    for _ in range(attempts):
        try:
            _check_vllm_available(base_url, timeout_seconds=timeout_seconds)
            return
        except RuntimeError as e:
            last_err = e
            time.sleep(delay_seconds)
    if last_err is not None:
        raise last_err


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("investigator_agent")

    root = Path(__file__).resolve().parent
    # Load environment variables from root .env (if present)
    try:
        load_dotenv(dotenv_path=root / ".env", override=False)
    except Exception:
        # Non-fatal: continue with process env vars
        pass
    db_path = root / "data" / "fake_db.sqlite"
    images_dir = root / "images"

    # Local fake infrastructure initialization.
    # Future replacement:
    # - SQLite -> PostgreSQL (new adapters behind the same ports)
    # - Local images -> S3 (new ImageLoader adapter)
    # IMPORTANT: Do not wipe decisions on every run by default.
    # Use `INVESTIGATOR_RESET_DB=1` when you explicitly want a clean reseed.
    reset_db = os.environ.get("INVESTIGATOR_RESET_DB", "0").strip().lower() in {"1", "true", "yes"}
    seed_database(SeedConfig(db_path=db_path, images_dir=images_dir, reset_db=reset_db))

    case_repository = SqliteCaseRepository(str(db_path))
    case_query_repository = SqliteCaseQueryRepository(str(db_path))
    transaction_repository = SqliteTransactionRepository(str(db_path))
    decision_repository = SqliteDecisionRepository(str(db_path))

    # Image analysis (local description). Future replacement: S3 + actual vision.
    image_loader_mode = os.environ.get("INVESTIGATOR_IMAGE_LOADER", "local").lower()
    image_loader = LocalImageLoader(base_dir=root)

    analyzer_mode = os.environ.get("INVESTIGATOR_ANALYZER", "vllm").lower()
    if analyzer_mode == "vllm":
        llm_analyzer = VLLMLLMAnalyzer(
            config=VLLMConfig(
                base_url=os.environ.get("INVESTIGATOR_VLLM_BASE_URL", "http://localhost:8000/v1"),
                api_key=os.environ.get("INVESTIGATOR_VLLM_API_KEY", "token"),
                model=os.environ.get("INVESTIGATOR_VLLM_MODEL", "Qwen/Qwen3-VL-4B-Instruct"),
            )
        )
    else:
        llm_analyzer = MockLLMAnalyzer()

    # Mock analyzer note
    if analyzer_mode == "mock":
        logger.warning(
            "Mock analyzer is active (INVESTIGATOR_ANALYZER=%r). This is fast and does NOT call an LLM.",
            analyzer_mode,
        )

    processing_mode = os.environ.get("INVESTIGATOR_PROCESSING_MODE", "sequential").lower()
    if processing_mode not in {"sequential", "parallel"}:
        raise ValueError(f"Invalid INVESTIGATOR_PROCESSING_MODE: {processing_mode}. Must be 'sequential' or 'parallel'.")

    logger.info(
        "startup_config="
        + str(
            {
                "reset_db": reset_db,
                "image_loader_mode": image_loader_mode,
                "analyzer_mode": analyzer_mode,
                "processing_mode": processing_mode,
            }
        )
    )

    agent = RetailTheftAgent(
        case_repository=case_repository,
        transaction_repository=transaction_repository,
        image_loader=image_loader,
        llm_analyzer=llm_analyzer,
        decision_repository=decision_repository,
    )

    graph = agent.build()

    case_ids = [c.id for c in case_query_repository.list_recent(limit=100)]
    case_ids = sorted(set(case_ids))

    failures: list[tuple[str, str]] = []

    def process_case(case_id: str) -> tuple[str, str] | None:
        """Process a single case and return failure info if any."""
        initial_state: AgentState = {"case_id": case_id}

        try:
            final_state = graph.invoke(
                initial_state,
                config={
                    "tags": ["retail-theft", "local"],
                    "metadata": {"case_id": case_id},
                },
            )
        except Exception as e:
            return (case_id, str(e))

        result = final_state["analysis_result"]
        print("--- FINAL DECISION ---")
        print(f"case_id: {case_id}")
        print(f"decision: {result.decision.value}")
        print(f"confidence: {result.confidence}")
        print(f"reasoning: {result.reasoning}")
        return None

    # Preflight: ensure vLLM server is reachable when selected
    if analyzer_mode == "vllm":
        base_url = os.environ.get("INVESTIGATOR_VLLM_BASE_URL", "http://localhost:8000/v1")
        # Allow configurable preflight wait via env overrides
        try:
            timeout_seconds = float(os.environ.get("INVESTIGATOR_VLLM_WAIT_TIMEOUT_SECONDS", "5.0"))
        except ValueError:
            timeout_seconds = 5.0
        try:
            attempts = int(os.environ.get("INVESTIGATOR_VLLM_WAIT_ATTEMPTS", "60"))
        except ValueError:
            attempts = 60
        try:
            delay_seconds = float(os.environ.get("INVESTIGATOR_VLLM_WAIT_DELAY_SECONDS", "2.0"))
        except ValueError:
            delay_seconds = 2.0

        try:
            _wait_for_vllm(base_url, timeout_seconds=timeout_seconds, attempts=attempts, delay_seconds=delay_seconds)
        except RuntimeError as e:
            logger.error(str(e))
            logger.error("Tip: Start vLLM OpenAI server and verify %s/models returns 200.", base_url.rstrip('/'))
            logger.error("Example: python -m vllm.entrypoints.openai.api_server --port 8001 --model Qwen/Qwen3-VL-4B-Instruct")
            logger.error("Then set INVESTIGATOR_VLLM_BASE_URL=http://localhost:8001/v1")
            logger.error("If the server is still loading the model, increase preflight wait via INVESTIGATOR_VLLM_WAIT_ATTEMPTS/DELAY/ TIMEOUT and check container logs.")
            return

    if processing_mode == "parallel":
        # Determine safe concurrency level
        env_max_workers = os.environ.get("INVESTIGATOR_MAX_WORKERS")
        if env_max_workers:
            try:
                max_workers = max(1, int(env_max_workers))
            except ValueError:
                max_workers = 1
        else:
            # Default concurrency for vLLM/mock
            max_workers = min(len(case_ids), 4)

        logger.info(f"Using parallel processing with max_workers={max_workers}")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_case = {executor.submit(process_case, case_id): case_id for case_id in case_ids}
            for future in as_completed(future_to_case):
                failure = future.result()
                if failure:
                    failures.append(failure)
    else:
        # Sequential processing (original behavior)
        for case_id in case_ids:
            failure = process_case(case_id)
            if failure:
                failures.append(failure)

    if failures:
        logger.error("One or more cases failed during processing (%d).", len(failures))
        for case_id, error in failures:
            logger.error("case_id=%s error=%s", case_id, error)


if __name__ == "__main__":
    main()
