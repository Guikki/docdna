from types import SimpleNamespace as NS

import pytest

from app.domain.readers.printed_numeric_line_reader import PrintedNumericLineReader
from app.domain.services.document_identifier_service import DocumentIdentifierService
from app.domain.rules.numeric_line_validator import NumericLineValidator
from app.domain.models.printed_numeric_line import PrintedNumericLine
from app.domain.comparators.duplicate_itf_different_numeric_line_comparator import DuplicateItfDifferentNumericLineComparator
from app.domain.services.numeric_line_forensic_element_adapter import NumericLineForensicElementAdapter
from app.domain.services.barcode_numeric_line_candidate_selector import BarcodeNumericLineCandidateSelector
from app.domain.services.forensic_element_catalog import ForensicElementCatalog
from uuid import uuid4


def _box(text, x, y, *, page=1):
    return NS(text=text, left=x, top=y, width=110, height=12,
              page_number=page, confidence=95)


def _read(boxes, text):
    return PrintedNumericLineReader().read(
        NS(content=""), NS(content=text), ocr_text_boxes=boxes,
    )


@pytest.mark.parametrize("values,labels", [
    (("123456789012", "00001234567890", "00009876543210"),
     ("Débito Automático", "Nº da Conta", "Nº da Fatura")),
        (("123456789012", "000012345678901", "000098765432109"),
         ("Débito Automático", "Nº da Conta", "Nº da Fatura")),
    (("812345678901", "234567890123", "345678901234", "456789012345"),
     ("Débito Automático", "Nº da Conta", "Nº da Fatura", "Código Cliente")),
])
def test_labeled_cells_are_preserved_as_observation_but_not_payment_candidate(values, labels):
    boxes = [
        _box(label, 100 + i * 160, 100)
        for i, label in enumerate(labels)
    ] + [_box(value, 100 + i * 160, 125) for i, value in enumerate(values)]
    [line] = _read(boxes, " ".join(values))
    assert line.normalized_content == "".join(values)
    assert line.raw_content == " ".join(values)
    assert getattr(line, "contextual_kind", "unclassified") == "concatenated_fields"
    assert line.contextual_metadata["page_number"] == 1
    assert len({f["kind"] for f in line.contextual_metadata["fields"]}) == len(values)
    assert NumericLineValidator().validate(line).status.value == "not_applicable"


@pytest.mark.parametrize("mode", ["no_labels", "different_pages", "different_rows", "rotated"])
def test_numeric_groups_without_unambiguous_field_geometry_remain_candidates(mode):
    values = ("123456789012", "234567890123", "345678901234", "456789012345")
    boxes = [_box(v, 100 + i * 160, 125, page=(i + 1 if mode == "different_pages" else 1))
             for i, v in enumerate(values)]
    if mode != "no_labels":
        boxes += [_box("Nº da Conta", 100, 100),
                  _box("Nº da Fatura", 260, 25 if mode == "different_rows" else 100)]
    if mode == "rotated":
        for box in boxes:
            box.left, box.top = box.top, box.left
    lines = _read(boxes, " ".join(values))
    assert all(getattr(line, "contextual_kind", "unclassified") != "concatenated_fields"
               for line in lines)


def test_stacked_identifier_exposes_value_region_separately_from_label():
    [item] = DocumentIdentifierService().extract(ocr_text_boxes=[
        _box("Nº da Fatura", 100, 100), _box("00001234567890", 100, 125),
    ])
    assert item["value_region"] == {"left": 100.0, "top": 125.0,
                                    "width": 110.0, "height": 12.0}
    assert item["coordinate_system"] == "ocr_pixels"


def test_proven_fields_do_not_enter_payment_validation_or_either_comparison_path():
    line = PrintedNumericLine(1, "ocr", "8" * 48, "8" * 48, 48,
                              contextual_kind="concatenated_fields")
    validation = NumericLineValidator().validate(line)
    assert validation.status.value == "not_applicable"
    assert validation.validation_method is None
    assert "posicional" in validation.message
    comparator = DuplicateItfDifferentNumericLineComparator()
    assert comparator._extract_numeric_lines({"printed_numeric_lines": [line]}) == []
    aid = uuid4()
    elements = NumericLineForensicElementAdapter().build(
        document_id=aid, lines=[line], validations=[validation],
    )
    catalog = ForensicElementCatalog()
    for element in elements:
        catalog.add(element)
    assert any(e.value == line.raw_content for e in elements)
    assert BarcodeNumericLineCandidateSelector()._numeric_lines_for_document(
        catalog=catalog, document_id=aid,
    ) == ((), ())


