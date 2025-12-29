from __future__ import annotations

import html
import os
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from adapters.sqlite_case_query_repository import SqliteCaseQueryRepository
from adapters.sqlite_case_repository import SqliteCaseRepository
from adapters.sqlite_decision_query_repository import SqliteDecisionQueryRepository
from adapters.sqlite_transaction_repository import SqliteTransactionRepository


def create_app(*, db_path: str) -> FastAPI:
    app = FastAPI(title="InvestigatorAgent Review")

    project_root = Path(__file__).resolve().parent
    images_dir = project_root / "images"
    if images_dir.exists():
        app.mount("/images", StaticFiles(directory=str(images_dir)), name="images")

    case_repo = SqliteCaseRepository(db_path)
    case_query_repo = SqliteCaseQueryRepository(db_path)
    tx_repo = SqliteTransactionRepository(db_path)
    decision_query_repo = SqliteDecisionQueryRepository(db_path)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/cases")

    @app.get("/cases", response_class=HTMLResponse)
    def cases() -> HTMLResponse:
        cases = case_query_repo.list_recent(limit=50)
        decisions = {d.case_id: d for d in decision_query_repo.list_recent(limit=200)}

        rows = []
        for c in cases:
            d = decisions.get(c.id)
            decision_text = d.result.decision.value if d else "(none)"
            confidence_text = f"{d.result.confidence:.2f}" if d else ""
            decided_at = d.result.decided_at.isoformat() if d else ""

            rows.append(
                "<tr>"
                f"<td><a href='/cases/{html.escape(c.id)}'>{html.escape(c.id)}</a></td>"
                f"<td>{html.escape(c.status)}</td>"
                f"<td>{html.escape(c.created_at.isoformat())}</td>"
                f"<td>{html.escape(decision_text)}</td>"
                f"<td>{html.escape(confidence_text)}</td>"
                f"<td>{html.escape(decided_at)}</td>"
                "</tr>"
            )

        body = "\n".join(rows) or "<tr><td colspan='6'>(no cases)</td></tr>"

        return HTMLResponse(
            _page(
                title="Cases",
                content=(
                    "<h1>Cases</h1>"
                    "<table>"
                    "<thead><tr>"
                    "<th>case_id</th><th>status</th><th>created_at</th><th>decision</th><th>confidence</th><th>decided_at</th>"
                    "</tr></thead>"
                    f"<tbody>{body}</tbody>"
                    "</table>"
                ),
            )
        )

    @app.get("/cases/{case_id}", response_class=HTMLResponse)
    def case_detail(case_id: str) -> HTMLResponse:
        case = case_repo.get_by_id(case_id)
        transactions = tx_repo.list_by_case_id(case_id)
        decision = decision_query_repo.get_by_case_id(case_id)

        stored_image_filename = Path(case.image_path).name
        image_stem = Path(stored_image_filename).stem
        candidate_filenames = [
            stored_image_filename,
            f"{image_stem}.png",
            f"{image_stem}.jpg",
            f"{image_stem}.jpeg",
        ]

        resolved_image_filename: str | None = None
        resolved_image_local_path: Path | None = None
        for candidate in candidate_filenames:
            candidate_path = images_dir / candidate
            if candidate_path.exists():
                resolved_image_filename = candidate
                resolved_image_local_path = candidate_path
                break

        image_url = (
            f"/images/{quote(resolved_image_filename)}" if resolved_image_filename else ""
        )

        image_html = "<h2>Image</h2>"
        if resolved_image_local_path is not None:
            image_html += (
                f"<p><img src='{html.escape(image_url)}' alt='case image' style='max-width:100%;height:auto;'/></p>"
            )
        else:
            image_html += "<p>(image file missing on disk)</p>"
        image_html += f"<p><b>Image path:</b> {html.escape(case.image_path)}</p>"

        tx_lines = []
        for t in transactions:
            tx_lines.append(
                "<tr>"
                f"<td>{html.escape(t.occurred_at.isoformat())}</td>"
                f"<td>{html.escape(t.product_name)}</td>"
                f"<td>{t.quantity}</td>"
                f"<td>{t.price:.2f}</td>"
                "</tr>"
            )

        tx_body = "\n".join(tx_lines) or "<tr><td colspan='4'>(no transactions)</td></tr>"

        if decision is None:
            decision_html = "<p><b>Decision:</b> (none)</p>"
        else:
            r = decision.result
            decision_html = (
                f"<p><b>Decision:</b> {html.escape(r.decision.value)} | <b>Confidence:</b> {r.confidence:.2f} | <b>Decided at:</b> {html.escape(r.decided_at.isoformat())}</p>"
                f"<p><b>Reasoning:</b> {html.escape(r.reasoning)}</p>"
                "<details><summary>Artifacts</summary>"
                f"<p><b>Model:</b> {html.escape(r.model or '')}</p>"
                f"<p><b>Image description:</b><pre>{html.escape(r.image_description or '')}</pre></p>"
                f"<p><b>Prompt:</b><pre>{html.escape(r.prompt or '')}</pre></p>"
                f"<p><b>Raw model output:</b><pre>{html.escape(r.raw_model_output or '')}</pre></p>"
                f"<p><b>Transactions JSON:</b><pre>{html.escape(r.transactions_json or '')}</pre></p>"
                "</details>"
            )

        return HTMLResponse(
            _page(
                title=f"Case {case_id}",
                content=(
                    f"<p><a href='/cases'>&larr; Back</a></p>"
                    f"<h1>Case {html.escape(case.id)}</h1>"
                    f"<p><b>Status:</b> {html.escape(case.status)} | <b>Created:</b> {html.escape(case.created_at.isoformat())}</p>"
                    f"{image_html}"
                    f"{decision_html}"
                    "<h2>Transactions (timeline)</h2>"
                    "<table>"
                    "<thead><tr><th>occurred_at</th><th>product</th><th>qty</th><th>price</th></tr></thead>"
                    f"<tbody>{tx_body}</tbody>"
                    "</table>"
                ),
            )
        )

    return app


def _page(*, title: str, content: str) -> str:
    # Intentionally minimal HTML/CSS: boring and readable.
    return (
        "<!doctype html>"
        "<html><head>"
        f"<title>{html.escape(title)}</title>"
        "<meta charset='utf-8'/>"
        "<style>body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px;}table{border-collapse:collapse;width:100%;}th,td{border:1px solid #ddd;padding:8px;font-size:14px;}th{text-align:left;background:#f6f6f6;}pre{white-space:pre-wrap;}</style>"
        "</head><body>"
        f"{content}"
        "</body></html>"
    )


# Default app for `uvicorn review_app:app`
_root = Path(__file__).resolve().parent
_db_path = os.environ.get("INVESTIGATOR_DB_PATH", str(_root / "data" / "fake_db.sqlite"))
app = create_app(db_path=_db_path)
