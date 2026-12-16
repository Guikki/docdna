"""Etapa 6: catálogo único de achados (D2, versão 1).

Para cada código interno: rótulo no padrão do laudo, gravidade, regra que a
justifica e a FONTE DE DADO usada para a independência. Achados com a mesma
fonte de dado contam como UM indício no motor de convergência (ex.: conta,
cliente, fatura e débito idênticos = 1 indício reforçado).

Gravidades seguem a seção J do enunciado. Onde o enunciado não fixou a
gravidade, a escolha está marcada como ``provisional=True`` e aparece na aba
de limitações para revisão.
"""
from __future__ import annotations

from dataclasses import dataclass

CATALOG_VERSION = "1"

ALTA, MEDIA, BAIXA, INFO = "Alta", "Média", "Baixa", "Informativa"
RANK = {ALTA: 3, MEDIA: 2, BAIXA: 1, INFO: 0}

# Fontes de dado (independência).
ITF, PIX, PRINTED_LINE, PRINTED_AMOUNT = "ITF", "PIX", "PRINTED_LINE", "PRINTED_AMOUNT"
CADASTRAL_IDS, HEADER, PHONE, CYCLE = "CADASTRAL_IDS", "HEADER", "PHONE", "CYCLE"

SOURCE_LABELS = {
    ITF: "código de barras (ITF)", PIX: "QR Code Pix", PRINTED_LINE: "linha digitável impressa",
    PRINTED_AMOUNT: "valor impresso", CADASTRAL_IDS: "identificadores cadastrais",
    HEADER: "cabeçalho da fatura (loja e I.E.)", PHONE: "telefone", CYCLE: "ciclo de faturamento",
}


@dataclass(frozen=True)
class CatalogEntry:
    code: str
    label: str
    severity: str
    data_source: str
    rule: str
    provisional: bool = False


