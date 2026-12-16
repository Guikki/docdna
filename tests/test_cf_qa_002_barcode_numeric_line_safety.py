"""Cenários de segurança complementares para a correção do comparador."""
from dataclasses import replace
from types import SimpleNamespace
import pytest
from openpyxl import Workbook
from app.domain.detectors.barcode_numeric_line_detector import BarcodeNumericLineDetector
from app.domain.models.barcode_line_comparison import BarcodeLineComparisonStatus as Status
from app.domain.models.numeric_line_validation import NumericLineValidationStatus
from app.domain.models.ocr_text_box import OcrTextBox
from app.domain.readers.ocr_reader import OcrReader
from app.domain.rules.numeric_line_converter import NumericLineConverter
from app.domain.rules.numeric_line_validator import NumericLineValidator
from app.domain.services.batch_excel_export_service import BatchExcelExportService
from app.frontend.exports.batch_export_view_builder import BatchExportViewBuilder
from app.frontend.view_models.analysis_view_builder import AnalysisViewBuilder

ITF_VIVO = "84680000006096900481000112943786092506903643"
LINHA_VIVO_CORRESPONDENTE = "846800000065096900481001011294378606925069036430"

def _linha_validada():
    linha = SimpleNamespace(line_index=1, normalized_content=LINHA_VIVO_CORRESPONDENTE)
    validacao = NumericLineValidator().validate(linha)
    assert validacao.status == NumericLineValidationStatus.VALID
    assert NumericLineConverter().convert_to_barcode(validacao) == ITF_VIVO
    return validacao

def _codigo(*, conteudo, pagina, formato="ITF"):
    code = _positioned_code(conteudo, 1)
    code.page_number = code.location.page_number = pagina
    code.format = formato
    return code

def _ctx(codigos, locais=None, validations=None):
    return SimpleNamespace(
        numeric_line_validations=validations if validations is not None else [_linha_validada()],
        numeric_line_locations=locais or [],
        barcodes=codigos,
    )

def _loc(pagina=1):
    return _trusted_line(page_number=pagina)

def test_sem_localizacao_nao_fabrica_correspondencia():
    [c] = BarcodeNumericLineDetector().compare(_ctx([_codigo(conteudo=ITF_VIVO,pagina=1)]))
    assert c.status is Status.INCONCLUSIVE
    assert c.barcode_index is None

def test_multiplos_itfs_diferentes_na_pagina_nao_fabricam_pareamento():
    codigos=[_codigo(conteudo=ITF_VIVO, pagina=1),
             SimpleNamespace(barcode_index=2,page_number=1, format="ITF", content=ITF_VIVO[:-1]+"2")]
    [c] = BarcodeNumericLineDetector().compare(_ctx(codigos, [_loc(1)]))
    assert c.status is Status.INCONCLUSIVE

def test_varias_copias_do_mesmo_itf_na_pagina_permitem_comparar_conteudo():
    codigos=[_codigo(conteudo=ITF_VIVO,pagina=1),
             SimpleNamespace(barcode_index=2,page_number=1,format="ITF",content=ITF_VIVO)]
    [c] = BarcodeNumericLineDetector().compare(_ctx(codigos, [_loc(1)]))
    assert c.status is Status.MATCH

def test_mesma_pagina_uma_linha_valida_um_itf_diferente_sem_vinculo():
    [c] = BarcodeNumericLineDetector().compare(_ctx(
        [_codigo(conteudo=ITF_VIVO[:-1]+"2",pagina=1)], [_loc(1)]))
    assert c.status is Status.INCONCLUSIVE

def test_qr_numerico_identico_a_linha_nao_confirmara_match():
    [c] = BarcodeNumericLineDetector().compare(_ctx(
        [_codigo(conteudo=ITF_VIVO,pagina=1,formato="QRCode")], [_loc(1)]))
    assert c.status is Status.INCONCLUSIVE

def test_localizacoes_conflitantes_nao_escolhem_pagina():
    [c] = BarcodeNumericLineDetector().compare(_ctx(
        [_codigo(conteudo=ITF_VIVO,pagina=1)], [_loc(1),_loc(2)]))
    assert c.status is Status.INCONCLUSIVE