def test_native_stacked_fields_reuse_existing_extractor_and_preserve_pdf_coordinates():
    def span(text, x, y):
        return NS(text=text, page_number=2,
                  bounding_box=NS(left=x, top=y, right=x + 100, bottom=y + 10))
    document = NS(pages=[NS(number=2, text_spans=[
        span("Débito Automático", 50, 100), span("Nº da Fatura", 220, 100),
        span("12345678901-2", 50, 120), span("00001234567890", 220, 120),
    ])])
    items = DocumentIdentifierService().extract(normalized_document=document)
    assert {i["kind"] for i in items} == {"automatic_debit", "invoice"}
    for item in items:
        assert item["source"] == "NATIVE_SPAN"
        assert item["page_number"] == 2
        assert item["confidence"] is None
        assert item["coordinate_system"] == "pdf_points"
        assert item["value_region"]["top"] == 120


@pytest.mark.parametrize("digits", [
    "00190500954014481606906809350314337370000000100",
    "846800000065096900481001011294378606925069036430",
])
def test_existing_valid_payment_lines_are_not_retyped_by_length_or_grouping(digits):
    boxes = [_box(digits[i:i + 12], 100 + i * 12, 125) for i in range(0, len(digits), 12)]
    [line] = _read(boxes, " ".join(b.text for b in boxes))
    assert line.contextual_kind == "unclassified"
    assert NumericLineValidator().validate(line).status.value == "valid"


def test_repeated_values_on_different_pages_do_not_receive_arbitrary_field_provenance():
    values = ("123456789012", "00001234567890", "00009876543210")
    boxes = [_box(v, 100 + i * 160, 125, page=page)
             for page in (1, 2) for i, v in enumerate(values)]
    boxes += [_box("Nº da Conta", 260, 100), _box("Nº da Fatura", 420, 100)]
    lines = _read(boxes, "\n".join([" ".join(values)] * 2))
    assert len(lines) == 2
    assert all(line.contextual_kind == "unclassified" for line in lines)


def test_low_confidence_field_labels_do_not_suppress_numeric_candidate():
    values = ("123456789012", "00001234567890", "00009876543210")
    boxes = [_box(v, 100 + i * 160, 125) for i, v in enumerate(values)]
    labels = [_box("Nº da Conta", 260, 100), _box("Nº da Fatura", 420, 100)]
    for label in labels:
        label.confidence = 20
    [line] = _read(boxes + labels, " ".join(values))
    assert line.contextual_kind == "unclassified"


def test_ambiguous_and_weak_local_fields_do_not_retype_a_40_digit_observation():
    values = ("123456789012", "00001234567890", "00009876543210")
    labels = ("Débito Automático", "Nº da Conta", "Nº da Fatura")
    boxes = [_box(v, 100 + i * 160, 125) for i, v in enumerate(values)]
    fields = DocumentIdentifierService().extract(ocr_text_boxes=boxes + [
        _box(label, 100 + i * 160, 100) for i, label in enumerate(labels)
    ])
    for field in fields:
        if field["kind"] == "automatic_debit":
            field.update(reading_status="AMBIGUOUS", reading_conflict=True)
        if field["kind"] == "account":
            field["confidence"] = 79
    [line] = PrintedNumericLineReader().read(
        NS(content=""), NS(content=" ".join(values)), ocr_text_boxes=boxes,
        identifier_observations=fields,
    )
    assert line.digit_count == 40
    assert line.contextual_kind == "unclassified"
    assert NumericLineValidator().validate(line).status.value == "inconclusive"


def test_native_numeric_observation_uses_native_geometry_not_ocr_boxes():
    values = ("123456789012", "00001234567890", "00009876543210")
    spans = []
    for i, (label, value) in enumerate(zip(
        ("Débito Automático", "Nº da Conta", "Nº da Fatura"), values,
    )):
        for text, y in ((label, 50), (value, 65)):
            spans.append(NS(text=text, page_number=1,
                            bounding_box=NS(left=50+i*100, top=y, right=130+i*100, bottom=y+8)))
    document = NS(pages=[NS(number=1, text_spans=spans)])
    fields = DocumentIdentifierService().extract(normalized_document=document)
    [line] = PrintedNumericLineReader().read(
        NS(content=" ".join(values)), NS(content=""),
        identifier_observations=fields, normalized_document=document,
    )
    assert line.source == "native_text"
    assert line.contextual_kind == "concatenated_fields"
    assert line.contextual_metadata["coordinate_system"] == "pdf_points"


