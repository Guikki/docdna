"""Fixture do golden test: processa o lote real UMA vez por sessão.

Executa o caminho de produção (BatchProcessor → BatchCrossValidationService →
BatchExcelExportService) sobre benchmark/lote_8f5818aa. Todas as escritas em
storage/ são redirecionadas para um diretório temporário.

Rodar só o golden:      pytest -m golden
Pular o golden:         pytest -m "not golden"
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from starlette.datastructures import Headers, UploadFile

from app.config.settings import settings

REPO_ROOT = Path(__file__).resolve().parents[2]
BATCH_DIR = REPO_ROOT / "benchmark" / "lote_8f5818aa"
_STORAGE_SETTINGS = (
    "UPLOADS_DIR", "REPORTS_DIR", "DATABASE_DIR",
    "TEMP_DIR", "FINGERPRINTS_DIR", "EXTRACTED_DIR",
)


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "golden: golden test do laudo de referência sobre PDFs reais (lento, ~30 s)",
    )


def pytest_collection_modifyitems(items):
    golden_dir = Path(__file__).parent
    for item in items:
        if golden_dir in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.golden)


@dataclass
class GoldenBatch:
    batch: Any
    analyses: dict[str, dict]          # chave do documento esperado → analysis dict
    cross_findings: list               # CrossValidationFinding
    identifier_comparisons: list[dict]
    workbook_path: Path

    def workbook(self):
        return load_workbook(self.workbook_path, read_only=True, data_only=True)


def _missing_prerequisites() -> str | None:
    if len(list(BATCH_DIR.glob("*.pdf"))) != 6:
        return f"PDFs do benchmark ausentes em {BATCH_DIR}"
    if not Path(settings.TESSERACT_CMD).is_file():
        return f"Tesseract não encontrado em {settings.TESSERACT_CMD}"
    return None


@pytest.fixture(scope="session")
def golden(tmp_path_factory) -> GoldenBatch:
    reason = _missing_prerequisites()
    if reason:
        pytest.skip(reason)

    from app.domain.services.batch_cross_validation_service import BatchCrossValidationService
    from app.domain.services.batch_excel_export_service import BatchExcelExportService
    from app.domain.services.batch_processor import BatchProcessor
    from app.infrastructure.repositories.analysis_memory_repository import AnalysisMemoryRepository
    from tests.golden.expected import BY_SHA256

    storage = tmp_path_factory.mktemp("golden_storage")
    with pytest.MonkeyPatch.context() as patch:
        for name in _STORAGE_SETTINGS:
            target = storage / name.lower()
            target.mkdir()
            patch.setattr(settings, name, target)

        files = [
            UploadFile(
                file=BytesIO(path.read_bytes()), filename=path.name,
                headers=Headers({"content-type": "application/pdf"}),
            )
            for path in sorted(BATCH_DIR.glob("*.pdf"))
        ]
        batch = BatchProcessor().process(files)

        repository = AnalysisMemoryRepository()
        analyses: dict[str, dict] = {}
        for document in batch.documents:
            assert document.analysis_id is not None, (
                f"Falha ao processar {document.original_filename}: {document.error_message}"
            )
            analysis = repository.get_by_id(document.analysis_id)
            expected = BY_SHA256.get(analysis["sha256"])
            assert expected is not None, f"PDF inesperado no lote: {document.original_filename}"
            analyses[expected.key] = analysis

        cross_service = BatchCrossValidationService()
        cross_result = cross_service.execute(batch)
        export = BatchExcelExportService().export(batch)

    return GoldenBatch(
        batch=batch,
        analyses=analyses,
        cross_findings=list(cross_result.findings),
        identifier_comparisons=cross_service.identifier_comparisons,
        workbook_path=Path(export["file_path"]),
    )


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