def test_sem_codigos_itf_na_mesma_pagina_e_inconclusive():
    [c] = BarcodeNumericLineDetector().compare(_ctx(
        [_codigo(conteudo=ITF_VIVO,pagina=2)], [_loc(1)]))
    assert c.status is Status.INCONCLUSIVE

def test_codigo_de_44_digitos_de_outro_formato_nao_fundamenta_mismatch():
    [c] = BarcodeNumericLineDetector().compare(_ctx(
        [_codigo(conteudo="2"*44,pagina=1, formato="Code128")], [_loc(1)]))
    assert c.status is Status.INCONCLUSIVE


def _positioned_code(content, index, *, x=50, y=135):
    location = SimpleNamespace(page_number=1, bounding_box=SimpleNamespace(x=x, y=y, width=210, height=25))
    return SimpleNamespace(barcode_index=index, page_number=1, format="ITF", content=content,
                           location=location)


def _trusted_line(**changes):
    fields = dict(line_index=1, page_number=1, located=True, left=95, top=220,
                  width=420, height=15, confidence=95,
                  matched_content=LINHA_VIVO_CORRESPONDENTE)
    return SimpleNamespace(**(fields | changes))


def test_itfs_distintos_sao_resolvidos_por_conteudo_e_posicao_exclusiva():
    far = _positioned_code(ITF_VIVO[:-1] + "2", 1, y=450)
    near = _positioned_code(ITF_VIVO, 2)
    [comparison] = BarcodeNumericLineDetector().compare(_ctx([far, near], [_trusted_line()]))
    assert comparison.status is Status.MATCH
    assert comparison.barcode_index == 2
    assert "vínculo visual" in comparison.message


@pytest.mark.parametrize("case", ["two_near", "missing_rectangle", "match_far", "weak_ocr", "duplicate_location"])
def test_geometria_insuficiente_nao_escolhe_itf_por_conteudo(case):
    match = _positioned_code(ITF_VIVO, 1, y=450 if case == "match_far" else 135)
    other = _positioned_code(ITF_VIVO[:-1] + "2", 2, y=135 if case in {"two_near", "match_far"} else 450)
    if case == "missing_rectangle":
        other.location = None
    locations = [_trusted_line(confidence=30 if case == "weak_ocr" else 95)]
    if case == "duplicate_location":
        locations.append(_trusted_line(top=600))
    [comparison] = BarcodeNumericLineDetector().compare(_ctx([match, other], locations))
    assert comparison.status is Status.INCONCLUSIVE
    assert comparison.barcode_index is None


@pytest.mark.parametrize("content, contextual_kind, reason, expected", [
    ("1" * 42, "concatenated_fields", "concatenados por evidência posicional", Status.NOT_APPLICABLE),
    ("1" * 40, "concatenated_fields", "concatenados por evidência posicional", Status.NOT_APPLICABLE),
    ("835" + "1" * 45, None, "não existe no padrão", Status.INCONCLUSIVE),
    ("1" * 48, None, "não inicia com 8", Status.INCONCLUSIVE),
    ("1" * 40, None, "Comprimento de 40 dígitos", Status.INCONCLUSIVE),
])
def test_propaga_causa_estrutural_mesmo_com_itf_proximo(content, contextual_kind, reason, expected):
    validation = NumericLineValidator().validate(SimpleNamespace(
        line_index=1, normalized_content=content, contextual_kind=contextual_kind,
    ))
    [comparison] = BarcodeNumericLineDetector().compare(_ctx(
        [_positioned_code(ITF_VIVO, 1)], [_trusted_line(matched_content=content)], [validation],
    ))
    assert comparison.status is expected
    assert comparison.barcode_index is None
    assert reason in comparison.message


