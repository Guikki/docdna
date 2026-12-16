"""Etapa 3: campos cadastrais da fatura, cada um com página, caixa, fonte e status."""
from types import SimpleNamespace

from app.domain.services.invoice_field_extractor import InvoiceFieldExtractor


def words(text, y, *, x=100, conf=94, h=10, page=1):
    boxes, left = [], x
    for word in text.split():
        width = 7 * len(word)
        boxes.append(SimpleNamespace(text=word, page_number=page, confidence=conf, left=left,
                                     top=y, width=width, height=h))
        left += width + 6
    return boxes


def invoice(*, cep_line="45807-000 SANTA CRUZ CABRALIA - BA", cep_conf=92, ie_conf=94, due_conf=96):
    return [
        *words("Av. Getúlio Vargas, 348 A - Centro, Porto Seguro - BA, 45810-000", 60, x=280),
        *words("LE: 77452443", 75, x=280, conf=ie_conf),
        *words("IARA SILVA PELEGRINE", 180, x=190),
        *words("AV BRASIL 10", 194, x=190),
        *words(cep_line, 208, x=190, conf=cep_conf),
        *words("MÊS REFERÊNCIA: 07/2026", 240, x=780),
        *words("DATA DE EMISSÃO: 12/08/2026", 254, x=780),
        *words("VENCIMENTO VALOR A PAGAR (R$)", 268, x=780),
        *words("27/08/2026", 283, x=780, conf=due_conf, h=18),
        *words("Tel. Celular: 73-98849-4558", 320, x=100),
        *words("t IARA SILVA PELEGRINE", 1380, x=100),
    ]


def test_extrai_campos_com_origem():
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=invoice())
    expected = {
        "holder": "IARA SILVA PELEGRINE", "holder_city": "SANTA CRUZ CABRALIA", "holder_uf": "BA",
        "holder_cep": "45807-000", "store_city": "Porto Seguro", "store_uf": "BA",
        "state_registration": "77452443", "reference_month": "07/2026", "issue_date": "12/08/2026",
        "due_date": "27/08/2026", "phone": "73-98849-4558",
    }
    assert {kind: fields[kind]["value"] for kind in expected} == expected
    for kind in expected:
        record = fields[kind]
        assert record["page_number"] == 1 and len(record["bounds_ocr"]) == 4, kind
        assert record["status"] == "CONFIRMED", kind
    # A caixa aponta para o valor, não para o rótulo.
    assert fields["phone"]["bounds_ocr"][0] > 100 + 7 * len("Celular:")


def test_titular_confirmado_por_repeticao_no_canhoto():
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=invoice())
    assert "repetido" in fields["holder"]["confirmation"]


def test_baixa_confianca_sem_releitura_fica_inconclusiva():
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=invoice(ie_conf=60))
    assert fields["state_registration"]["value"] == "77452443"
    assert fields["state_registration"]["status"] == "INCONCLUSIVE"


def test_texto_nativo_confirma_leitura_de_baixa_confianca():
    native = SimpleNamespace(content="... I.E.: 77452443 CNPJ ...")
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=invoice(ie_conf=60), native_text=native)
    assert fields["state_registration"]["status"] == "CONFIRMED"
    assert fields["state_registration"]["native_confirmed"] is True


def _reader(text, conf=90):
    calls = []

    def read(page, bounds, charset=None, scale=None):
        calls.append((page, bounds, charset, scale))
        left, top = bounds[0] + 5, bounds[1] + 5
        return words(text, top, x=left, conf=conf)
    read.calls = calls
    return read


def test_releitura_local_igual_confirma_e_preserva_a_primeira_leitura():
    reader = _reader("LE: 77452443", conf=88)
    fields = InvoiceFieldExtractor(line_reader=reader).extract(ocr_text_boxes=invoice(ie_conf=60))
    record = fields["state_registration"]
    assert record["status"] == "CONFIRMED" and record["source"] == "OCR_LINE"
    assert [r["source"] for r in record["readings"]] == ["OCR_BOX", "OCR_LINE"]
    assert record["readings"][0]["confidence"] == 60


def test_releitura_local_divergente_e_confiavel_torna_ambiguo():
    reader = _reader("LE: 77452448", conf=88)
    fields = InvoiceFieldExtractor(line_reader=reader).extract(ocr_text_boxes=invoice(ie_conf=60))
    record = fields["state_registration"]
    assert record["status"] == "AMBIGUOUS" and record["value"] == "77452443"
    assert {r["value"] for r in record["readings"]} == {"77452443", "77452448"}


def test_releitura_divergente_de_baixa_confianca_nao_cria_ambiguidade():
    reader = _reader("LE: 77452448", conf=40)
    fields = InvoiceFieldExtractor(line_reader=reader).extract(ocr_text_boxes=invoice(ie_conf=60))
    assert fields["state_registration"]["status"] == "INCONCLUSIVE"


def test_mesmo_valor_em_outra_posicao_confirma():
    boxes = invoice(due_conf=70) + words("Vencimento Total a Pagar", 1360, x=760) + words("27/08/2026 109,90", 1395, x=760)
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=boxes)
    record = fields["due_date"]
    assert record["status"] == "CONFIRMED"
    assert record["corroboration"]["bounds_ocr"][1] == 1395


def test_linha_de_cep_ilegivel_e_relida_a_partir_da_margem_do_bloco():
    reader = _reader("21241-051 RIO DE JANEIRO - RJ", conf=93)
    boxes = invoice(cep_line="SE SaNEIRO - RJ", cep_conf=10)
    fields = InvoiceFieldExtractor(line_reader=reader).extract(ocr_text_boxes=boxes)
    assert fields["holder_city"]["value"] == "RIO DE JANEIRO"
    assert fields["holder_uf"]["value"] == "RJ"
    assert fields["holder_city"]["source"] == "OCR_LINE"
    # O recorte começa na margem esquerda do bloco (nome do titular).
    assert min(call[1][0] for call in reader.calls) <= 190


def test_hifen_no_meio_da_linha_nao_quebra_o_endereco_da_loja():
    boxes = words("Av. Visc. de Taunay, 2023 Ronda, Ponta Grossa", 164, x=280)
    boxes.append(SimpleNamespace(text="-", page_number=1, confidence=93, left=630, top=153, width=6, height=31))
    boxes += words("PR, 84051-959", 164, x=645)
    fields = InvoiceFieldExtractor().extract(ocr_text_boxes=boxes)
    assert fields["store_city"]["value"] == "Ponta Grossa" and fields["store_uf"]["value"] == "PR"


def test_sem_leitura_nao_ha_campo():
    assert InvoiceFieldExtractor().extract(ocr_text_boxes=[]) == {}
