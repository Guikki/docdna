"""Etapa 3: releituras locais reais (linha de OCR e recorte do ITF) em PDF gerado."""
from io import BytesIO
from pathlib import Path

import numpy
import pymupdf
import pytest
import zxingcpp
from PIL import Image

from app.config.settings import settings
from app.domain.readers.barcode_reader import BarcodeReader
from app.domain.readers.ocr_reader import OcrReader

ITF = "84680000006096900481000112943786092506903643"


def _has_tesseract() -> bool:
    return Path(str(getattr(settings, "TESSERACT_CMD", "") or "")).exists()


@pytest.mark.skipif(not _has_tesseract(), reason="Tesseract indisponível")
def test_read_line_relê_a_linha_e_devolve_caixas_em_pixels_2x(tmp_path):
    pdf = tmp_path / "linha.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=595, height=842)
        page.insert_text((100, 120), "21241-051 RIO DE JANEIRO - RJ", fontsize=11)
        document.save(pdf)
    # Linha em pontos ~ (100, 110)-(290, 123) → pixels OCR 2×.
    boxes = OcrReader(language="por").read_line(str(pdf), 1, (190, 210, 600, 255))
    text = " ".join(box.text for box in boxes)
    assert "21241-051" in text and "JANEIRO" in text
    assert all(180 <= box.left <= 600 and 200 <= box.top <= 255 for box in boxes)
    assert {box.region_bounds for box in boxes} == {(190, 210, 600, 255)}


@pytest.mark.skipif(not _has_tesseract(), reason="Tesseract indisponível")
def test_read_line_com_alfabeto_restrito(tmp_path):
    pdf = tmp_path / "data.pdf"
    with pymupdf.open() as document:
        document.new_page().insert_text((100, 120), "27/08/2026", fontsize=12)
        document.save(pdf)
    boxes = OcrReader(language="por").read_line(str(pdf), 1, (190, 208, 360, 252), "0123456789/-")
    assert set("".join(box.text for box in boxes)) <= set("0123456789/-")


def test_read_line_pagina_inexistente_nao_le(tmp_path):
    pdf = tmp_path / "vazio.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.save(pdf)
    assert OcrReader().read_line(str(pdf), 2, (0, 0, 10, 10)) == []


def test_reread_region_le_o_itf_em_outras_escalas(tmp_path):
    symbol = zxingcpp.create_barcode(ITF, zxingcpp.BarcodeFormat.ITF)
    image = numpy.asarray(zxingcpp.write_barcode_to_image(symbol, scale=3))
    buffer = BytesIO()
    Image.fromarray(image).save(buffer, format="PNG")
    pdf = tmp_path / "itf.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(40, 600, 500, 660), stream=buffer.getvalue())
        document.save(pdf)
    reads = BarcodeReader().reread_region(str(pdf), 1, (40, 600, 460, 60))
    assert {read["scale"] for read in reads} == {2.0, 4.0}
    assert {read["content"] for read in reads} == {ITF}
    assert all(read["page_number"] == 1 and len(read["clip_pdf"]) == 4 for read in reads)


def test_reread_region_sem_caixa_nao_le():
    assert BarcodeReader().reread_region("inexistente.pdf", 1, None) == []
