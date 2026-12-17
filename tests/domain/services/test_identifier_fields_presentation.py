"""Campos cadastrais lidos em sequência não podem parecer linha digitável na apresentação."""
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from PIL import Image

from app.domain.services.numeric_line_visual_evidence_builder import NumericLineVisualEvidenceBuilder
from app.frontend.view_models.analysis_view_builder import AnalysisViewBuilder

IDS = ("38175092647-8", "00006184673258", "00006184273586")


def _box(text, left, top=100):
    return SimpleNamespace(text=text, page_number=1, left=left, top=top, width=len(text) * 8, height=20,
                           confidence=95)


def _locate(monkeypatch, line):
    builder = NumericLineVisualEvidenceBuilder()
    calls = []
    monkeypatch.setattr(builder, "_render_annotated_page",
                        lambda **kw: calls.append(kw) or (Path("o.png"), Path("a.png")))
    boxes = [_box(value, 10 + i * 140) for i, value in enumerate(IDS)]
    return builder._locate_line(pdf_path="x.pdf", line=line, boxes=boxes, output_dir=Path(".")), calls


def _line(kind):
    digits = "".join(c for c in " ".join(IDS) if c.isdigit())
    return SimpleNamespace(line_index=1, normalized_content=digits, contextual_kind=kind)


def test_localizacao_de_campos_cadastrais_tem_natureza_e_mensagem_proprias(monkeypatch):
    result, calls = _locate(monkeypatch, _line("concatenated_fields"))
    assert result.located is True and result.contextual_kind == "concatenated_fields"
    assert "Não é linha digitável" in result.message
    assert calls[0]["concatenated"] is True


def test_localizacao_de_candidata_mantem_mensagem_e_vermelho(monkeypatch):
    result, calls = _locate(monkeypatch, _line("payment_line_candidate"))
    assert result.message == "A sequência numérica foi localizada visualmente na página do documento."
    assert calls[0]["concatenated"] is False


def _colors(path):
    image = Image.open(path).convert("RGB")
    return set(image.get_flattened_data())


def test_imagem_anotada_usa_azul_para_campos_e_vermelho_para_linha(tmp_path):
    pdf = tmp_path / "doc.pdf"
    with pymupdf.open() as document:
        document.new_page(width=300, height=200).insert_text((20, 100), " ".join(IDS))
        document.save(pdf)
    builder = NumericLineVisualEvidenceBuilder()
    args = dict(pdf_path=str(pdf), page_number=1, left=40, top=180, width=400, height=20, output_dir=tmp_path)
    _, blue = builder._render_annotated_page(line_index=1, concatenated=True, **args)
    _, red = builder._render_annotated_page(line_index=2, concatenated=False, **args)
    assert (0x1F, 0x5F, 0xBF) in _colors(blue) and (255, 0, 0) not in _colors(blue)
    assert (255, 0, 0) in _colors(red)


def test_resumo_dos_campos_indica_a_base_da_classificacao():
    builder = AnalysisViewBuilder.__new__(AnalysisViewBuilder)
    by_labels = SimpleNamespace(raw_content=" ".join(IDS), contextual_metadata={
        "fields": [], "label_row": {"labels": ["Nº da Conta", "Nº da Fatura"]}, "reason": "r"})
    summary = builder._identifier_fields_summary(by_labels)
    assert summary["fields"] == [] and summary["raw_content"] == " ".join(IDS)
    assert summary["basis"] == "rótulos impressos logo acima: Nº da Conta, Nº da Fatura"
    by_fields = SimpleNamespace(raw_content="", contextual_metadata={
        "fields": [{"kind": "automatic_debit", "value": "381750926478", "formatted_value": "38175092647-8"},
                   {"kind": "invoice", "value": "00006184273586"}]})
    assert builder._identifier_fields_summary(by_fields)["fields"] == [
        {"label": "Cód. Débito Automático", "value": "38175092647-8"},
        {"label": "Nº da Fatura", "value": "00006184273586"}]