_ENTRIES = (
    # ---- documento: linha e valor
    CatalogEntry("BARCODE_LINE_MISMATCH", "Linha digitável inválida e incompatível com as barras", ALTA,
                 PRINTED_LINE, "Linha impressa viola a regra FEBRABAN (DV, prefixo ou segmento) e difere, "
                 "posição a posição, dos blocos derivados do ITF íntegro."),
    CatalogEntry("PAYMENT_LINE_INVALID_STRUCTURE", "Linha digitável inválida", MEDIA, PRINTED_LINE,
                 "Sequência reconhecida como linha de pagamento só pelo contexto (rótulo ou ITF adjacente) "
                 "viola a regra FEBRABAN; Média porque o vínculo com o pagamento não está provado.",
                 provisional=True),
    CatalogEntry("PRINTED_AMOUNT_DIVERGES_FROM_ENCODED", "Valor impresso diverge do valor codificado", ALTA,
                 PRINTED_AMOUNT, "Total impresso difere de todos os valores codificados com integridade "
                 "conferida (DV geral do ITF, CRC16 do Pix)."),
    CatalogEntry("PRINTED_AMOUNT_DIVERGES_FROM_ONE_ENCODED",
                 "Valor impresso coincide com um valor codificado e diverge de outro", MEDIA, PRINTED_AMOUNT,
                 "Total impresso igual a um valor codificado e diferente de outro, ambos íntegros "
                 "(decisão do usuário na Etapa 5)."),
    # ---- documento: sinais estatísticos (não previstos na seção J → provisórios)
    CatalogEntry("PANDIGITAL_BLOCKS", "Linha digitável com blocos pandigitais", MEDIA, PRINTED_LINE,
                 "Todos os blocos de 12 algarismos contêm 0-9; probabilidade calculada para algarismos "
                 "aleatórios.", provisional=True),
    CatalogEntry("UNIQUE_DIGITS_CODE", "Código com cada algarismo uma única vez", MEDIA, CADASTRAL_IDS,
                 "Os 10 primeiros algarismos significativos são uma permutação de 0-9.", provisional=True),
    # ---- documento: coerência de contexto
    CatalogEntry("STORE_UF_DIFFERS_FROM_HOLDER", "Loja emissora em UF diferente da titular", MEDIA, HEADER,
                 "UF da loja do cabeçalho diferente da UF do endereço da titular (campos confirmados)."),
    CatalogEntry("MOBILE_PHONE_8_DIGITS", "Telefone em formato inexistente", MEDIA, PHONE,
                 "Celular com 8 dígitos após o DDD; desde 2016 todo celular tem 9 dígitos."),
    CatalogEntry("PHONE_AREA_CODE_INVALID", "Telefone em formato inexistente", MEDIA, PHONE,
                 "DDD fora do plano nacional de numeração."),
    CatalogEntry("PHONE_AREA_CODE_OTHER_UF", "DDD de outra UF", BAIXA, PHONE,
                 "DDD do celular de UF diferente da titular (portabilidade explica casos legítimos).",
                 provisional=True),
    CatalogEntry("DATE_ORDER_INCONSISTENT", "Datas da fatura fora de ordem", MEDIA, CYCLE,
                 "Emissão depois do vencimento, ou referência posterior à emissão.", provisional=True),
    # ---- lote
    CatalogEntry("DUPLICATE_ITF", "Mesmo código de barras em titulares distintos", ALTA, ITF,
                 "O mesmo ITF de 44 dígitos aparece em documentos de titulares distintos (titulares "
                 "extraídos e confirmados); sem titulares distintos, Média."),
    CatalogEntry("DUPLICATE_ITF_DIFFERENT_NUMERIC_LINE", "Mesmo código de barras com linhas digitáveis distintas",
                 ALTA, ITF, "Mesmo ITF com linhas impressas diferentes entre documentos.") ,
    CatalogEntry("PIX_DYNAMIC_REUSED", "QR Code Pix reaproveitado", ALTA, PIX,
                 "O mesmo Pix dinâmico (mesmo txid, CRC conferido) em documentos de titulares distintos; "
                 "sem titulares distintos, Média."),
    CatalogEntry("DOCUMENT_IDENTIFIER_EXACT_MATCH", "Identificadores cadastrais idênticos em titulares distintos",
                 ALTA, CADASTRAL_IDS, "Conta, cliente, fatura ou débito idênticos em documentos de titulares "
                 "distintos; os quatro campos contam como um indício reforçado."),
    CatalogEntry("DOCUMENT_IDENTIFIER_TRANSPOSITION", "Numeração com dígitos invertidos", ALTA, CADASTRAL_IDS,
                 "Dois identificadores diferem só pela troca de dígitos vizinhos; Alta no mesmo documento, "
                 "Média entre titulares."),
    CatalogEntry("DOCUMENT_IDENTIFIER_NEAR_MATCH", "Numeração quase idêntica", ALTA, CADASTRAL_IDS,
                 "Identificadores com 1 a 3 posições diferentes; Alta no mesmo documento, Média entre titulares."),
    CatalogEntry("DOCUMENT_IDENTIFIER_SAME_DIGITS", "Numeração com os mesmos algarismos rearranjados", ALTA,
                 CADASTRAL_IDS, "Mesmos algarismos trocados de lugar em até 3 posições; Alta no mesmo "
                 "documento, Média entre titulares."),
    CatalogEntry("DOCUMENT_IDENTIFIER_SHARED_PREFIX", "Prefixo longo comum entre identificadores", MEDIA,
                 CADASTRAL_IDS, "Valores distintos com ≥ 7 algarismos significativos iniciais comuns."),
    CatalogEntry("STATE_REGISTRATION_ACROSS_UFS", "Inscrição Estadual igual entre UFs", MEDIA, HEADER,
                 "A mesma I.E. no cabeçalho de lojas de UFs diferentes."),
)

CATALOG: dict[str, CatalogEntry] = {entry.code: entry for entry in _ENTRIES}

# Relações de identificadores que, entre titulares distintos, caem para Média.
NEAR_RELATION_CODES = {
    "DOCUMENT_IDENTIFIER_TRANSPOSITION", "DOCUMENT_IDENTIFIER_NEAR_MATCH", "DOCUMENT_IDENTIFIER_SAME_DIGITS",
}
# Achados de lote que exigem titulares distintos para serem Alta.
REQUIRES_DISTINCT_HOLDERS = {
    "DUPLICATE_ITF", "DUPLICATE_ITF_DIFFERENT_NUMERIC_LINE", "PIX_DYNAMIC_REUSED", "DOCUMENT_IDENTIFIER_EXACT_MATCH",
}


def entry(code: str) -> CatalogEntry | None:
    return CATALOG.get(code)


BANDS_RULE = (
    "ALTA: ≥ 3 indícios de gravidade Alta independentes. "
    "MÉDIA: 1 ou 2 indícios Alta, ou ≥ 3 indícios Média independentes. "
    "BAIXA: apenas indícios Média (< 3) e/ou Baixa. "
    "SEM INDÍCIOS: nenhum indício acima de informativo. "
    "ANÁLISE LIMITADA: sem indício Alta e com elementos-chave ilegíveis (ITF não decodificado e linha "
    "digitável não lida). Independência: indícios da mesma fonte de dado contam uma vez, com a maior "
    "gravidade entre eles."
)