@pytest.mark.parametrize("case, expected", [
    ("valid", Status.MISMATCH),
    ("different_region", Status.MISMATCH),
    # Só o DV de um bloco difere: distância 0 nas 44 posições, logo não há
    # divergência de conteúdo a confirmar (permanece observada).
    ("invalid_block_dv", Status.OBSERVED_MISMATCH),
    # Leitura integral + ITF íntegro + distância ≥ 1: confirmada (Etapa 1, S3).
    ("unknown_reference_with_printed_blocks", Status.MISMATCH),
    ("unknown_reference_visual_caption", Status.MISMATCH),
    ("unknown_reference_loose_caption", Status.INCONCLUSIVE),
    ("unknown_reference_without_printed_blocks", Status.INCONCLUSIVE),
    ("weak_ocr", Status.INCONCLUSIVE),
    ("weak_token", Status.INCONCLUSIVE),
    ("without_label", Status.INCONCLUSIVE),
    ("two_codes", Status.INCONCLUSIVE),
    ("other_page", Status.INCONCLUSIVE),
    ("short_itf", Status.INCONCLUSIVE),
    ("ocr_alternative", Status.INCONCLUSIVE),
    ("other_layout", Status.INCONCLUSIVE),
])
def test_collection_comparison_requires_trusted_link(case, expected):
    validator = NumericLineValidator()
    other = ITF_VIVO[:-1] + "2"
    dv = validator._modulo_10(other[:3] + other[4:])
    other = other[:3] + str(dv) + other[4:]
    content = LINHA_VIVO_CORRESPONDENTE
    if case == "invalid_block_dv":
        content = content[:11] + "0" + content[12:]
    if case.startswith("unknown_reference"):
        content = content[:2] + "5" + content[3:]
    if case == "other_layout":
        content = "00190000000000000000000000000000000000000000000"
    validation = validator.validate(SimpleNamespace(line_index=1, normalized_content=content))
    # Neste cenário só o DV impresso difere. Os 44 dígitos de dados coincidem.
    barcode = _positioned_code(other if case in {"valid", "different_region"} else ITF_VIVO, 1)
    if case == "short_itf":
        barcode.content = barcode.content[:-2]
    if case == "other_page":
        barcode.page_number = 2
        barcode.location.page_number = 2
    barcodes = [barcode]
    if case == "two_codes":
        barcodes.append(_positioned_code(other, 2, y=160))
    locations = [_trusted_line(matched_content=content, confidence=25 if case == "weak_ocr" else 95)]
    if case == "ocr_alternative":
        locations.append(_trusted_line(line_index=2, matched_content=other))
    if case == "different_region":
        locations.append(_trusted_line(line_index=2, matched_content=other, top=185))
    ctx = _ctx(barcodes, locations, [validation])
    ctx.sha256 = "a" * 64
    if case in {
        "unknown_reference_with_printed_blocks", "unknown_reference_visual_caption",
        "unknown_reference_loose_caption",
    }:
        ctx.printed_numeric_lines = [SimpleNamespace(
            line_index=1, source="ocr", raw_content=" ".join(content[i:i + 12] for i in range(0, 48, 12)),
        )]
    if case == "unknown_reference_visual_caption":
        locations[0].width = 400
        barcodes[0] = _positioned_code(ITF_VIVO, 1, x=45, y=125)
    if case == "weak_token":
        locations[0].minimum_token_confidence = 30
    ctx.ocr_text_boxes = [] if case in {
        "without_label", "unknown_reference_visual_caption", "unknown_reference_loose_caption",
    } else [
        SimpleNamespace(text="Linha digitável", page_number=1, left=95, top=198,
                        width=110, height=12, confidence=95),
    ]
    if case in {"weak_ocr", "weak_token", "without_label", "other_page", "short_itf", "ocr_alternative"}:
        # Evita que o controle negativo se torne um caso de igualdade de conteúdo.
        barcode.content = other if case != "short_itf" else other[:-2]
    [comparison] = BarcodeNumericLineDetector().compare(ctx)
    assert comparison.status is expected
    if case in {"invalid_block_dv", "unknown_reference_with_printed_blocks", "unknown_reference_visual_caption"}:
        # Regras FEBRABAN violadas são determinísticas: INVÁLIDA, nunca inconclusiva (D4).
        assert validation.status is NumericLineValidationStatus.INVALID
        assert comparison.converted_barcode is None
        assert comparison.detected_barcode == ITF_VIVO
        assert LINHA_VIVO_CORRESPONDENTE in comparison.message
        assert ctx.sha256 in comparison.provenance


