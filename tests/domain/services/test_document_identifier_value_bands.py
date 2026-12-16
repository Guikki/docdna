"""Etapa 3: faixa de valores do canhoto (D10), supersessão e formato impresso do débito."""
from types import SimpleNamespace

from app.domain.services.document_identifier_service import DocumentIdentifierService


def box(text, x, y, *, w=80, h=12, conf=94, page=1, region=None):
    return SimpleNamespace(text=text, page_number=page, confidence=conf, left=x, top=y,
                           width=w, height=h, region_bounds=region)


def label_row(y=1400, inflated=False):
    boxes = [
        box("Cód.", 100, y, w=30), box("Débito", 135, y, w=45, h=28 if inflated else 12),
        box("Automático", 185, y, w=70),
        box("Nº", 400, y, w=15), box("da", 420, y, w=15), box("Conta", 440, y, w=40),
        box("Nº", 600, y, w=15), box("da", 620, y, w=15), box("Fatura", 640, y, w=45),
    ]
    return boxes


def test_faixa_fica_logo_abaixo_da_fileira_de_rotulos():
    [band] = DocumentIdentifierService().propose_value_bands(label_row())
    left, top, right, bottom = band["bounds_ocr_pixels"]
    assert band["kinds"] == ["account", "automatic_debit", "invoice"]
    # Começa abaixo da base dos rótulos (1400 + 12) e não alcança a linha seguinte longe.
    assert 1412 < top < 1420 and bottom < 1450
    assert left < 100 and right > 685


def test_caixa_inflada_nao_desloca_a_faixa():
    service = DocumentIdentifierService()
    [clean] = service.propose_value_bands(label_row())
    [inflated] = service.propose_value_bands(label_row(inflated=True))
    assert clean["bounds_ocr_pixels"][1:] == inflated["bounds_ocr_pixels"][1:]


def test_fileira_com_valores_na_mesma_linha_nao_e_canhoto():
    row = [box("Nº", 400, 150, w=15), box("da", 420, 150, w=15), box("Conta:", 440, 150, w=40),
           box("00006184673258", 500, 150, w=120), box("Fatura", 640, 150, w=45)]
    assert DocumentIdentifierService().propose_value_bands(row) == []


def test_valores_da_faixa_viram_leituras_ocr_cell_por_coluna():
    service = DocumentIdentifierService()
    [band] = service.propose_value_bands(label_row())
    region = tuple(band["bounds_ocr_pixels"])
    values = [box("38175092647-8", 100, 1420, w=110, conf=89, region=region),
              box("00006184673258", 400, 1420, w=120, conf=92, region=region),
              box("00006184273586", 600, 1420, w=120, conf=90, region=region)]
    found = {item["kind"]: item for item in service.extract_value_bands([band], values)}
    assert found["automatic_debit"]["value"] == "381750926478"
    assert found["account"]["value"] == "00006184673258"
    assert found["invoice"]["value"] == "00006184273586"
    assert {item["source"] for item in found.values()} == {"OCR_CELL"}
    assert found["account"]["confidence"] == 92
    assert found["account"]["ocr_configuration"]["band_bounds_ocr_pixels"] == region


def test_leitura_da_faixa_substitui_releitura_de_regiao_do_mesmo_campo():
    service = DocumentIdentifierService()
    location = {"page_number": 1, "value_region": {"left": 100, "top": 1420, "width": 110, "height": 12}}
    region = {"kind": "automatic_debit", "value": "3817509420678", "source": "OCR_REGION",
              "confidence": 59.0, **location}
    other = {"kind": "account", "value": "00006184273589", "source": "OCR_BOX", "confidence": 92.0,
             "page_number": 1, "value_region": {"left": 400, "top": 100, "width": 120, "height": 12}}
    band = {"kind": "automatic_debit", "value": "381750942678", "source": "OCR_CELL",
            "confidence": 89.0, **location}
    result = service.supersede_region_readings([region, other], [band])
    assert [item["source"] for item in result] == ["OCR_BOX", "OCR_CELL"]
    [superseded] = band["superseded_readings"]
    assert superseded["value"] == "3817509420678" and superseded["source"] == "OCR_REGION"


def test_campos_sem_leitura_confiavel_sao_os_unicos_escalonados():
    service = DocumentIdentifierService()
    weak = service.kinds_without_reliable_reading([
        {"kind": "account", "value": "1", "source": "OCR_BOX", "confidence": 63.0},
        {"kind": "account", "value": "1", "source": "OCR_CELL", "confidence": 64.0},
        {"kind": "invoice", "value": "2", "source": "OCR_CELL", "confidence": 88.0},
        {"kind": "customer", "value": "3", "source": "NATIVE_SPAN", "confidence": None},
    ])
    assert weak == {"account"}


def _debit(raw, value="381750926478", source="OCR_CELL", confidence=90.0, left=100):
    return {"kind": "automatic_debit", "value": value, "raw_excerpt": raw, "source": source,
            "confidence": confidence, "page_number": 1,
            "value_region": {"left": left, "top": 1420, "width": 110, "height": 12}}


def test_debito_confirmado_preserva_forma_impressa_com_dv():
    [item] = DocumentIdentifierService().reconcile([_debit("Cód. Débito Automático 38175092647-8")])
    assert item["selection_status"] == "CONFIRMED"
    assert item["selected_value"] == "381750926478"  # comparação continua por dígitos
    assert item["formatted_value"] == "38175092647-8"


def test_sem_forma_impressa_unica_nao_ha_formatted_value():
    [item] = DocumentIdentifierService().reconcile([_debit("381750926478")])
    assert "formatted_value" not in item


def test_debito_ambiguo_nao_recebe_formato():
    items = DocumentIdentifierService().reconcile([
        _debit("38175096247-7", value="381750962477", confidence=85.0),
        _debit("38175096241-7", value="381750962417", source="OCR_BOX", confidence=82.0, left=600),
    ])
    assert {item["selection_status"] for item in items} == {"AMBIGUOUS"}
    assert all("formatted_value" not in item for item in items)
