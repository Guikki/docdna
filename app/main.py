from typing import Any
from uuid import UUID
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import api_router
from app.config.settings import settings
from app.domain.services.batch_cross_validation_service import (
    BatchCrossValidationService,
)
from app.domain.services.batch_finding_aggregation_service import (
    BatchFindingAggregationService,
)
from app.domain.services.forensic_evidence_graph import (
    build_evidence_graph, build_review_snapshot, find_finding_target, merge_evidence_graphs,
)
from app.domain.services.forensic_pdf_report import render_forensic_report
from app.domain.services.forensic_visual_evidence import render_comparison_crop
from app.frontend.investigations.builders.investigation_view_builder import (
    InvestigationViewBuilder,
)
from app.frontend.investigations.services.investigation_status_resolver import (
    InvestigationStatusResolver,
)
from app.frontend.view_models.analysis_view_builder import (
    AnalysisViewBuilder,
)
from app.frontend.view_models.batch_view_builder import (
    BatchViewBuilder,
)
from app.frontend.view_models.comparison_view_builder import (
    ComparisonViewBuilder,
)
from app.frontend.view_models.evidence_report_view_builder import (
    EvidenceReportViewBuilder,
)
from app.infrastructure.repositories.analysis_memory_repository import (
    AnalysisMemoryRepository,
)
from app.infrastructure.repositories.batch_memory_repository import (
    BatchMemoryRepository,
)
from app.infrastructure.repositories.forensic_review_repository import (
    ForensicReviewRepository, review_record_integrity, snapshot_digest,
)
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveError, ForensicArchiveRepository


app = FastAPI(
    title=settings.PROJECT_NAME,
    description=settings.PROJECT_SLOGAN,
    version="0.1.0",
)


# Arquivos estáticos do frontend
app.mount(
    "/static",
    StaticFiles(
        directory=settings.STATIC_DIR
    ),
    name="static",
)


# Evidências e imagens extraídas
settings.EXTRACTED_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

app.mount(
    "/extracted",
    StaticFiles(
        directory=settings.EXTRACTED_DIR
    ),
    name="extracted",
)


# Templates HTML
templates = Jinja2Templates(
    directory=str(
        settings.TEMPLATES_DIR
    )
)


# Repositório e builders da análise individual
analysis_repository = (
    AnalysisMemoryRepository()
)

analysis_view_builder = (
    AnalysisViewBuilder()
)

investigation_view_builder = (
    InvestigationViewBuilder()
)
investigation_status_resolver = (
    InvestigationStatusResolver()
)


# Repositório e builders da análise em lote
batch_repository = (
    BatchMemoryRepository()
)
forensic_reviews = ForensicReviewRepository(settings.DATABASE_DIR / "forensic_reviews.sqlite3")


def _load_forensic_archive(kind, identifier):
    try:
        return ForensicArchiveRepository().load(kind, identifier)
    except ForensicArchiveError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


def _forensic_package(analysis_id: UUID):
    analysis = analysis_repository.get_by_id(analysis_id)
    if analysis is not None:
        return {"graph": build_evidence_graph(analysis), "source": analysis.get("saved_path")}
    return _load_forensic_archive("analysis", analysis_id)


def _forensic_graph(analysis_id: UUID):
    package = _forensic_package(analysis_id)
    if package is None:
        raise HTTPException(status_code=404, detail="Análise não encontrada.")
    return package["graph"]


def _forensic_review_records(analysis_id):
    return [
        {**record, "record_verified": review_record_integrity(record)}
        for record in forensic_reviews.list(analysis_id)
    ]