def test_arrecadacao_com_quatro_dvs_de_bloco_validos_e_dv_geral_invalido():
    validator = NumericLineValidator()
    wrong_general_dv = ITF_VIVO[:3] + "9" + ITF_VIVO[4:]
    blocks = [wrong_general_dv[i:i + 11] for i in range(0, 44, 11)]
    content = "".join(block + str(validator._modulo_10(block)) for block in blocks)
    validation = validator.validate(SimpleNamespace(line_index=1, normalized_content=content))
    assert validation.status is NumericLineValidationStatus.INVALID
    assert validation.valid_check_digits == 4
    assert validation.total_check_digits == 5


@pytest.mark.parametrize(("prefix", "expected"), [
    ("5", Status.INCONCLUSIVE),
    ("8", Status.MISMATCH),
])
def test_native_corroboration_of_weak_ocr_cannot_override_collection_layout(monkeypatch, prefix, expected):
    content = prefix + "35" + LINHA_VIVO_CORRESPONDENTE[3:]
    line = SimpleNamespace(
        line_index=1, source="ocr", normalized_content=content,
        raw_content=" ".join(content[i:i + 12] for i in range(0, 48, 12)),
    )
    validation = NumericLineValidator().validate(line)
    location = _trusted_line(matched_content=content, width=400, confidence=22)
    context = _ctx([_positioned_code(ITF_VIVO, 1, x=45, y=125)], [location], [validation])
    context.printed_numeric_lines = [line]
    detector = BarcodeNumericLineDetector()
    monkeypatch.setattr(detector, "_native_line_corroborated", lambda *_: True)

    [comparison] = detector.compare(context)

    assert validation.status is NumericLineValidationStatus.INVALID
    assert comparison.status is expected
    assert comparison.detected_barcode == (ITF_VIVO if expected is Status.MISMATCH else None)


@pytest.mark.parametrize("prefix", ["8", "9", "4", "5"])
def test_legenda_integral_bem_posicionada_ainda_exige_padrao_comparavel(prefix):
    content = prefix + "35" + LINHA_VIVO_CORRESPONDENTE[3:]
    line = SimpleNamespace(
        line_index=1, source="native_text", normalized_content=content,
        raw_content=" ".join(content[i:i + 12] for i in range(0, 48, 12)),
    )
    validation = NumericLineValidator().validate(line)
    context = _ctx(
        [_positioned_code(ITF_VIVO, 1, x=45, y=125)],
        [_trusted_line(matched_content=content, width=400)],
        [validation],
    )
    context.printed_numeric_lines = [line]
    comparison, = BarcodeNumericLineDetector().compare(context)
    assert validation.status is NumericLineValidationStatus.INVALID
    assert comparison.status is (Status.MISMATCH if prefix == "8" else Status.INCONCLUSIVE)


@pytest.mark.parametrize(("case", "expected"), [
    ("caption", Status.MISMATCH),
    ("weak_token", Status.INCONCLUSIVE),
    ("other_page", Status.INCONCLUSIVE),
    ("two_itfs", Status.INCONCLUSIVE),
    ("distant", Status.INCONCLUSIVE),
    ("intervening_text", Status.INCONCLUSIVE),
    ("missing_block", Status.INCONCLUSIVE),
    ("invalid_itf", Status.INCONCLUSIVE),
    ("conflicting_reading", Status.INCONCLUSIVE),
    ("concatenated", Status.NOT_APPLICABLE),
    ("compatible", Status.MATCH),
])
def test_observational_comparison_of_verified_four_block_caption(case, expected):
    digits = LINHA_VIVO_CORRESPONDENTE
    if case != "compatible":
        digits = "9" + digits[1:]
    blocks = [digits[i:i + 12] for i in range(0, 48, 12)]
    line = SimpleNamespace(
        line_index=1, source="ocr", normalized_content=digits, raw_content=" ".join(blocks),
        contextual_kind="concatenated_fields" if case == "concatenated" else None,
    )
    validation = NumericLineValidator().validate(line)
    location = _trusted_line(matched_content=digits, width=390, minimum_token_confidence=95)
    barcode = _positioned_code(ITF_VIVO, 1, x=45, y=125)
    context = _ctx([barcode], [location], [validation])
    context.printed_numeric_lines = [line]
    context.ocr_text_boxes = [
        SimpleNamespace(text=block, page_number=1, left=95 + index * 102, top=220,
                        width=84, height=15, confidence=95)
        for index, block in enumerate(blocks)
    ]
    if case == "weak_token":
        context.ocr_text_boxes[1].confidence = 30
    if case == "other_page":
        barcode.page_number = barcode.location.page_number = 2
    if case == "two_itfs":
        context.barcodes.append(_positioned_code(ITF_VIVO, 2, x=48, y=126))
    if case == "distant":
        barcode.location.bounding_box.y += 40
    if case == "intervening_text":
        context.ocr_text_boxes.append(SimpleNamespace(
            text="Outra cobrança", page_number=1, left=120, top=237, width=95, height=12, confidence=95,
        ))
    if case == "missing_block":
        context.ocr_text_boxes.pop()
    if case == "invalid_itf":
        barcode.content = ITF_VIVO[:3] + str((int(ITF_VIVO[3]) + 1) % 10) + ITF_VIVO[4:]
    if case == "conflicting_reading":
        context.numeric_line_locations.append(_trusted_line(line_index=2))

    [comparison] = BarcodeNumericLineDetector().compare(context)

    assert comparison.status is expected
    if expected is Status.MISMATCH:
        assert validation.status is NumericLineValidationStatus.INVALID
        assert validation.violations[0] == "FIRST_DIGIT_NOT_8"
        assert comparison.converted_barcode is None
        assert comparison.detected_barcode == ITF_VIVO
        assert comparison.printed_numeric_line == digits


