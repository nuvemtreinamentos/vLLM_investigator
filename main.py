from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from adapters.local_image_loader import LocalImageLoader
from adapters.ollama_qwen_vl_image_loader import OllamaQwenVLImageLoader
from adapters.ollama_llm_analyzer import OllamaLLMAnalyzer
from adapters.mock_llm_analyzer import MockLLMAnalyzer
from adapters.sqlite_case_query_repository import SqliteCaseQueryRepository
from adapters.sqlite_case_repository import SqliteCaseRepository
from adapters.sqlite_decision_repository import SqliteDecisionRepository
from adapters.sqlite_transaction_repository import SqliteTransactionRepository
from application.agent import RetailTheftAgent
from application.state import AgentState
from scripts.seed_database import SeedConfig, seed_database


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("investigator_agent")

    root = Path(__file__).resolve().parent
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

    # Image analysis (local): qwen3-vl:4b via Ollama.
    # Future replacement:
    # - Ollama -> vLLM/OpenAI-compatible vision model.
    # - Local images -> S3.
    image_loader_mode = os.environ.get("INVESTIGATOR_IMAGE_LOADER", "ollama").lower()
    if image_loader_mode == "ollama":
        image_loader = OllamaQwenVLImageLoader(base_dir=root)
    # else:
    #     image_loader = LocalImageLoader(base_dir=root)

    analyzer_mode = os.environ.get("INVESTIGATOR_ANALYZER", "ollama").lower()
    if analyzer_mode == "ollama":
        llm_analyzer = OllamaLLMAnalyzer()
    else:
        llm_analyzer = MockLLMAnalyzer()

    # if analyzer_mode != "ollama":
    #     logger.warning(
    #         "Mock analyzer is active (INVESTIGATOR_ANALYZER=%r). "
    #         "This is fast and does NOT call an LLM. "
    #         "To enable Ollama reasoning: set INVESTIGATOR_ANALYZER=ollama (or unset the env var).",
    #         analyzer_mode,
    #     )

    # if image_loader_mode != "ollama":
    #     logger.info(
    #         "Local image loader is active (INVESTIGATOR_IMAGE_LOADER=%r). "
    #         "This avoids Ollama vision calls (recommended for dev).",
    #         image_loader_mode,
    #     )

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

    if processing_mode == "parallel":
        # Process cases in parallel using ThreadPoolExecutor
        max_workers = min(len(case_ids), 4)  # Limit to 4 concurrent workers to avoid overwhelming resources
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


if __name__ == "__main__":
    main()
