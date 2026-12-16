"""Etapa 4: sinais de fabricação por documento (linha impressa e identificadores)."""
from __future__ import annotations

from typing import Any, Iterable

from app.domain.rules import fabrication_signals
from app.domain.services.document_identifier_service import DocumentIdentifierService

IDENTIFIER_KINDS = ("account", "customer", "invoice", "automatic_debit")


def _get(item: Any, name: str, default=None):
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _status(item: Any) -> str:
    value = _get(item, "status")
    return str(getattr(value, "value", value) or "").lower()


class FabricationSignalService:

    def build(self, *, barcode_line_comparisons: Iterable[Any] = (), numeric_line_locations: Iterable[Any] = (),
              document_identifiers: Iterable[dict] = ()) -> list[dict]:
        signals = self._payment_lines(barcode_line_comparisons, numeric_line_locations)
        signals += self._identifiers(document_identifiers)
        return signals

    @staticmethod
    def _payment_lines(comparisons, locations) -> list[dict]:
        by_index = {_get(location, "line_index"): location for location in locations or ()}
        signals, seen = [], set()
        for comparison in comparisons or ():
            # Só a linha associada a um ITF (candidata de pagamento confrontada).
            if str(_get(comparison, "line_type") or "") != "collection" or not _get(comparison, "detected_barcode"):
                continue
            line = str(_get(comparison, "printed_numeric_line") or "")
            if line in seen:
                continue
            location = by_index.get(_get(comparison, "line_index"))
            bounds = None
            if location is not None and _get(location, "left") is not None:
                bounds = tuple(_get(location, key) for key in ("left", "top", "width", "height"))
            signal = fabrication_signals.pandigital_blocks_signal(
                line, page_number=_get(location, "page_number") if location is not None else None,
                bounds=bounds, source="linha impressa (OCR/texto nativo)",
                line_index=_get(comparison, "line_index"),
            )
            if signal is not None:
                seen.add(line)
                signal["detail"]["comparison_status"] = _status(comparison)
                signals.append(signal)
        return signals

    @staticmethod
    def _identifiers(document_identifiers) -> list[dict]:
        items = DocumentIdentifierService().reconcile(
            x for x in document_identifiers or () if isinstance(x, dict)
            and x.get("kind") in IDENTIFIER_KINDS and x.get("value"))
        signals = []
        for kind in IDENTIFIER_KINDS:
            of_kind = [i for i in items if i["kind"] == kind and not i.get("partial_reading")]
            confirmed = [i for i in of_kind if i["selection_status"] == "CONFIRMED"]
            if confirmed:
                readings = confirmed
            elif any(i["selection_status"] == "AMBIGUOUS" for i in of_kind):
                # Ambíguo: o sinal só vale se TODAS as leituras completas o sustentarem.
                readings = [*of_kind, *(r for i in of_kind for r in i.get("alternative_readings") or []
                                        if not r.get("partial_reading"))]
            else:
                continue
            signal = fabrication_signals.unique_digits_signal(
                kind, DocumentIdentifierService.LABELS[kind], readings)
            if signal is not None:
                signal["detail"]["selection_status"] = "CONFIRMED" if confirmed else "AMBIGUOUS"
                signals.append(signal)
        return signals