def test_excel_preserva_nove_razoes_sem_promover_decisao_financeira():
    cases = [
        ("1" * 40, "unresolved_numeric_sequence", "Comprimento de 40 dígitos"),
        *[(prefix + "1" * 47, "unresolved_numeric_sequence", "não inicia com 8")
          for prefix in "9455"],
        *[("1" * 42, "concatenated_fields", "concatenados por evidência posicional")] * 2,
        *[("835" + "1" * 45, "payment_line_candidate", "não existe no padrão")] * 2,
    ]
    validations = [
        NumericLineValidator().validate(SimpleNamespace(
            line_index=index, normalized_content=digits, contextual_kind=kind,
        ))
        for index, (digits, kind, _) in enumerate(cases, 1)
    ]
    comparisons = BarcodeNumericLineDetector().compare(_ctx([], validations=validations))
    presenter = AnalysisViewBuilder()
    records = BatchExportViewBuilder()._build_financial([{
        "id": "regression",
        "filename": "regression.pdf",
        "barcode_line_comparisons": [
            {
                "line_index": result.line_index,
                "printed_numeric_line": result.printed_numeric_line,
                "status": result.status.value,
                "status_label": presenter._translate_comparison_status(result.status.value),
                "message": result.message,
            }
            for result in comparisons
        ],
    }])
    sheet = Workbook().active
    BatchExcelExportService()._build_financial_sheet(sheet, {"financial": records})
    rows = list(sheet.values)[1:]
    assert len(rows) == 9
    for row, (digits, kind, reason) in zip(rows, cases, strict=True):
        assert row[5] == digits
        assert reason in row[13]
        assert row[7] == ("Não aplicável" if kind == "concatenated_fields" else "Comparação inconclusiva")
        assert row[11] is row[12] is None


