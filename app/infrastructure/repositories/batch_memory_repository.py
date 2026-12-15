from uuid import UUID

from app.domain.models.batch import Batch, BatchStatus
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveRepository


class BatchMemoryRepository:

    _batches: dict[UUID, Batch] = {}

    def save(self, batch: Batch) -> None:
        if batch.status in {BatchStatus.COMPLETED, BatchStatus.COMPLETED_WITH_ERRORS}:
            analysis_ids = [str(doc.analysis_id) for doc in batch.documents if doc.analysis_id is not None]
            archive = ForensicArchiveRepository()
            if analysis_ids and any(archive.load("analysis", aid) is not None for aid in analysis_ids):
                archive.save("batch", batch.id, analysis_ids)
        self._batches[batch.id] = batch

    def get_by_id(
        self,
        batch_id: UUID,
    ) -> Batch | None:
        return self._batches.get(batch_id)

    def list_all(self) -> list[Batch]:
        return list(self._batches.values())

    def delete(
        self,
        batch_id: UUID,
    ) -> bool:
        if batch_id not in self._batches:
            return False

        del self._batches[batch_id]
        return True
