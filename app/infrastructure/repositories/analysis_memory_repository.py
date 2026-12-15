from typing import Any
from uuid import UUID
from pathlib import Path

from app.domain.services.forensic_evidence_graph import build_evidence_graph
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveRepository


class AnalysisMemoryRepository:
    _analyses: dict[UUID, dict[str, Any]] = {}

    def save(self, analysis_id: UUID, analysis_data: dict[str, Any]) -> None:
        source = analysis_data.get("saved_path")
        digest = analysis_data.get("sha256")
        if (
            source and isinstance(digest, str) and len(digest) == 64
            and analysis_data.get("id") == analysis_id and Path(source).is_file()
        ):
            ForensicArchiveRepository().save("analysis", analysis_id, {
                "graph": build_evidence_graph(analysis_data),
                "source": str(Path(source).resolve()),
            })
        self._analyses[analysis_id] = analysis_data

    def get_by_id(self, analysis_id: UUID) -> dict[str, Any] | None:
        return self._analyses.get(analysis_id)
