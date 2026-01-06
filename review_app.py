from __future__ import annotations

import html
import os
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from dotenv import load_dotenv
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from adapters.sqlite_case_query_repository import SqliteCaseQueryRepository
from adapters.sqlite_case_repository import SqliteCaseRepository
from adapters.sqlite_decision_query_repository import SqliteDecisionQueryRepository
from adapters.sqlite_transaction_repository import SqliteTransactionRepository


def create_app(*, db_path: str) -> FastAPI:
    # Load root .env so the app can read unified env vars
    try:
        project_root = Path(__file__).resolve().parent
        load_dotenv(dotenv_path=project_root / ".env", override=False)
    except Exception:
        pass
    app = FastAPI(title="InvestigatorAgent Review")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    project_root = Path(__file__).resolve().parent
    images_dir = project_root / "images"
    if images_dir.exists():
        app.mount("/images", StaticFiles(directory=str(images_dir)), name="images")

    case_repo = SqliteCaseRepository(db_path)
    case_query_repo = SqliteCaseQueryRepository(db_path)
    tx_repo = SqliteTransactionRepository(db_path)
    decision_query_repo = SqliteDecisionQueryRepository(db_path)

    @app.get("/api/cases")
    def api_cases():
        cases = case_query_repo.list_recent(limit=50)
        decisions = {d.case_id: d for d in decision_query_repo.list_recent(limit=200)}
        result = []
        for c in cases:
            d = decisions.get(c.id)
            result.append({
                "id": c.id,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
                "decision": d.result.decision.value if d else None,
                "confidence": d.result.confidence if d else None,
                "decided_at": d.result.decided_at.isoformat() if d else None,
                "inference_time_seconds": d.result.inference_time_seconds if d else None,
            })
        return result

    @app.get("/api/cases/{case_id}")
    def api_case_detail(case_id: str):
        print(f"API call received for case {case_id}")
        case = case_repo.get_by_id(case_id)
        transactions = tx_repo.list_by_case_id(case_id)
        decision = decision_query_repo.get_by_case_id(case_id)
        
        # Resolve image
        stored_image_filename = Path(case.image_path).name
        image_stem = Path(stored_image_filename).stem
        candidate_filenames = [
            stored_image_filename,
            f"{image_stem}.png",
        ]
        resolved_image_filename = None
        for candidate in candidate_filenames:
            candidate_path = images_dir / candidate
            if candidate_path.exists():
                resolved_image_filename = candidate
                break
        
        return {
            "id": case.id,
            "status": case.status,
            "created_at": case.created_at.isoformat(),
            "image_path": f"/images/{resolved_image_filename}" if resolved_image_filename else None,
            "transactions": [
                {
                    "id": t.id,
                    "occurred_at": t.occurred_at.isoformat(),
                    "product_name": t.product_name,
                    "quantity": t.quantity,
                    "price": t.price,
                }
                for t in transactions
            ],
            "decision": {
                "decision": decision.result.decision.value,
                "confidence": decision.result.confidence,
                "reasoning": decision.result.reasoning,
                "decided_at": decision.result.decided_at.isoformat(),
                "model": decision.result.model,
                "prompt": decision.result.prompt,
                "raw_model_output": decision.result.raw_model_output,
                "image_description": decision.result.image_description,
                "transactions_json": decision.result.transactions_json,
                "inference_time_seconds": decision.result.inference_time_seconds,
            } if decision else None,
        }

    @app.get("/cases", response_class=HTMLResponse)
    def cases() -> HTMLResponse:
        cases = case_query_repo.list_recent(limit=50)
        decisions = {d.case_id: d for d in decision_query_repo.list_recent(limit=200)}

        rows = []
        for c in cases:
            d = decisions.get(c.id)
            decision_text = d.result.decision.value if d else "—"
            confidence_text = f"{d.result.confidence:.2f}" if d else "—"
            decided_at = d.result.decided_at.isoformat() if d else "—"
            inference_time = f"{d.result.inference_time_seconds:.2f}s" if d and d.result.inference_time_seconds else "—"
            
            status_badge = f"<span class='badge badge-ready'>{html.escape(c.status)}</span>" if c.status == "READY_FOR_REVIEW" else f"<span class='badge badge-pending'>{html.escape(c.status)}</span>"

            rows.append(
                "<tr>"
                f"<td><a class='case-link' href='/cases/{html.escape(c.id)}'>{html.escape(c.id)}</a></td>"
                f"<td>{status_badge}</td>"
                f"<td>{html.escape(c.created_at.isoformat()[:19])}</td>"
                f"<td>{html.escape(decision_text)}</td>"
                f"<td><span class='confidence'>{html.escape(confidence_text)}</span></td>"
                f"<td>{html.escape(decided_at[:19]) if decided_at != '—' else '—'}</td>"
                f"<td>{html.escape(inference_time)}</td>"
                "</tr>"
            )

        body = "\n".join(rows)
        
        if not body:
            body = "<tr><td colspan='7' style='text-align:center;color:#95a5a6;'>No cases found</td></tr>"

        return HTMLResponse(
            _page(
                title="Cases",
                content=(
                    "<h1>📋 Cases</h1>"
                    "<p style='color:#7f8c8d;margin-bottom:24px;'>Review and manage investigation cases</p>"
                    "<table>"
                    "<thead><tr>"
                    "<th>Case ID</th><th>Status</th><th>Created</th><th>Decision</th><th>Confidence</th><th>Decided</th><th>Inference Time</th>"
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
            # f"{image_stem}.jpg",
            # f"{image_stem}.jpeg",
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

        image_html = ""
        if resolved_image_local_path is not None:
            image_html = (
                f"<div class='image-container'><img src='{html.escape(image_url)}' alt='case image'/></div>"
            )
        else:
            image_html = "<div class='info-box'><p>📷 Image file missing on disk</p></div>"

        tx_lines = []
        for t in transactions:
            tx_lines.append(
                "<tr>"
                f"<td>{html.escape(t.occurred_at.isoformat()[:19])}</td>"
                f"<td>{html.escape(t.product_name)}</td>"
                f"<td>{t.quantity}</td>"
                f"<td>${t.price:.2f}</td>"
                "</tr>"
            )

        tx_body = "\n".join(tx_lines)
        if not tx_body:
            tx_body = "<tr><td colspan='4' style='text-align:center;color:#95a5a6;'>No transactions</td></tr>"

        if decision is None:
            decision_html = "<div class='info-box'><p>⏳ No decision has been made yet</p></div>"
        else:
            r = decision.result
            decision_html = (
                f"<div class='decision-section'>"
                f"<div style='display:flex;align-items:center;gap:16px;margin-bottom:16px;'>"
                f"<span class='decision-badge'>✓ {html.escape(r.decision.value)}</span>"
                f"<div>"
                f"<div class='metadata-label'>Confidence</div>"
                f"<div class='confidence'>{r.confidence:.2%}</div>"
                f"</div>"
                f"<div>"
                f"<div class='metadata-label'>Decided</div>"
                f"<div>{html.escape(r.decided_at.isoformat()[:19])}</div>"
                f"</div>"
                f"</div>"
                f"<div style='margin-bottom:16px;'>"
                f"<div class='metadata-label'>Reasoning</div>"
                f"<p>{html.escape(r.reasoning)}</p>"
                f"</div>"
                f"<details><summary>🔍 Artifacts & Debug Info</summary>"
                f"<div style='margin-top:16px;'>"
                f"<p><b>Model:</b> {html.escape(r.model or '(none)')}</p>"
                f"<p style='margin-top:12px;'><b>Image Description:</b></p><pre>{html.escape(r.image_description or '')}</pre>"
                f"<p style='margin-top:12px;'><b>Prompt:</b></p><pre>{html.escape(r.prompt or '')}</pre>"
                f"<p style='margin-top:12px;'><b>Raw Model Output:</b></p><pre>{html.escape(r.raw_model_output or '')}</pre>"
                f"<p style='margin-top:12px;'><b>Transactions JSON:</b></p><pre>{html.escape(r.transactions_json or '')}</pre>"
                f"</div></details>"
                f"</div>"
            )

        return HTMLResponse(
            _page(
                title=f"Case {case_id}",
                content=(
                    f"<p><a class='back-link' href='/cases'>← Back to Cases</a></p>"
                    f"<h1>📌 Case {html.escape(case.id)}</h1>"
                    f"<div class='metadata'>"
                    f"<div class='metadata-item'>"
                    f"<div class='metadata-label'>Status</div>"
                    f"<div class='metadata-value'>{html.escape(case.status)}</div>"
                    f"</div>"
                    f"<div class='metadata-item'>"
                    f"<div class='metadata-label'>Created</div>"
                    f"<div class='metadata-value'>{html.escape(case.created_at.isoformat()[:19])}</div>"
                    f"</div>"
                    f"<div class='metadata-item'>"
                    f"<div class='metadata-label'>Image Path</div>"
                    f"<div class='metadata-value' style='font-size:12px;word-break:break-all;'>{html.escape(case.image_path)}</div>"
                    f"</div>"
                    f"</div>"
                    f"{image_html}"
                    f"{decision_html}"
                    f"<h2>📊 Transactions (Timeline)</h2>"
                    "<table>"
                    "<thead><tr><th>Timestamp</th><th>Product</th><th>Qty</th><th>Price</th></tr></thead>"
                    f"<tbody>{tx_body}</tbody>"
                    "</table>"
                ),
            )
        )

    return app


def _page(*, title: str, content: str) -> str:
    return (
        "<!doctype html>"
        "<html><head>"
        f"<title>{html.escape(title)}</title>"
        "<meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
        "<style>"
        "* { margin: 0; padding: 0; box-sizing: border-box; }"
        "body { "
        "font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Roboto', 'Oxygen', 'Ubuntu', sans-serif; "
        "background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%); "
        "min-height: 100vh; "
        "padding: 32px 16px; "
        "color: #2c3e50; "
        "} "
        "a { color: #3498db; text-decoration: none; transition: color 0.3s ease; } "
        "a:hover { color: #2980b9; text-decoration: underline; } "
        "h1 { font-size: 28px; margin-bottom: 20px; color: #2c3e50; } "
        "h2 { font-size: 20px; margin-top: 28px; margin-bottom: 16px; color: #34495e; border-bottom: 2px solid #3498db; padding-bottom: 8px; } "
        "p { margin-bottom: 12px; line-height: 1.6; } "
        ".container { max-width: 1200px; margin: 0 auto; background: white; border-radius: 12px; box-shadow: 0 10px 40px rgba(0,0,0,0.1); padding: 32px; } "
        ".back-link { display: inline-block; margin-bottom: 20px; padding: 8px 12px; background: #ecf0f1; border-radius: 6px; transition: background 0.3s ease; } "
        ".back-link:hover { background: #d5dbdb; } "
        "table { border-collapse: collapse; width: 100%; margin: 16px 0; } "
        "th { background: linear-gradient(135deg, #3498db 0%, #2980b9 100%); color: white; padding: 14px; text-align: left; font-weight: 600; font-size: 13px; text-transform: uppercase; letter-spacing: 0.5px; } "
        "td { padding: 12px 14px; border-bottom: 1px solid #ecf0f1; font-size: 14px; } "
        "tr:hover { background: #f8f9fa; } "
        ".case-link { color: #3498db; font-weight: 500; } "
        ".badge { display: inline-block; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: 600; } "
        ".badge-ready { background: #d5f4e6; color: #27ae60; } "
        ".badge-pending { background: #fef5e7; color: #f39c12; } "
        ".info-box { background: #ecf0f1; padding: 16px; border-radius: 8px; margin-bottom: 16px; border-left: 4px solid #3498db; } "
        ".decision-section { background: #f0f8ff; padding: 20px; border-radius: 8px; border-left: 4px solid #27ae60; margin: 20px 0; } "
        ".decision-badge { display: inline-block; padding: 8px 16px; background: #27ae60; color: white; border-radius: 6px; margin-right: 12px; } "
        ".confidence { font-size: 16px; font-weight: 600; } "
        ".image-container { text-align: center; margin: 24px 0; } "
        ".image-container img { max-width: 100%; height: auto; border-radius: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.15); } "
        ".metadata { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 24px; } "
        ".metadata-item { background: #f8f9fa; padding: 12px; border-radius: 6px; } "
        ".metadata-label { font-size: 12px; color: #7f8c8d; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; } "
        ".metadata-value { font-size: 14px; font-weight: 500; color: #2c3e50; } "
        "pre { background: #282c34; color: #abb2bf; padding: 16px; border-radius: 6px; overflow-x: auto; font-size: 12px; line-height: 1.5; } "
        "details { margin: 16px 0; } "
        "summary { cursor: pointer; padding: 12px; background: #ecf0f1; border-radius: 6px; font-weight: 500; user-select: none; } "
        "summary:hover { background: #d5dbdb; } "
        "details[open] summary { background: #d5dbdb; } "
        "b { color: #2c3e50; font-weight: 600; } "
        ".empty-state { text-align: center; padding: 40px; color: #95a5a6; } "
        ".empty-state p { font-size: 16px; } "
        "</style>"
        "</head><body>"
        "<div class='container'>"
        f"{content}"
        "</div>"
        "</body></html>"
    )


# Default app for `uvicorn review_app:app`
_root = Path(__file__).resolve().parent
_db_path = os.environ.get("INVESTIGATOR_DB_PATH", str(_root / "data" / "fake_db.sqlite"))
app = create_app(db_path=_db_path)
