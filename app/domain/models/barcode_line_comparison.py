from dataclasses import dataclass
from enum import Enum


class BarcodeLineComparisonStatus(str, Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    INCONCLUSIVE = "inconclusive"
    NOT_APPLICABLE = "not_applicable"
    OBSERVED_MISMATCH = "observed_mismatch"


@dataclass(frozen=True)
class BarcodeLineComparison:
    line_index: int
    barcode_index: int | None
    line_type: str
    printed_numeric_line: str
    converted_barcode: str | None
    detected_barcode: str | None
    status: BarcodeLineComparisonStatus
    message: str
    provenance: str | None = None
    evidence_details: dict | None = None


def visual_observation_key(comparison):
    """Identify one localized line/ITF pair within its analysis, across reading sources."""
    details = getattr(comparison, "evidence_details", None) or {}
    if (
        comparison.status not in (
            BarcodeLineComparisonStatus.OBSERVED_MISMATCH, BarcodeLineComparisonStatus.MISMATCH,
        )
        or comparison.barcode_index is None
        or not details.get("page") or not details.get("line_bounds_ocr")
        or not details.get("itf_bounds_pdf")
    ):
        return None
    return (
        details["page"], tuple(details["line_bounds_ocr"]), tuple(details["itf_bounds_pdf"]),
        comparison.barcode_index, comparison.printed_numeric_line, comparison.detected_barcode,
    )
