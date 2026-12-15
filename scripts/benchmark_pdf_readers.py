"""Benchmark de leitura real em PDFs sintéticos, com verdade definida antes da extração."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image
import pymupdf
import zxingcpp

from app.domain.readers.barcode_reader import BarcodeReader
from app.domain.readers.ocr_reader import OcrReader
from app.domain.services.financial_reconciliation_service import FinancialReconciliationService


def _payment_code(cents, suffix):
    body = f"846{cents:011d}{suffix:029d}"
    weighted = [int(digit) * (2 if index % 2 == 0 else 1)
                for index, digit in enumerate(reversed(body))]
    digit = -sum(number // 10 + number % 10 for number in weighted) % 10
    return body[:3] + str(digit) + body[3:]


def _write_fixture(path, kind, content, total, offset, *, caption=None, caption_baseline=102):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=560, height=270)
        page.insert_text((35, 60), f"Total a pagar: R$ {total}", fontsize=22)
        if caption:
            page.insert_text((35 + offset + 13, caption_baseline), caption, fontsize=12.5, fontname="cour")
        if kind != "blank":
            if kind == "itf_other_page":
                page = pdf.new_page(width=560, height=270)
            symbol = zxingcpp.BarcodeFormat.QRCode if kind == "qr" else zxingcpp.BarcodeFormat.ITF
            barcode = zxingcpp.create_barcode(content, symbol)
            bitmap = Image.fromarray(zxingcpp.write_barcode_to_image(barcode, scale=4))
            buffer = BytesIO()
            bitmap.save(buffer, format="PNG")
            width = 108 if kind == "qr" else 420
            height = 108 if kind == "qr" else 60
            page.insert_image(pymupdf.Rect(35 + offset, 105, 35 + offset + width, 105 + height),
                              stream=buffer.getvalue(), keep_proportion=False)
        pdf.save(path)


def run_benchmark():
    fixtures = [("itf", 1234, 11), ("itf", 9876, 23), ("itf", 5432, 37),
                ("qr", 1234, 11), ("blank", 9876, 23), ("itf_other_page", 1234, 11),
                ("itf_invalid_dv", 1234, 11)]
    rows = []
    started = perf_counter()
    with TemporaryDirectory() as directory:
        for index, (kind, cents, suffix) in enumerate(fixtures, 1):
            code = _payment_code(cents, suffix)
            if kind == "itf_invalid_dv":
                code = code[:3] + str((int(code[3]) + 1) % 10) + code[4:]
            total = f"{cents // 100},{cents % 100:02d}"
            path = Path(directory) / f"fixture-{index}.pdf"
            _write_fixture(path, kind, code, total, suffix)
            barcodes = BarcodeReader().read(str(path))
            ocr = OcrReader().read(str(path))
            observed = FinancialReconciliationService().reconcile(
                barcodes=barcodes, native_text=None, ocr=ocr.document_ocr, ocr_text_boxes=ocr.text_boxes,
            )
            actual = {barcode.content for barcode in barcodes if barcode.format.upper() == "ITF"}
            expected = {code} if kind.startswith("itf") else set()
            compared = any({"ITF", "PRINTED"}.issubset(item.sources) for item in observed.comparisons)
            rows.append({
                "fixture": index, "kind": kind, "true_positives": len(actual & expected),
                "false_positives": len(actual - expected), "false_negatives": len(expected - actual),
                "same_page_comparison": compared,
                "context_expected": kind == "itf",
                "eligible_itf_amount": any(value.source == "ITF" for value in observed.values),
                "eligible_itf_expected": kind in {"itf", "itf_other_page"},
                "localized_total": any(
                    value.source == "PRINTED" and value.page_number == 1 and value.amount * 100 == cents
                    for value in observed.values
                ),
            })
    tp, fp, fn = (sum(row[key] for row in rows) for key in
                  ("true_positives", "false_positives", "false_negatives"))
    return {
        "cases": rows, "precision_itf": tp / (tp + fp) if tp + fp else None,
        "recall_itf": tp / (tp + fn) if tp + fn else None,
        "localized_total_coverage": sum(row["localized_total"] for row in rows) / len(rows),
        "context_correct": sum(row["same_page_comparison"] == row["context_expected"] for row in rows),
        "eligibility_correct": sum(row["eligible_itf_amount"] == row["eligible_itf_expected"] for row in rows),
        "seconds": perf_counter() - started,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