@pytest.mark.parametrize("case", [
    "agree", "inflated_original_box", "staggered_blocks", "disagree", "weak_second_pass", "single_pass", "displaced_block",
    "extra_token", "wrong_page", "competing_itf", "invalid_dv", "intervening_text",
    "conflicting_location", "timeout", "leading_digit", "trailing_digit", "distant_digit",
])
def test_localized_ocr_requires_two_complete_reliable_positional_readings(monkeypatch, case):
    digits = "412345678901234567890123345678901234456789012345"
    blocks = [digits[i:i + 12] for i in range(0, 48, 12)]
    line = SimpleNamespace(
        line_index=1, source="ocr", normalized_content=digits, raw_content=" ".join(blocks),
    )
    validation = NumericLineValidator().validate(line)
    location = _trusted_line(matched_content=digits, width=390, confidence=40,
                             minimum_token_confidence=0.9)
    barcode = _positioned_code(ITF_VIVO, 1, x=45, y=125)
    context = _ctx([barcode], [location], [validation])
    context.saved_path = "synthetic-caption.pdf"
    context.printed_numeric_lines = [line]
    first = [OcrTextBox(1, block, 90, 95 + 102 * i, 220, 84, 15)
             for i, block in enumerate(blocks)]
    context.ocr_text_boxes = [replace(box, confidence=0.9 if i == 1 else 95)
                              for i, box in enumerate(first)]
    if case == "inflated_original_box":
        context.ocr_text_boxes[0] = replace(context.ocr_text_boxes[0], top=216, height=30)
        location.top, location.height = 216, 30
    if case == "staggered_blocks":
        context.ocr_text_boxes[0] = replace(context.ocr_text_boxes[0], top=208)
        location.top, location.height = 208, 27
    second = first.copy()
    if case == "disagree":
        second[1] = replace(second[1], text="0" + second[1].text[1:])
    if case == "weak_second_pass":
        second[1] = replace(second[1], confidence=79)
    if case == "displaced_block":
        second[1] = replace(second[1], left=second[1].left + 20)
    if case == "extra_token":
        second.append(replace(second[0], text="Total"))
    if case == "wrong_page":
        second[0] = replace(second[0], page_number=2)
    if case == "competing_itf":
        context.barcodes.append(_positioned_code(ITF_VIVO, 2, x=45, y=125))
    if case == "invalid_dv":
        wrong = (int(barcode.content[3]) + 1) % 10
        barcode.content = barcode.content[:3] + str(wrong) + barcode.content[4:]
    if case == "intervening_text":
        context.ocr_text_boxes.append(OcrTextBox(1, "Outro valor", 99, 120, 237, 100, 12))
    if case == "conflicting_location":
        context.numeric_line_locations.append(_trusted_line(line_index=2))
    if case in {"leading_digit", "trailing_digit", "distant_digit"}:
        left = {"leading_digit": 81, "trailing_digit": 491, "distant_digit": 20}[case]
        context.ocr_text_boxes.append(OcrTextBox(1, "9", 92, left, 220, 9, 15))

    calls = []

    def read_passes(reader, source, page, blocks, barcode_top):
        calls.append((source, page, blocks, barcode_top))
        if case == "timeout":
            raise RuntimeError("OCR timeout")
        return [first] if case == "single_pass" else [first, second]

    monkeypatch.setattr(OcrReader, "read_caption_passes", read_passes)
    detector = BarcodeNumericLineDetector()
    [comparison] = detector.compare(context)
    if case in {"competing_itf", "invalid_dv", "intervening_text", "conflicting_location",
                "staggered_blocks", "leading_digit", "trailing_digit"}:
        assert calls == []
    else:
        assert calls == [(context.saved_path, 1, tuple(
            (box.left, box.top, box.left + box.width, box.top + box.height)
            for box in context.ocr_text_boxes[:4]
        ), 250)]
    if case in {"agree", "inflated_original_box", "distant_digit"}:
        # Duas releituras completas com ≥ 80 por token atendem o critério (b) de
        # S3; a ressalva "mesmo motor" permanece na proveniência.
        assert comparison.status is Status.MISMATCH
        assert validation.status is NumericLineValidationStatus.INVALID
        assert comparison.converted_barcode is None
        assert "OCR por bloco 4× (PSM 8) e 5× (PSM 13)" in comparison.provenance
        assert "90/100 e 90/100" in comparison.provenance
        assert "mesmo motor, sujeito a repetir o mesmo erro de leitura" in comparison.provenance
        assert "Confiança OCR: 40" in comparison.provenance
        details = comparison.evidence_details
        assert details["page"] == 1
        assert details["ocr_confidence"] == 40
        assert details["ocr_minimum_confidence"] == 0.9
        assert details["itf_bounds_pdf"] == (45, 125, 210, 25)
        assert details["line_bounds_ocr"][:1] == (95,)
        [finding] = detector.analyze(context, comparisons=[comparison])
        assert finding.code == "BARCODE_LINE_MISMATCH"
        assert finding.severity.value == "high"
        assert finding.evidence_details == details
        assert comparison.printed_numeric_line in finding.description
        assert comparison.detected_barcode in finding.description
        assert comparison.provenance in finding.description
        assert details["reference"] in finding.description
        assert len(calls) == 1
    else:
        assert comparison.status is Status.INCONCLUSIVE
        assert comparison.detected_barcode is None
        assert comparison.evidence_details is None
