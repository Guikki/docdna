"""Benchmark sintético rotulado do confronto, sem dados de fornecedores."""
from collections import Counter
from dataclasses import replace
import json
from time import perf_counter
from types import SimpleNamespace

from app.domain.detectors.barcode_numeric_line_detector import BarcodeNumericLineDetector
from app.domain.models.barcode import Barcode
from app.domain.models.numeric_line_location import NumericLineLocation
from app.domain.models.ocr_text_box import OcrTextBox
from app.domain.models.printed_numeric_line import PrintedNumericLine
from app.domain.rules.numeric_line_validator import NumericLineValidator
from app.domain.value_objects.bounding_box import BoundingBox
from app.domain.value_objects.document_location import DocumentLocation


def _fixture(case, seed):
    blocks = [str(300_000_000_000 + seed * 100_001 + i * 138_241) for i in range(4)]
    content = "".join(blocks)
    line = PrintedNumericLine(1, "ocr", " ".join(blocks), content, len(content))
    if case == "concatenated":
        line = replace(line, contextual_kind="concatenated_fields")
    body = f"846{seed:040d}"
    digits = [int(digit) * (2 if index % 2 == 0 else 1)
              for index, digit in enumerate(reversed(body))]
    dv = -sum(divmod(value, 10)[0] + value % 10 for value in digits) % 10
    if case == "invalid_dv":
        dv = (dv + 1) % 10
    code = body[:3] + str(dv) + body[3:]
    page = 2 if case == "different_page" else 1
    offset = seed % 24
    barcode = Barcode(1, page, "ITF", code,
                      DocumentLocation(page, BoundingBox(45 + offset, 125, 210, 25)))
    confidence = 45 if case == "weak_ocr" else 95
    location = NumericLineLocation(
        1, 1, content, 95 + 2 * offset, 220, 390, 15, confidence,
        None, None, True, "synthetic fixture", confidence,
    )
    boxes = [OcrTextBox(1, block, confidence, 95 + 2 * offset + 102 * i, 220, 84, 15)
             for i, block in enumerate(blocks)]
    if case == "adjacent_digit":
        boxes.append(OcrTextBox(1, "6", 95, 81 + 2 * offset, 220, 9, 15))
    return SimpleNamespace(
        printed_numeric_lines=[line],
        numeric_line_validations=[NumericLineValidator().validate(line)],
        numeric_line_locations=[] if case == "missing_location" else [location],
        ocr_text_boxes=boxes,
        barcodes=[barcode, replace(barcode, barcode_index=2)] if case == "multiple_itfs" else [barcode],
    )


# Achado localizado linha × ITF, observado ou confirmado.
LOCALIZED_DIVERGENCE = frozenset({"mismatch", "observed_mismatch"})


def run_benchmark(variants=16):
    cases = {
        # Leitura integral + ITF íntegro + distância ≥ 1: divergência confirmada (Etapa 1).
        "linked_caption": "mismatch",
        "invalid_dv": "inconclusive",
        "different_page": "inconclusive",
        "weak_ocr": "inconclusive",
        "adjacent_digit": "inconclusive",
        "missing_location": "inconclusive",
        "multiple_itfs": "inconclusive",
        "concatenated": "not_applicable",
    }
    detector = BarcodeNumericLineDetector()
    predictions = Counter()
    confusion = Counter()
    incorrect = []
    started = perf_counter()
    for name, expected in cases.items():
        for seed in range(1, variants + 1):
            [result] = detector.compare(_fixture(name, seed))
            actual = result.status.value
            predictions[actual] += 1
            confusion[expected in LOCALIZED_DIVERGENCE, actual in LOCALIZED_DIVERGENCE] += 1
            if actual != expected:
                incorrect.append({"fixture": name, "variant": seed, "expected": expected, "actual": actual})
    elapsed = perf_counter() - started
    total = sum(predictions.values())
    tp, fp, fn, tn = (confusion[key] for key in ((True, True), (False, True), (True, False), (False, False)))
    return {
        "cases": total, "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "true_positives": tp, "false_positives": fp, "false_negatives": fn, "true_negatives": tn,
        "coverage_excluding_inconclusive": (total - predictions["inconclusive"]) / total,
        "outcomes": dict(predictions), "seconds": elapsed, "incorrect_statuses": incorrect,
    }


if __name__ == "__main__":
    report = run_benchmark()
    print(json.dumps(report, indent=2))
    raise SystemExit(bool(report["incorrect_statuses"]))
