from __future__ import annotations

import json
import logging
import time

from langgraph.graph import END, START, StateGraph

from application.state import AgentState
from domain.entities import Case, Transaction
from domain.schemas import AnalysisResult
from ports.case_repository import CaseRepository
from ports.decision_repository import DecisionRepository
from ports.image_loader import ImageLoader
from ports.llm_analyzer import LLMAnalyzer
from ports.transaction_repository import TransactionRepository


def build_graph(
    *,
    case_repository: CaseRepository,
    transaction_repository: TransactionRepository,
    image_loader: ImageLoader,
    llm_analyzer: LLMAnalyzer,
    decision_repository: DecisionRepository,
    logger: logging.Logger | None = None,
):
    """Builds the LangGraph state machine for the agent.

    Each node is a small, deterministic business step.
    """

    log = logger or logging.getLogger("investigator_agent")

    def load_case(state: AgentState) -> AgentState:
        case_id = state["case_id"]
        _log_node(log, "load_case", case_id)
        case = case_repository.get_by_id(case_id)
        return {**state, "case": case}

    def load_image(state: AgentState) -> AgentState:
        case_id = state["case_id"]
        _log_node(log, "load_image", case_id)
        case: Case = state["case"]
        # Pass the image path directly for analysis
        return {**state, "image_path": case.image_path}

    def load_transactions(state: AgentState) -> AgentState:
        case_id = state["case_id"]
        _log_node(log, "load_transactions", case_id)
        transactions = transaction_repository.list_by_case_id(case_id)
        return {**state, "transactions": transactions}

    def analyze_case(state: AgentState) -> AgentState:
        case_id = state["case_id"]
        _log_node(log, "analyze_case", case_id)
        image_path = state.get("image_path", "")
        transactions: list[Transaction] = state.get("transactions", [])
        start_time = time.time()
        result = llm_analyzer.analyze(image_path=image_path, transactions=transactions)
        end_time = time.time()
        inference_time = end_time - start_time
        # Add inference time to the result
        from dataclasses import replace
        result = replace(result, inference_time_seconds=inference_time)
        return {**state, "analysis_result": result}

    def persist_decision(state: AgentState) -> AgentState:
        case_id = state["case_id"]
        _log_node(log, "persist_decision", case_id)
        result: AnalysisResult = state["analysis_result"]
        decision_repository.upsert(case_id=case_id, result=result)
        return state

    graph = StateGraph(AgentState)
    graph.add_node("load_case", load_case)
    graph.add_node("load_image", load_image)
    graph.add_node("load_transactions", load_transactions)
    graph.add_node("analyze_case", analyze_case)
    graph.add_node("persist_decision", persist_decision)

    graph.add_edge(START, "load_case")
    graph.add_edge("load_case", "load_image")
    graph.add_edge("load_image", "load_transactions")
    graph.add_edge("load_transactions", "analyze_case")
    graph.add_edge("analyze_case", "persist_decision")
    graph.add_edge("persist_decision", END)

    return graph.compile()


def _log_node(logger: logging.Logger, node_name: str, case_id: str, **extra: object) -> None:
    """Structured log line per node.

    Observability hooks (future, not enabled):
    - LangSmith: set `LANGCHAIN_TRACING_V2=true` and `LANGCHAIN_API_KEY=...`
      and pass tags/metadata via graph invocation `config`.
    """

    payload = {"event": "node_start", "node_name": node_name, "case_id": case_id, **extra}
    logger.info(json.dumps(payload, default=str))