# ---- Rótulos acima como sinal independente da confiança dos dígitos --------
_IDS_VALUES = ("38175092647-8", "00006184673258", "00006184273586", "07/2026")
_IDS_LABELS = ("Cód. Débito Automático", "Nº da Conta", "Nº da Fatura", "Mês Referência")
_LINE = ("835271604927", "490638172754", "217954806473", "963407251884")


def _ids_layout(*, label_y=1452, values_y=1469, line_y=1523, label_confidence=95):
    boxes = [_box(label, 100 + i * 160, label_y) for i, label in enumerate(_IDS_LABELS)]
    for box in boxes:
        box.height, box.confidence = 9, label_confidence
    boxes += [_box(value, 100 + i * 160, values_y) for i, value in enumerate(_IDS_VALUES)]
    boxes += [_box(block, 100 + i * 160, line_y) for i, block in enumerate(_LINE)]
    return boxes


def _read_without_identifiers(boxes, text):
    # Identificadores ilegíveis: nenhuma observação confirmada para cruzar.
    return PrintedNumericLineReader().read(NS(content=""), NS(content=text), ocr_text_boxes=boxes,
                                           identifier_observations=[])


def _by_digits(lines):
    return {line.normalized_content: line for line in lines}


def test_rotulos_acima_classificam_mesmo_com_identificadores_ilegiveis():
    text = " ".join(_IDS_VALUES) + "\n" + " ".join(_LINE)
    lines = _by_digits(_read_without_identifiers(_ids_layout(), text))
    ids_line = next(line for digits, line in lines.items() if digits.startswith("38175092647"))
    assert ids_line.contextual_kind == "concatenated_fields"
    meta = ids_line.contextual_metadata
    assert meta["signals"] == ["identifier_labels_above"] and meta["fields"] == []
    assert {"Nº da Conta", "Nº da Fatura"} <= set(meta["label_row"]["labels"])
    assert meta["label_row"]["bounds_ocr_pixels"][1] == 1452
    assert "dv_separated_token_mixed_with_plain_blocks" in meta["format_signals"]
    assert "Nº da Conta" in meta["reason"]


def test_linha_digitavel_abaixo_da_faixa_de_identificadores_continua_candidata():
    text = " ".join(_IDS_VALUES) + "\n" + " ".join(_LINE)
    lines = _by_digits(_read_without_identifiers(_ids_layout(), text))
    payment = lines["".join(_LINE)]
    assert payment.contextual_kind != "concatenated_fields"


def test_linha_digitavel_com_faixa_de_valores_ilegivel_nao_herda_rotulos_distantes():
    # Sem a faixa de valores no OCR, os rótulos ficam 62 px acima da linha digitável.
    boxes = [b for b in _ids_layout() if b.text not in _IDS_VALUES]
    [line] = _read_without_identifiers(boxes, " ".join(_LINE))
    assert line.contextual_kind != "concatenated_fields"


def test_rotulos_com_confianca_baixa_nao_classificam():
    text = " ".join(_IDS_VALUES)
    lines = _read_without_identifiers(_ids_layout(label_confidence=60), text)
    assert all(line.contextual_kind != "concatenated_fields" for line in lines)


def test_formato_de_campo_cadastral_e_so_corroboracao():
    signals = PrintedNumericLineReader._identifier_format_signals
    assert signals("38175092647-8 00006184673258 00006184273586 07/2026") == [
        "dv_separated_token_mixed_with_plain_blocks", "date_token"]
    # Arrecadação impressa em 4 blocos "11 dígitos-DV" não gera sinal.
    assert signals("84680000006-5 09690048100-1 01129437860-6 92506903643-0") == []
    # Sozinho, sem rótulos nem identificadores, o formato não reclassifica.
    boxes = [_box(value, 100 + i * 160, 1469) for i, value in enumerate(_IDS_VALUES)]
    lines = _read_without_identifiers(boxes, " ".join(_IDS_VALUES))
    assert all(line.contextual_kind != "concatenated_fields" for line in lines)