def _archived_analysis_dashboard(request: Request, analysis_id: UUID):
    package = _load_forensic_archive("analysis", analysis_id)
    if package is None:
        raise HTTPException(status_code=404, detail="Análise não encontrada.")
    graph = package["graph"]
    findings = []
    for node in graph["nodes"]:
        if node["type"] != "finding":
            continue
        data = node["data"]
        reference = (data.get("evidence_details") or {}).get("reference")
        findings.append({
            **data, "reference": reference if reference and find_finding_target(graph, reference) else None,
        })
    return templates.TemplateResponse(request=request, name="pages/forensic_analysis_archive.html", context={
        "analysis_id": analysis_id, "document": graph["nodes"][0]["data"], "findings": findings,
    })


@app.get("/analyses/{analysis_id}/evidence-graph")
def analysis_evidence_graph(analysis_id: UUID):
    return _forensic_graph(analysis_id)


@app.get("/analyses/{analysis_id}/forensic-review/crops/{line_index}/{region}")
def forensic_review_crop(analysis_id: UUID, line_index: int, region: str):
    package = _forensic_package(analysis_id)
    if package is None or not package.get("source"):
        raise HTTPException(status_code=404, detail="PDF original indisponível.")
    graph = package["graph"]
    candidates = [
        node["data"] for node in graph["nodes"]
        if node["type"] == "line_barcode_comparison" and node["data"]["line_index"] == line_index
        and node["data"]["detected_barcode"] and node["data"]["evidence_details"]
    ]
    if len(candidates) != 1:
        raise HTTPException(status_code=404, detail="Confronto localizado indisponível.")
    try:
        png = render_comparison_crop(Path(package["source"]), graph["nodes"][0]["data"]["sha256"],
                                     candidates[0]["evidence_details"], region)
    except (OSError, RuntimeError, ValueError) as error:
        raise HTTPException(status_code=409, detail="Recorte não verificável no PDF original.") from error
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/batches/{batch_id}/evidence-graph")
def batch_evidence_graph(batch_id: UUID):
    batch = batch_repository.get_by_id(batch_id)
    member_ids = (
        [str(document.analysis_id) for document in batch.documents if document.analysis_id is not None]
        if batch is not None else _load_forensic_archive("batch", batch_id)
    )
    if member_ids is None:
        raise HTTPException(status_code=404, detail="Lote não encontrado.")
    graphs = []
    missing = []
    for member_id in dict.fromkeys(member_ids):
        package = _forensic_package(UUID(member_id))
        if package is None:
            missing.append(member_id)
        else:
            graphs.append(package["graph"])
    return {**merge_evidence_graphs(graphs), "missing_analysis_ids": missing}


@app.get("/analyses/{analysis_id}/forensic-review", name="forensic_review")
def forensic_review(request: Request, analysis_id: UUID, finding: str | None = None):
    package = _forensic_package(analysis_id)
    if package is None:
        raise HTTPException(status_code=404, detail="Análise não encontrada.")
    graph = package["graph"]
    selected = None
    if finding is not None:
        selected = find_finding_target(graph, finding)
        if selected is None:
            raise HTTPException(status_code=404, detail="Achado sem confronto inequívoco nesta análise.")
    analysis = analysis_repository.get_by_id(analysis_id) or {}
    locations = {(location.line_index, location.page_number): location
                 for location in analysis.get("numeric_line_locations") or [] if location.located}
    observations = {node["id"]: node["data"] for node in graph["nodes"]
                    if node["type"] == "financial_observation"}
    comparison_inputs = {}
    for edge in graph["edges"]:
        if edge["type"] == "compares" and edge["to"] in observations:
            comparison_inputs.setdefault(edge["from"], []).append(observations[edge["to"]])
    comparisons = []
    for node in graph["nodes"]:
        if node["type"] not in {"line_barcode_comparison", "financial_comparison"}:
            continue
        if selected and node["id"] != selected[1]["id"]:
            continue
        data = node["data"]
        details = data.get("evidence_details") or {}
        location = locations.get((data.get("line_index"), details.get("page")))
        comparisons.append({
            **node, "target_sha256": snapshot_digest(build_review_snapshot(graph, node["id"])),
            "inputs": comparison_inputs.get(node["id"], []),
            "image_url": analysis_view_builder._build_extracted_file_url(location.annotated_image_path)
            if location else None,
            "crop_base": f"/analyses/{analysis_id}/forensic-review/crops/{data['line_index']}"
            if package.get("source") and details.get("line_bounds_ocr") and details.get("itf_bounds_pdf")
            and data.get("detected_barcode") else None,
        })
    return templates.TemplateResponse(request=request, name="pages/forensic_review.html", context={
        "analysis_id": analysis_id,
        "document": graph["nodes"][0]["data"],
        "comparisons": comparisons,
        "reviews": _forensic_review_records(analysis_id),
        "finding": selected[0]["data"] if selected else None,
        "finding_reference": finding,
        "finding_sha256": snapshot_digest(selected[0]) if selected else None,
    })


