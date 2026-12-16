"""Valores esperados do golden test, sobre os DADOS dos documentos.

Fontes:
- Laudo do N.I. (benchmark/laudo_referencia_faturas_vivo.pdf), itens 3 a 5.
- Conferência independente no diagnóstico (benchmark/DIAGNOSTICO.md, seção 0):
  distâncias, DVs por módulo, pandigitais e CRC do Pix.
- Documento do TJRJ (não consta do laudo): lido visualmente em alta resolução (D6).

Os documentos são identificados pelo SHA-256 do arquivo, nunca pelo número do
processo: o lote do benchmark é irmão do lote do laudo e tem outros números.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

ITF = "84680000006096900481000112943786092506903643"
DERIVED_LINE = "846800000065096900481001011294378606925069036430"
ITF_AMOUNT = Decimal("609.69")
ITF_COMPANY = "0048"
ITF_SEGMENT = "4"
ITF_VALUE_ID = "6"
ITF_GENERAL_DV = "8"

PIX_TXID = "81c0cb88-ffc3-486c-a76a-a003bfaf18c0"
PIX_AMOUNT = Decimal("1.00")
PIX_MERCHANT = "TELEFONICA BRASIL"
PIX_PSP_HINT = "santander"
PIX_CRC = "3899"

PRINTED_AMOUNT = Decimal("109.90")
STATE_REGISTRATION = "77452443"
SIGNER = "Vinicius de Almeida Santana Melo"


@dataclass(frozen=True)
class ExpectedDocument:
    key: str
    sha256: str
    court: str
    holder: str
    holder_city: str
    holder_uf: str
    store_city: str
    store_uf: str
    phone: str | None
    printed_line: str
    positional_distance: int
    dv_mod10: int
    dv_mod11: int
    line_violations: frozenset[str]
    account: str
    customer: str
    invoice: str
    automatic_debit: str
    reference: str
    issue_date: str
    due_date: str
    projudi: dict | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)


# Códigos de violação do validador determinístico (contrato da Etapa 1).
FIRST_DIGIT_NOT_8 = "FIRST_DIGIT_NOT_8"
SEGMENT_MISMATCH_ITF = "SEGMENT_MISMATCH_ITF"
VALUE_ID_INVALID = "VALUE_ID_INVALID"

_PR_IDS = dict(
    account="00006184673258", customer="00006185739246",
    invoice="00006184273586", automatic_debit="38175092647-8",
)
_LINE_PR = "835271604927490638172754217954806473963407251884"

DOCUMENTS: tuple[ExpectedDocument, ...] = (
    ExpectedDocument(
        key="ines", sha256="7bb5e20cb9f857fa38071d164bc3ffdc85e72b0d0db87be9e75763757c46c9d5",
        court="TJPR", holder="INES MILDA KUNTZ",
        holder_city="MARECHAL CANDIDO RONDON", holder_uf="PR",
        store_city="TOLEDO", store_uf="PR", phone="45-9991-7879",
        printed_line=_LINE_PR, positional_distance=38, dv_mod10=1, dv_mod11=1,
        line_violations=frozenset({SEGMENT_MISMATCH_ITF, VALUE_ID_INVALID}),
        **_PR_IDS, reference="07/2026", issue_date="12/08/2026", due_date="27/08/2026",
        projudi={"signer": SIGNER, "filed_at": "24/08/2026", "movement": "1.2", "file_label": "CR"},
    ),
    ExpectedDocument(
        key="maria", sha256="0fe8269792a5994ea1dd7f3651903f2410208188a9ca6a24659ea5980b258b53",
        court="TJPR", holder="MARIA CLAUDIA KUGLER",
        holder_city="CASTRO", holder_uf="PR",
        store_city="PONTA GROSSA", store_uf="PR", phone="42-99802-1622",
        printed_line=_LINE_PR, positional_distance=38, dv_mod10=1, dv_mod11=1,
        line_violations=frozenset({SEGMENT_MISMATCH_ITF, VALUE_ID_INVALID}),
        **_PR_IDS, reference="07/2026", issue_date="12/08/2026", due_date="27/08/2026",
        projudi={"signer": SIGNER, "filed_at": "01/09/2026", "movement": "1.2", "file_label": "CR"},
    ),
    ExpectedDocument(
        key="diva", sha256="6d98de1f37ff20a0c3e8bc373f28d59f3b28174c28a699693cd8d68c4112befd",
        court="TJSP", holder="DIVA HONORIO DA SILVA",
        holder_city="JAGUARIUNA", holder_uf="SP",
        store_city="JAGUARIUNA", store_uf="SP", phone="19-92005-9228",
        printed_line="583914726405271638950427846205371694394781620538",
        positional_distance=39, dv_mod10=0, dv_mod11=0,
        line_violations=frozenset({FIRST_DIGIT_NOT_8}),
        account="00006638154729", customer="00006691382754",
        invoice="00000751362894", automatic_debit="60837492561-4",
        reference="06/2026", issue_date="13/07/2026", due_date="26/07/2026",
    ),
    ExpectedDocument(
        key="creuza", sha256="f4c734ef48bd9a83e5ced04938f3e0e9c92cb1fcb6471956a63ac5e143e1ea1a",
        court="TJBA", holder="CREUZA BARBOSA DA SILVA",
        holder_city="CANDEIAS", holder_uf="BA",
        store_city="CANDEIAS", store_uf="MG", phone="71-99108-1099",
        printed_line="918374260745405792861437762049315874284731905647",
        # D1: o laudo diz 0/4; pelo mod 11 (3º dígito "8" da própria linha) 1/4 confere.
        positional_distance=41, dv_mod10=0, dv_mod11=1,
        line_violations=frozenset({FIRST_DIGIT_NOT_8}),
        account="00006184275983", customer="00006184573829",
        invoice="00006184753926", automatic_debit="38175096241-7",
        reference="06/2026", issue_date="13/07/2026", due_date="26/07/2026",
    ),
    ExpectedDocument(
        key="iara", sha256="3a12a167959aa587d3d027a032f4716796b176799e47551a3875ce9d3d57bd9a",
        court="TJBA", holder="IARA SILVA PELEGRINE",
        holder_city="SANTA CRUZ CABRALIA", holder_uf="BA",
        store_city="PORTO SEGURO", store_uf="BA", phone="73-98849-4558",
        printed_line="407392618547675140923824239874615307851307426914",
        positional_distance=40, dv_mod10=0, dv_mod11=0,
        line_violations=frozenset({FIRST_DIGIT_NOT_8}),
        account="00006184273589", customer="00006184932758",
        invoice="00006184273598", automatic_debit="38175094267-8",
        reference="07/2026", issue_date="12/08/2026", due_date="27/08/2026",
    ),
    ExpectedDocument(
        key="rj", sha256="c7d34a2aac521552cfe89355581c75bfc79b42fb7803c29d6afff3ea540dcafe",
        court="TJRJ", holder="SERGIO DIAS OLIVEIRA",
        holder_city="RIO DE JANEIRO", holder_uf="RJ",
        store_city="RIO DE JANEIRO", store_uf="RJ", phone=None,
        printed_line="539184726058861405297314274936581420128469753015",
        positional_distance=39, dv_mod10=1, dv_mod11=1,
        line_violations=frozenset({FIRST_DIGIT_NOT_8}),
        # A fatura está IMPRESSA com 13 dígitos (não é erro de OCR).
        account="00009415872603", customer="00008647395125",
        invoice="0000059731846", automatic_debit="92638157408-5",
        reference="06/2026", issue_date="13/07/2026", due_date="26/07/2026",
        notes=("Não consta do laudo; valores conferidos visualmente (D6).",),
    ),
)

BY_KEY = {document.key: document for document in DOCUMENTS}
BY_SHA256 = {document.sha256: document for document in DOCUMENTS}