@app.post("/analyses/{analysis_id}/forensic-review")
def record_forensic_review(
    analysis_id: UUID,
    target_id: str = Form(min_length=1, max_length=250),
    target_sha256: str = Form(pattern="^[a-f0-9]{64}$"),
    reviewer: str = Form(min_length=1, max_length=120),
    decision: str = Form(pattern="^(confirmed|rejected|inconclusive)$"),
    reason: str = Form(min_length=1, max_length=2000),
    finding_reference: str | None = Form(default=None, max_length=200),
    finding_sha256: str | None = Form(default=None, pattern="^[a-f0-9]{64}$"),
):
    graph = _forensic_graph(analysis_id)
    target = build_review_snapshot(graph, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Confronto não encontrado nesta análise.")
    if not reviewer.strip() or not reason.strip():
        raise HTTPException(status_code=422, detail="Identificação e justificativa são obrigatórias.")
    if snapshot_digest(target) != target_sha256:
        raise HTTPException(status_code=409, detail="A evidência mudou. Reabra a revisão e confira o alvo.")
    decision_data = {
        "target_id": target_id, "reviewer": reviewer.strip(), "decision": decision, "reason": reason.strip(),
    }
    redirect = f"/analyses/{analysis_id}/forensic-review"
    if finding_reference is not None:
        selected = find_finding_target(graph, finding_reference)
        if selected is None or selected[1]["id"] != target_id:
            raise HTTPException(status_code=404, detail="Achado não corresponde ao alvo da revisão.")
        if snapshot_digest(selected[0]) != finding_sha256:
            raise HTTPException(status_code=409, detail="O achado mudou. Reabra a revisão.")
        decision_data.update(
            finding_reference=finding_reference, finding_snapshot=selected[0], finding_sha256=finding_sha256,
        )
        redirect += "?" + urlencode({"finding": finding_reference})
    forensic_reviews.append(analysis_id, decision_data, target)
    return RedirectResponse(redirect, status_code=303)


@app.get("/analyses/{analysis_id}/forensic-review/history")
def forensic_review_history(analysis_id: UUID):
    reviews = _forensic_review_records(analysis_id)
    package = _forensic_package(analysis_id)
    if not reviews and package is None:
        raise HTTPException(status_code=404, detail="Histórico indisponível.")
    graph = package["graph"] if package is not None else None
    trail = []
    for review in reviews:
        snapshot = review.get("target_snapshot")
        digest = review.get("target_sha256")
        current = build_review_snapshot(graph, review["target_id"]) if graph else None
        verified = snapshot_digest(snapshot) == digest if snapshot is not None and digest else None
        finding_snapshot = review.get("finding_snapshot")
        finding_digest = review.get("finding_sha256")
        trail.append({
            **review, "snapshot_verified": verified,
            "finding_snapshot_verified": snapshot_digest(finding_snapshot) == finding_digest
            if finding_snapshot is not None and finding_digest else None,
            "matches_current_evidence": snapshot_digest(current) == digest
            if current is not None and digest and snapshot and "document" in snapshot else None,
        })
    return {"analysis_id": analysis_id, "analysis_available": graph is not None, "reviews": trail}


@app.get("/analyses/{analysis_id}/forensic-report.pdf")
def forensic_report(analysis_id: UUID):
    graph = _forensic_graph(analysis_id)
    return Response(
        render_forensic_report(graph, _forensic_review_records(analysis_id), graph_sha256=snapshot_digest(graph)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="docdna-{analysis_id}.pdf"'},
    )

batch_view_builder = (
    BatchViewBuilder()
)

batch_cross_validation_service = (
    BatchCrossValidationService()
)

batch_finding_aggregation_service = (
    BatchFindingAggregationService()
)

evidence_report_view_builder = (
    EvidenceReportViewBuilder()
)

comparison_view_builder = (
    ComparisonViewBuilder()
)


# Rotas da API
app.include_router(
    api_router
)


def _fix_binary_file_schemas(
    value: Any,
) -> None:
    """
    Corrige a representação de arquivos binários
    no schema OpenAPI.

    Algumas versões do FastAPI geram:

        contentMediaType:
            application/octet-stream

    O Swagger UI espera:

        format: binary

    A função percorre recursivamente todo o schema,
    inclusive arrays.
    """

    if isinstance(
        value,
        dict,
    ):
        content_media_type = (
            value.get(
                "contentMediaType"
            )
        )

        if (
            value.get("type") == "string"
            and content_media_type
            in {
                "application/octet-stream",
                "application/pdf",
            }
        ):
            value.pop(
                "contentMediaType",
                None,
            )

            value["format"] = "binary"

        for nested_value in (
            value.values()
        ):
            _fix_binary_file_schemas(
                nested_value
            )

    elif isinstance(
        value,
        list,
    ):
        for nested_value in value:
            _fix_binary_file_schemas(
                nested_value
            )


def custom_openapi() -> dict[str, Any]:
    """
    Gera e armazena o schema OpenAPI corrigido.
    """

    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    _fix_binary_file_schemas(
        openapi_schema
    )

    app.openapi_schema = (
        openapi_schema
    )

    return app.openapi_schema


# Substitui apenas a geração do schema
# utilizado pelo Swagger.
app.openapi = custom_openapi


@app.get("/")
def home(
    request: Request,
):
    return templates.TemplateResponse(
        request=request,
        name="pages/home.html",
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
        },
    )


@app.get("/upload")
def upload_page(
    request: Request,
):
    return templates.TemplateResponse(
        request=request,
        name="pages/upload.html",
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
        },
    )


@app.get("/analyses/{analysis_id}")
def analysis_result(
    request: Request,
    analysis_id: UUID,
):
    """
    Exibe o panorama executivo da análise.

    A página principal não apresenta diretamente
    todos os dados técnicos.

    Os resultados são organizados em investigações
    temáticas pelo InvestigationViewBuilder.
    """

    analysis_data = (
        analysis_repository.get_by_id(
            analysis_id
        )
    )

    if analysis_data is None:
        return _archived_analysis_dashboard(request, analysis_id)

    analysis_view = (
        analysis_view_builder.build(
            analysis_data
        )
    )

    analysis_view[
        "investigations"
    ] = (
        investigation_view_builder.build_cards(
            analysis_id=analysis_id,
            analysis_view=analysis_view,
        )
    )

    return templates.TemplateResponse(
        request=request,
        name=(
            "pages/"
            "analysis_result.html"
        ),
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
            "analysis": analysis_view,
        },
    )


@app.get(
    "/analyses/{analysis_id}"
    "/investigations/"
    "{investigation_slug}"
)
def investigation_detail(
    request: Request,
    analysis_id: UUID,
    investigation_slug: str,
):
    """
    Exibe o relatório detalhado de uma
    investigação específica.

    Exemplos:

    /investigations/identity
    /investigations/structure
    /investigations/content
    /investigations/visual
    /investigations/financial
    /investigations/evidence
    """

    analysis_data = (
        analysis_repository.get_by_id(
            analysis_id
        )
    )

    if analysis_data is None and investigation_slug in {"financial", "evidence"}:
        return _archived_analysis_dashboard(request, analysis_id)
    if analysis_data is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Análise não encontrada."
            ),
        )

    analysis_view = (
        analysis_view_builder.build(
            analysis_data
        )
    )

    try:
        detail_view = (
            investigation_view_builder.build_detail(
                analysis_id=analysis_id,
                slug=investigation_slug,
                analysis_view=analysis_view,
            )
        )

    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error

    return templates.TemplateResponse(
        request=request,
        name=(
            "pages/"
            "investigation_detail.html"
        ),
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
            **detail_view,
        },
    )


@app.get("/batches/{batch_id}")
def batch_result(
    request: Request,
    batch_id: UUID,
):
    batch = (
        batch_repository.get_by_id(
            batch_id
        )
    )

    if batch is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Lote não encontrado."
            ),
        )

    batch_analyses = []
    document_financial_views = {}

    document_analytical_statuses = {}

    for batch_document in batch.documents:
        analysis_id = (
            batch_document.analysis_id
        )

        if analysis_id is None:
            continue

        analysis_data = (
            analysis_repository.get_by_id(
                analysis_id
            )
        )

        if analysis_data is None:
            continue

        batch_analyses.append(
            analysis_data
        )

        analysis_view = (
            analysis_view_builder.build(
                analysis_data
            )
        )
        if analysis_view["numeric_payment_summary"]:
            document_financial_views[str(analysis_id)] = {
                "summary": analysis_view["numeric_payment_summary"],
                "comparisons": analysis_view["barcode_line_comparisons"],
            }

        investigation_cards = (
            investigation_view_builder
            .build_cards(
                analysis_id=analysis_id,
                analysis_view=analysis_view,
            )
        )

        analytical_status = (
            investigation_status_resolver
            .resolve(
                investigation_cards
            )
        )

        document_analytical_statuses[
            str(analysis_id)
        ] = analytical_status

    individual_finding_summaries = (
        batch_finding_aggregation_service
        .aggregate(
            batch_analyses
        )
    )

    (
        cross_validation_result,
        evidence_report,
    ) = (
        batch_cross_validation_service
        .execute_with_report(
            batch
        )
    )

    batch_view = (
        batch_view_builder.build(
            batch=batch,

            finding_summaries=(
                individual_finding_summaries
            ),

            document_analytical_statuses=(
                document_analytical_statuses
            ),

            comparative_findings=(
                cross_validation_result
                .findings
            ),
        )
    )

    evidence_report_view = (
        evidence_report_view_builder
        .build(
            evidence_report
        )
    )

    for document in batch_view["documents"]:
        document["financial"] = document_financial_views.get(str(document.get("analysis_id")))

    return templates.TemplateResponse(
        request=request,
        name=(
            "pages/"
            "batch_result.html"
        ),
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
            "batch": batch_view,
            "evidence_report": (
                evidence_report_view
            ),
        },
    )


@app.get(
    "/batches/{batch_id}/comparisons"
)
def batch_comparisons(
    request: Request,
    batch_id: UUID,
):
    batch = (
        batch_repository.get_by_id(
            batch_id
        )
    )

    if batch is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Lote não encontrado."
            ),
        )

    batch_view = (
        batch_view_builder.build(
            batch
        )
    )

    evidence_report = (
        batch_cross_validation_service
        .build_evidence_report(
            batch
        )
    )

    comparison_view = (
        comparison_view_builder.build(
            report=evidence_report,
            batch_view=batch_view,
        )
    )

    return templates.TemplateResponse(
        request=request,
        name=(
            "pages/"
            "batch_comparison.html"
        ),
        context={
            "project_name": (
                settings.PROJECT_NAME
            ),
            "project_slogan": (
                settings.PROJECT_SLOGAN
            ),
            "comparison": (
                comparison_view
            ),
        },
    )
