# docDNA × Laudo Técnico: Diagnóstico (Fase 1)

> Entrega da Fase 1. **Nenhum arquivo de código foi alterado.** Somente foram criados `benchmark/` (cópias dos insumos) e este documento.
> Data: 11/12/2026 · Base: `main` @ `1afc6a6` + working tree atual.

## 0. Método e insumos

| Item | Origem | Destino |
|---|---|---|
| Laudo de referência (18 p.) | `~/Downloads/Laudo Técnico - Faturas Vivo - ….pdf` | `benchmark/laudo_referencia_faturas_vivo.pdf` |
| Exportação atual | `storage/reports/batches/docdna_lote_8f5818aa.xlsx` | `benchmark/docdna_lote_8f5818aa.xlsx` |
| 6 PDFs do lote | `storage/uploads/<analysis_id>.pdf` (IDs tirados da planilha) | `benchmark/lote_8f5818aa/<nº processo>.pdf` |

O que foi feito, além da leitura do código:

1. **Execução real do pipeline** (`AnalysisContextBuilder` → `BarcodeNumericLineDetector` → `FinancialReconciliationService`) sobre os 6 PDFs, com um script descartável no scratchpad, fora do repositório. Cada documento levou de 3 a 6 s. Os números abaixo vêm dessa execução, não só da planilha.
2. **Conferência independente da aritmética do laudo** (DVs, distância posicional, pandigitais, CRC do Pix).
3. **Baseline de testes:** `pytest` → **2107 passed** em 58 s (149 arquivos, ~44 mil linhas de teste).

### Mapa dos documentos do lote

O lote irmão tem números de processo diferentes dos do laudo.

| Arquivo (lote 8f5818aa) | Tribunal | Titular | Equivalente no laudo | Camada de texto |
|---|---|---|---|---|
| `0006078-36.2026.8.16.0112` | TJPR, Projudi | INES MILDA KUNTZ | 4.1 | sim (7,3 mil caracteres) |
| `0005510-67.2026.8.16.0064` | TJPR, Projudi | MARIA CLAUDIA KUGLER | 4.2 | sim |
| `4002640-82.2026.8.26.0296` | TJSP | DIVA HONORIO DA SILVA | 4.3 | sim |
| `8004804-14.2026.8.05.0044` | TJBA, PJe | CREUZA BARBOSA DA SILVA | 4.4 | **não** (print do navegador, 1 imagem) |
| `8001785-54.2026.8.05.0220` | TJBA, PJe | IARA SILVA PELEGRINE | 4.5 | **não** |
| `0878681-35.2026.8.19.0001` | TJRJ, PJe | (sem equivalente) | — | **não** |

### Fatos verificados que sustentam o golden test

| Verificação | Resultado |
|---|---|
| ITF nos 6 | `84680000006096900481000112943786092506903643`, DV geral confere (mod 10) |
| Linha derivada | `846800000065096900481001011294378606925069036430` (o `collection_line_from_barcode` atual já produz isso) |
| Distância em 44 posições, removendo o DV de cada bloco | Ines/Maria **38**, Diva **39**, RJ **39**, Iara **40**, Creuza **41**: confere com o enunciado |
| Pandigital | os 4 blocos de **todas** as 5 linhas distintas contêm 0-9; nenhuma tem "00" |
| Pix | CRC recebido 3899 = calculado 3899; campo 26.25 = `pix.santander.com.br/qr/v2/81c0cb88-…18c0` (dinâmico); 54 = 1.00; 59 = TELEFONICA BRASIL; 60 = SAO PAULO; 62.05 = `***` |
| Débitos com os 10 algarismos | `3817509264`, `3817509624` e `3817509426` são permutações de 0-9; `6083749256` (Diva) **não** é |
| DV do débito automático | **Nenhum** algoritmo padrão (mod 10, mod 11 FEBRABAN, mod 11 clássico) reproduz o DV impresso nos 4 códigos. O DV não é verificável sem o algoritmo da operadora; vamos preservar o formato, sem afirmar invalidez. |

> ⚠️ **Divergência com o laudo (decisão D1, seção 6).** Para Creuza (`918374…`), o laudo diz que "nenhum dos quatro DVs confere". Pelo **mod 11**, que é o módulo indicado pelo próprio 3º dígito da linha ("8"), **1 de 4 confere**. Pelo **mod 10**, que é o módulo indicado pelo ITF (3º dígito "6"), 0 de 4 conferem. Ines/Maria e RJ: 1/4 em ambos. Diva e Iara: 0/4 em ambos.

---

## 1. Mapa da arquitetura (upload → XLSX)

```
POST /batch  (app/main.py)
  └─ BatchProcessor.process                         app/domain/services/batch_processor.py:31
       └─ por arquivo: UploadDocumentUseCase.execute app/domain/use_cases/upload_document_use_case.py:49
            ├─ AnalysisContextBuilder.build          app/domain/builders/analysis_context_builder.py:51
            │    ├─ PdfReader / NativeTextReader         → PdfInfo, DocumentText (texto agregado, sem página)
            │    ├─ OcrReader.read (todas as páginas, 2×, sem pré-processamento) → DocumentOcr + list[OcrTextBox] (1 caixa por palavra)
            │    ├─ NativeDocumentAdapter                → NormalizedDocument (TextSpan com bbox em pt)
            │    ├─ VisualConcealment*                   → ocultação visual
            │    ├─ ImageReader / ImageFingerprintProcessor → list[ImageFingerprint]
            │    ├─ BarcodeReader.read (zxing-cpp, 3×; fallbacks só sem ITF) → list[Barcode]
            │    ├─ QRCodeFingerprintProcessor           → list[QRCodeFingerprint]
            │    ├─ DocumentIdentifierService.extract/propose_ocr_regions/read_regions/reconcile → list[dict] (conta/cliente/fatura/débito/titular)
            │    ├─ PrintedNumericLineReader.read        → list[PrintedNumericLine] (40-50 dígitos; concatenações marcadas)
            │    ├─ NumericLineValidator.validate        → list[NumericLineValidation] (VALID/INVALID/INCONCLUSIVE/NOT_APPLICABLE)
            │    └─ NumericLineVisualEvidenceBuilder     → list[NumericLineLocation]
            ├─ BarcodePresenceDetector                    → Evidence BARCODE_FOUND
            ├─ BarcodeNumericLineDetector.classify_candidates / compare / analyze
            │       → contextual_kind; list[BarcodeLineComparison] (MATCH/MISMATCH/OBSERVED_MISMATCH/INCONCLUSIVE);
            │         Evidence BARCODE_LINE_* e PAYMENT_LINE_INVALID_STRUCTURE
            ├─ FinancialReconciliationService.reconcile   → status CONSISTENT/REVIEW_REQUIRED/INCONCLUSIVE (NÃO gera Evidence)
            ├─ QrStructuralInspector / QrVisualConcealmentCorrelator (opcional)
            ├─ PromptInjectionAnalysisService (+ visual)
            └─ retorna dict "analysis" → AnalysisMemoryRepository (dict de classe, em memória) + ForensicArchive (grafo sqlite)

Exportação: BatchExcelExportService.export          app/domain/services/batch_excel_export_service.py:103
  ├─ BatchCrossValidationService._execute_core       app/domain/services/batch_cross_validation_service.py:197
  │    ├─ CrossValidationEngine: DuplicateItf, DuplicateItfDifferentNumericLine,
  │    │                         ImageFingerprintCross, QRCodeFingerprintCross → list[CrossValidationFinding]
  │    └─ DocumentIdentifierService.compare (canal "observacional", separado) → list[dict]
  ├─ BatchFindingAggregationService                  → "02 - Achados por tipo"
  ├─ AnalysisViewBuilder (frontend!) por documento   → contadores "Linhas válidas/inválidas…"   app/frontend/view_models/analysis_view_builder.py:886
  ├─ InvestigationViewBuilder + InvestigationStatusResolver (frontend!) → "Situação analítica" (máximo dos cards)
  ├─ BatchExportViewBuilder (frontend!)              → export_view
  └─ _build_*_sheet → 11 abas (00 Resumo … 10 Imagens)
```

| Etapa | Arquivo principal | Formato que passa adiante | Observação |
|---|---|---|---|
| Texto nativo | `readers/native_text_reader.py` | `DocumentText.content` (str agregada) | Sem página nem coordenada. No layout Vivo os **rótulos saem no topo e os valores no fim do fluxo**, e os blocos da linha digitável saem fora de ordem. Regex sobre o texto agregado não funciona. |
| Texto nativo posicionado | `document/adapters/native_document_adapter.py` | `NormalizedDocument.pages[].text_spans[]` | Única fonte nativa confiável para associar rótulo e valor. |
| OCR | `readers/ocr_reader.py:27` | `OcrResult(document_ocr, text_boxes)` | 2× (≈144 dpi), PSM padrão, **sem pré-processamento**, roda mesmo quando há texto nativo. |
| Códigos | `readers/barcode_reader.py:109` | `Barcode(format, content, location, image_hash…)` | zxing-cpp em uma resolução (3×). Fallbacks só sem ITF. Não registra concordância entre resoluções. |
| Linhas | `readers/printed_numeric_line_reader.py:20` | `PrintedNumericLine(normalized_content, contextual_kind…)` | Só agrega 40-50 dígitos contíguos; reconstrói 4×12 a partir das caixas OCR. |
| Validação | `rules/numeric_line_validator.py:19` | `NumericLineValidation(status, valid_check_digits…)` | Ver S2. |
| Comparação linha × ITF | `detectors/barcode_numeric_line_detector.py:159` | `BarcodeLineComparison(status…)` | Ver S3. |
| Financeiro | `services/financial_reconciliation_service.py:110` | `FinancialReconciliationResult` serializado em dict | Fica fora da lista de `evidences` (`upload_document_use_case.py:195-209`, `:297-300`). |
| Identificadores | `services/document_identifier_service.py:54` | `list[dict]` com `kind/value/source/reading_status/selection_status` | Ver S6/S7. |
| Comparação no lote | `services/batch_cross_validation_service.py:197` | `CrossValidationFinding(code, severity, document_ids, metadata)` | Severidades fixas por comparador. |
| Status do documento | `frontend/investigations/services/investigation_status_resolver.py:79` | `InvestigationStatus` = máximo dos cards | Ver S1. |
| Planilha | `services/batch_excel_export_service.py` (3914 linhas) | `.xlsx` | Ver S11/S12. |

---

## 2. Confirmação dos sintomas S1-S12

Legenda: **BUG** = comportamento contrário à intenção do próprio código · **LACUNA** = funcionalidade inexistente · **DESIGN** = decisão deliberada (geralmente documentada em docstring "CF-QA …") que agora precisa ser revista.

### S1. Severidade não converge (DESIGN + LACUNA): confirmado

- A "Situação analítica" vem de `InvestigationStatusResolver.resolve_statuses`, que devolve o **máximo** dos cards (`investigation_status_resolver.py:79-83`).
- O card financeiro só vira ALERT com `mismatch_count > 0` ou `invalid_count > 0` (`investigation_view_builder.py:1775-1780`). Nenhum dos dois acontece neste lote (ver S2/S3), então o card fica em ATTENTION (`:1792-1801`).
- O card de evidências só vira ALERT com evidência `high`/`critical` (`investigation_view_builder.py:2207-2210`). A maior evidência individual é `PAYMENT_LINE_INVALID_STRUCTURE` = **MEDIUM** (`barcode_numeric_line_detector.py:803`). `BARCODE_LINE_OBSERVED_MISMATCH` é **INFO** (`:149`).
- `REVIEW_REQUIRED` do financeiro **não entra em nenhum card** e não gera Evidence (`upload_document_use_case.py:195-196`: "Não altera a política de risco nem cria Evidence").
- Achados do lote **nunca** alimentam o status individual, por decisão explícita (`batch_excel_export_service.py:765-768`; cabeçalho "não altera status individual" em `:1017`).
- Severidades dos comparadores: `DUPLICATE_ITF` = INFO (`duplicate_itf_comparator.py:84`); `DUPLICATE_ITF_DIFFERENT_NUMERIC_LINE` = MEDIUM (`duplicate_itf_different_numeric_line_comparator.py:152`); QR = INFO/LOW; identificadores = string "Revisão recomendada"/"Informativo" (`document_identifier_service.py:830`). Nada passa de **Médio**, daí "Maior severidade comparativa = Médio".
- **Causa raiz:** não há motor de convergência. A severidade é o máximo de achados isolados, e todos estão travados em ≤ Médio.
- **Correção:** um `ConvergenceEngine` novo (Etapa 6) que consome achados normalizados (documento + lote), agrupa por "fonte de dado" para garantir independência e aplica faixas documentadas. O resolver de cards fica para a UI; a relevância do laudo vira um campo novo (`relevance`) e não substitui o status atual, o que preserva a identidade da tela.

### S2. Validador de linha digitável não decide (DESIGN): confirmado

| Linha | Validador hoje | Onde | Esperado |
|---|---|---|---|
| `918374…` Creuza, `583914…` Diva, `407392…` Iara, `539184…` RJ | `INCONCLUSIVE`, `UNKNOWN`, 0/0 | `numeric_line_validator.py:40-59`: 48 dígitos sem "8" inicial caem no ramo genérico | `INVALID`, motivo "linha de conta de consumo sempre começa com 8", DVs testados nos dois módulos |
| `835271…` Ines/Maria | `INCONCLUSIVE`, `COLLECTION`, 0/0 | `numeric_line_validator.py:142-156`: 3º dígito fora de {6,7,8,9} retorna **antes** de calcular os DVs | `INVALID`: 2º dígito 3 (energia) ≠ segmento 4 do ITF; 3º dígito 5 inexistente; DVs 1/4 (mod 10) e 1/4 (mod 11) |

- `has_collection_header` (`:13-17`) exclui o segmento 8. Está correto pela tabela FEBRABAN, mas não existe checagem de **compatibilidade com o segmento do ITF**. O dado está disponível no detector e não é usado.
- **Duas fontes de verdade:** `PAYMENT_LINE_INVALID_STRUCTURE` (`barcode_numeric_line_detector.py:727-805`) reimplementa as regras de cabeçalho em `_structural_invalidity_reason` (`:807-842`) e só emite o achado com localização confiável (OCR ≥ 0,80 ou texto nativo corroborado) **mais** rótulo de pagamento ou geometria do ITF. A própria planilha registra a contradição (`batch_excel_export_service.py:893-899`).
- **Iara e RJ sem achado:** a execução real classificou as duas como `unresolved_numeric_sequence` (`classify_candidates`, `:54-94`). Sem `_unique_trusted_location` + rótulo/geometria não há "candidata", e sem candidata não há achado. A comparação **com o ITF**, porém, saiu `observed_mismatch` para as duas, pelo caminho de "legenda literal" (`:340-346`, `:442-519`). O sistema reconhece a linha como inscrição ao lado das barras num lugar e a ignora no outro.
- **Correção (Etapa 1):** um `CollectionLineValidator` determinístico com resultado `VÁLIDA / INVÁLIDA / ILEGÍVEL` e lista de violações (`first_digit`, `segment`, `segment_vs_itf`, `value_id`, `block_dv[mod10|mod11]`, `general_dv`). `INCONCLUSIVE` passa a significar só **leitura** de baixa confiança, nunca regra violada. `_structural_invalidity_reason` sai do detector e o achado passa a ler a validação. A classificação de candidata aceita como suficiente: 48 dígitos em 4 blocos de 12 **e** 1 ITF de 44 dígitos na mesma página.

### S3. Contradições no resumo (BUG de semântica + DESIGN): confirmado

- "Divergências confirmadas" conta `status == "mismatch"` (`analysis_view_builder.py:906`). `MISMATCH` só é emitido se `validation.status == VALID` (`barcode_numeric_line_detector.py:403`, `:428-429`). Uma linha inválida **nunca** gera divergência confirmada, mesmo quando o ITF passa no DV geral e a linha derivada difere em 38 a 41 de 44 posições.
- "Documentos com divergência linha × código" (`batch_excel_export_service.py:693-697`) usa `mismatch_count`, logo 0. Ao lado, "Incompatibilidades observadas" (`analysis_view_builder.py:900-903`) mostra 6.
- **QR EXACT + REGENERATED:** não é contradição por par. `QRCodeFingerprintFindingBuilder.build` (`qrcode_fingerprint_finding_builder.py:183-231`) classifica **cada par** (15 pares = C(6,2): 4 EXACT, 11 REGENERATED). A triagem junta os códigos por documento (`batch_excel_export_service.py:810-830`) e mostra as duas frases lado a lado. A apresentação é ruim e o conteúdo semântico (txid igual) se perde.
- **Critério de promoção proposto:** `observed_mismatch` vira **divergência confirmada** quando (a) o ITF passa no DV geral, (b) a linha foi lida integralmente (48 dígitos, 4 blocos) com OCR ≥ 80 por token **ou** texto nativo corroborado, (c) a associação linha↔ITF é única na página e (d) a distância posicional é ≥ 1. A validade da linha impressa **não** entra no critério: linha inválida e diferente do ITF é o caso mais forte, não o mais fraco.
- **QR:** consolidar por **payload** (um achado por grupo de documentos com o mesmo Pix), com a igualdade de imagem como atributo secundário.

### S4. Tríade de valores não vira achado (DESIGN): confirmado

- `FinancialReconciliationService.reconcile` detecta a tríade (`financial_reconciliation_service.py:187-197`) e marca `REVIEW_REQUIRED` com a mensagem "a vinculação e a autenticidade NÃO estão demonstradas". Na execução real, os 6 deram `ITF 609,69 / PIX 1,00 / PRINTED 109,90` (OCR 80-96).
- Fica de fora das evidências (`upload_document_use_case.py:297-300`) e dos cards (S1).
- O texto impresso só é aceito com rótulo inequívoco e uma única quantia por segmento (`:85-107`, `:319-326`). Não há conferência de **todas** as ocorrências (resumo, "Valor a pagar", canhoto); o laudo exige esse cruzamento.
- **Correção (Etapa 2):** evidência `PRINTED_AMOUNT_DIVERGES_FROM_ENCODED`, gravidade **Alta**, quando ITF tem DV geral válido **e** o valor impresso coincide em ≥ 2 ocorrências com OCR ≥ 80 (ou texto nativo) **e** difere do ITF. Pix divergente reforça o mesmo achado. O título e o texto seguem o laudo ("três valores diferentes no mesmo comprovante").

### S5. Decomposição de ITF e Pix (LACUNA): confirmado

- ITF: `_read_collection_barcode` (`financial_reconciliation_service.py:521-544`) valida e devolve **só o valor**. Produto, segmento, identificador, DV geral, empresa e campo livre não são persistidos.
- Pix: `_read_pix_payload` (`:568-615`) faz TLV completo e confere o CRC, mas devolve **só o campo 54**. O CRC calculado não é exportado. Não identifica estático/dinâmico (26.25 URL × 26.01 chave), PSP (host da URL), txid (último segmento da URL ou 62.05), 59, 60.
- Há ainda duas implementações de mod 10 / mod 11 (`numeric_line_validator.py:203-239` e `financial_reconciliation_service.py:546-566`) e duas listas de segmentos (`:79` e `:13-17`).
- **Correção (Etapa 2):** módulo `app/domain/rules/febraban.py` (decomposição, DVs, derivação, nome dos segmentos) e `app/domain/rules/brcode.py` (TLV, CRC, tipo, PSP, txid). Os dois serviços passam a consumi-los.

### S6. Extração cadastral fraca (LACUNA + BUG): confirmado

Resultado da execução real (`selection_status` por campo):

| Doc | Conta | Cliente | Fatura | Débito | Titular |
|---|---|---|---|---|---|
| Ines (nativo) | ✔ | ✔ | ✔ | `381750926478` ✗ formato | ✗ |
| Maria (nativo) | ✔ | ✔ | ✔ | `381750926478` ✗ formato | ✗ |
| Diva (nativo) | ✔ | ✔ | ✔ | `608374925614` ✗ formato | ✗ |
| Creuza (OCR) | ✔ | ✔ | ✔ | **AMBÍGUO** (`381750962477` × leitura correta) | ✗ |
| Iara (OCR) | ✔ | INCONCLUSIVO (só agregado) | INCONCLUSIVO (77) | `3817509420678` ✗ (13 díg., OCR inseriu "0") | ✗ |
| RJ (OCR) | INCONCLUSIVO (63/77) | ✔ | `0000059731846` ✔ (o documento **imprime** 13 dígitos; ver D6) | `926381574085` ✗ formato | ✗ |

- **Formato do débito:** `_scan_text` grava `value = self._NON_DIGITS.sub("", raw)` (`document_identifier_service.py:690`) e descarta o hífen do DV. O texto nativo tem `38175092647-8` literal.
- **Titular:** o padrão `holder` exige rótulo "titular:/cliente:" (`:43-45`). Na fatura Vivo o nome aparece **sem rótulo**, no bloco de endereço (nativo e OCR: `CREUZA BARBOSA DA SILVA / RUA JOSE XAVIER, 227 / MALEMBA / 43825-240 CANDEIAS - BA`).
- **Creuza ambíguo:** o OCR da página inteira leu `38175096241-7` corretamente. A releitura por região (`OCR_REGION`, PSM 6, 4×) leu `…62477`, e `reconcile` (`:296-302`) marca o campo AMBÍGUO quando duas leituras completas divergem. Não há desempate por confiança, por consenso de mais passagens nem por formato esperado (11+1).
- **Concatenação:** `PrintedNumericLineReader._classify_field_concatenation` (`printed_numeric_line_reader.py:118-186`) marca `concatenated_fields`, mas não **segmenta**. Em Creuza a concatenação `38175096241-7 00006184275983 00006184753926` nem foi reconhecida (ficou `unresolved`, 40 dígitos), porque o débito foi marcado ambíguo e a evidência posicional exige campos CONFIRMED.
- **Campos inexistentes no extrator:** endereço, telefone, referência, emissão, vencimento, período, plano (resumo e rodapé), I.E., loja do cabeçalho.
- **Correção (Etapa 3):** extrator de "layout de fatura" baseado em spans/caixas com âncoras de rótulo e comprimentos conhecidos (conta/cliente/fatura = 14; débito = 11+1). Segmentação de concatenações por comprimento. Votação entre passagens de OCR, com desempate por confiança e por formato. Origem, confiança e bbox por campo.

### S7. Cruzamento só exato (LACUNA parcial): confirmado, com nuance

- Já **existem** `ONE_DIGIT` e `TRANSPOSITION` em `DocumentIdentifierService.compare` (`document_identifier_service.py:597-642`), com quatro restrições que os anulam neste lote:
  1. só compara **dentro do mesmo tipo** (`by_kind`, `:557`): conta × fatura nunca é comparada;
  2. exige documentos **disjuntos** (`set(ao).isdisjoint(bo)`, `:615`, `:635`): a transposição conta × fatura **no mesmo documento** (Iara …89/…98) é descartada por construção;
  3. ignora grupos com > 2 variantes (`:607`);
  4. exige qualidade ≥ 80 em todas as observações (`:617`): Iara (77) e RJ (63) ficam de fora.
- Não há Hamming ≤ 3, prefixo comum ≥ 7 nem permutação de algarismos.
- **Correção (Etapa 4):** `IdentifierSimilarityEngine` sobre o conjunto `{conta, cliente, fatura, débito}` × documentos, incluindo pares do mesmo documento e de tipos diferentes, com relações `EXACT`, `HAMMING≤3`, `ADJ_TRANSPOSITION`, `SHARED_PREFIX≥7`, `SAME_MULTISET`. Por desempenho, indexar por (comprimento, prefixo de 6) em vez de todos contra todos. Depois, famílias de modelo como componentes conexos do grafo "compartilha ≥ 1 identificador forte".

### S8. Heurísticas de número fabricado (LACUNA): confirmado

- Nenhuma ocorrência de pandigital, permutação 0-9 ou distância posicional no código (busca por `pandigital|hamming|permut` → só a transposição de S7).
- **Correção (Etapas 1 e 4):** `fabrication_signals.py` com sinais ponderados e a probabilidade calculada no código. A probabilidade de um bloco de 12 dígitos aleatórios conter os 10 algarismos sai por inclusão-exclusão: P = Σₖ (−1)ᵏ C(10,k) (1−k/10)¹² ≈ 0,0062. Para 16 blocos independentes, P¹⁶ ≈ 4,6 × 10⁻³⁶, compatível com o "1 em 10³⁵" do laudo antes mesmo de somar a ausência de "00". O código vai calcular esse valor em tempo de execução e citá-lo no relatório, sem número fixo, como pedido.

### S9. Coerência de contexto (LACUNA): confirmado

Não existe nenhum verificador de UF da loja × UF da titular, I.E. entre UFs, formato de telefone, plano resumo × rodapé ou ordem de datas. Os dados brutos **estão** no texto: nativo nos PR/SP; OCR nos BA/RJ, com erros previsíveis ("LE:" por "I.E.:", "2068" por "20GB"). A busca de padrões precisa tolerar essas confusões de OCR. **Etapa 5.**

### S10. Proveniência processual (LACUNA): confirmado, com limite físico

- Projudi (Ines, Maria): o texto nativo traz tudo. `PROJUDI - Processo: 0006078-36.2026.8.16.0112 - Ref. mov. 1.2 - Assinado digitalmente por Vinicius de Almeida Santana Melo:… / 24/08/2026: JUNTADA DE PETIÇÃO DE INICIAL. Arq: CR`. Nada disso é extraído hoje; só o Code 39 (`PJL9PM23BEPWMXD4FRPA`) é lido.
- **TJBA e TJRJ:** o arquivo é um *print* do navegador (Creator = Chrome/Edge, `Skia/PDF`). A página 2 está em branco e **não há carimbo de assinatura em lugar nenhum do arquivo**, nem em texto (0 caracteres) nem na imagem (conferido visualmente). O "assinado eletronicamente por … (Num. 579180488)" do laudo veio de fora do PDF (consulta ao PJe). O docDNA **não tem como** extrair isso deste arquivo.
- TJSP: sem carimbo.
- **O que dá para extrair de forma determinística em todos:** tribunal a partir do número CNJ do nome do arquivo e do título do PDF (`J.TR`: 8.05 = TJBA, 8.16 = TJPR, 8.19 = TJRJ, 8.26 = TJSP), sistema provável (título "Processo Judicial Eletrônico" = PJe; carimbo Projudi) e "arquivo sem carimbo de juntada".
- **Correção (Etapa 5):** `ProvenanceExtractor` com parsers para Projudi, PJe (rodapé "Assinado eletronicamente por … Num.", quando houver) e e-SAJ, e cruzamento de signatários. O golden test precisa refletir o limite: signatário só para Projudi neste lote (decisão D5).

### S11. Ruído na aba de comparações (BUG + DESIGN): confirmado, 58 linhas e não 54

- Contagem real das 64 linhas: 33 `IMAGE_EXACT_MATCH`, 11 `QRCODE_REGENERATED`, 10 `IMAGE_STRONG_VISUAL_MATCH` (Médio), 4 `QRCODE_EXACT_MATCH`. São **58 linhas com "Documentos envolvidos" vazio**.
- **Bug:** `_extract_comparison_document_names` (`batch_excel_export_service.py:2970-3012`) lê só `metadata["document_names"]` ou `metadata["documents"]`. Os builders de imagem e QR (`image_fingerprint_finding_builder.py:154-227`, `qrcode_fingerprint_finding_builder.py:248-319`) preenchem `document_ids` e não preenchem nenhuma das duas chaves. A correção é resolver os nomes a partir de `evidence.document_ids` × `batch.documents` (≈ 10 linhas).
- **Design:** nenhum filtro para elementos de layout esperados. `IMAGE_STRONG_VISUAL_MATCH` com as mesmas dimensões vira **Médio** (`image_fingerprint_finding_builder.py:91-95`), e são esses 10 itens que puxam a "maior severidade = Médio". Os `LogoFingerprint*Comparator` existem e **não estão registrados** no engine (`batch_cross_validation_service.py:52-59`): código morto. Correção: classificar imagens pequenas ou recorrentes em ≥ 50 % do lote como "layout" e rebaixar para INFO ou agrupar numa linha só.
- Extra: a aba "10 - Imagens" grava Posição X/Y = 0,00 e região = tamanho total para todas as imagens. A posição real na página não é capturada.

### S12. Apresentação (DESIGN): confirmado

- Códigos em inglês na face: `comparative_codes` vão crus para a coluna "Códigos comparativos" (`batch_excel_export_service.py:1048`). O mesmo vale para `status` em "04 - Financeiro".
- Ressalvas por célula: geradas em `_build_triage_records` (`:893-913`, `:921-953`), nas descrições dos comparadores e no próprio `Evidence.description` (`barcode_numeric_line_detector.py:796-798`).
- Faltam conclusão, quadro por processo, inconsistências numeradas, lado a lado, recomendações e limitações. **Etapa 7.**

---

## 3. Matriz de capacidades: Laudo × docDNA

✅ existe · 🟡 parcial · ❌ ausente

| # | Verificação do laudo | Situação | Onde está | O que falta |
|---|---|---|---|---|
| A1 | Decodificar ITF/QR | ✅ | `barcode_reader.py:109` | — |
| A2 | Múltiplas resoluções + concordância | 🟡 | `barcode_reader.py:102,129,246-292` (3× + variantes só sem ITF) | Passar em 200/300/600 dpi e registrar `reads_agree` |
| A3 | Decompor ITF posição a posição | ❌ | só o valor: `financial_reconciliation_service.py:543` | Estrutura completa + nomes dos segmentos |
| A4 | Recalcular DV geral | ✅ | `numeric_line_validator.py:61-72`, `financial_reconciliation_service.py:534-540` | Exportar o resultado; unificar o código duplicado |
| A5 | Derivar a linha de 48 | ✅ | `numeric_line_validator.py:61-72` | Exportar sempre, não só dentro da mensagem |
| B1 | Linha da camada de texto | 🟡 | `printed_numeric_line_reader.py:245` | O texto nativo Vivo tem blocos **fora de ordem**; reconstruir pelos spans |
| B2 | OCR com pré-processamento e conferência cruzada | 🟡 | `ocr_reader.py:131-191` (releitura por bloco só no caso "legenda") | Binarização, upscale, whitelist de dígitos, votação |
| B3 | 1º dígito ≠ 8 → INVÁLIDA | ❌ | dá INCONCLUSIVE: `numeric_line_validator.py:40-59` | Regra determinística |
| B4 | 2º dígito × segmento do ITF | ❌ | — | Regra + mensagem |
| B5 | 3º dígito ∉ {6,7,8,9} → INVÁLIDA | ❌ | dá INCONCLUSIVE 0/0: `:142-156` | Regra + DVs nos dois módulos |
| B6 | Recalcular 4 DVs + DV geral, "quantos conferem" | 🟡 | `:158-182` (só com cabeçalho válido) | Sempre calcular; reportar por módulo |
| B7 | Comparar com a linha derivada + distância em 44 posições | 🟡 | igualdade em `barcode_numeric_line_detector.py:395-397` | Distância posicional |
| B8 | Linha correta aparece no documento? | ❌ | — | Busca no texto nativo e no OCR |
| C1 | Valor impresso, todas as ocorrências | 🟡 | `financial_reconciliation_service.py:225-391` (1 rótulo/valor) | Coletar resumo, "Valor a pagar" e canhoto; checar coincidência |
| C2 | Impresso × ITF × Pix → Alta | 🟡 | detecta em `:187-197`, rebaixa para REVIEW_REQUIRED | Evidência Alta |
| D1 | TLV completo do BR Code | 🟡 | `_parse_tlv` `:617-634` | Persistir todos os campos |
| D2 | CRC16 confere / não confere | 🟡 | `:596-603` (só bloqueia) | Exportar o resultado |
| D3 | Estático × dinâmico, PSP, txid | ❌ | — | Parser semântico |
| D4 | Mesmo txid dinâmico em titulares distintos = achado | ❌ | só igualdade de payload/imagem (INFO/LOW) | Achado Alta |
| E1 | Titular | ❌ | regex com rótulo: `document_identifier_service.py:43-45` | Bloco de endereço sem rótulo |
| E2 | Endereço, telefone | ❌ | — | Extrator |
| E3 | Conta, cliente, fatura | 🟡 | `document_identifier_service.py:26-38` | Robustez no OCR (Iara, RJ) |
| E4 | Débito com DV (`NNNNNNNNNNN-N`) | 🟡 | `:39-42`, mas `:690` descarta o hífen | Preservar o formato; desempatar leituras |
| E5 | Referência, emissão, vencimento, período | 🟡 | `date_extractor_service.py` e `temporal_evidence_detector.py` existem, sem papel semântico | Mapear rótulo → papel |
| E6 | Plano (resumo e rodapé), I.E., loja | ❌ | — | Extrator |
| E7 | Segmentar concatenações | ❌ | só marca: `printed_numeric_line_reader.py:118-186` | Segmentação por comprimento |
| E8 | Origem, confiança e bbox por campo | ✅ | campos `source/confidence/value_region` | Estender aos novos campos |
| F1 | Blocos pandigitais | ❌ | — | Sinal + estatística |
| F2 | Ausência de "00" no campo de valor | ❌ | — | Sinal |
| F3 | Código com 0-9 exatamente uma vez | ❌ | — | Sinal |
| F4 | Probabilidade calculada no código | ❌ | — | Função pura |
| G1 | Igualdade exata entre titulares | ✅ | `document_identifier_service.py:589-595` | Agrupar os 4 campos como 1 indício reforçado |
| G2 | Hamming ≤ 3, transposição, prefixo ≥ 7, permutação, entre tipos e no mesmo documento | 🟡 | 1 dígito/transposição, só mesmo tipo e entre docs: `:597-642` | Ver S7 |
| G3 | Mesmo ITF / txid / linha / ciclo / plano / valor / I.E. entre UFs | 🟡 | ITF ✅ (INFO); linha ❌; txid ❌; resto ❌ | Comparadores e severidades |
| G4 | Famílias de modelo + quadro lado a lado | ❌ | — | Grafo + quadro |
| G5 | Imagens: documentos envolvidos + filtro de layout | ❌ | bug em `batch_excel_export_service.py:2970` | Ver S11 |
| H1 | UF da loja × UF da titular | ❌ | — | Etapa 5 |
| H2 | I.E. igual em UFs diferentes | ❌ | — | Etapa 5 |
| H3 | DDD válido; celular com 9 dígitos | ❌ | — | Etapa 5 |
| H4 | Plano resumo × rodapé; sufixo truncado | ❌ | — | Etapa 5 |
| H5 | Datas coerentes | 🟡 | `temporal_evidence_detector.py` (datas genéricas) | Papéis semânticos |
| I1 | Tribunal, sistema, processo | 🟡 | título do PDF lido, sem interpretação | Parser CNJ + título |
| I2 | Signatário, data, Num./mov., arquivo | ❌ | — | Projudi ✅ possível; PJe-print ✗ (S10) |
| I3 | Cruzar signatários | ❌ | — | Etapa 5 |
| I4 | "Arquivo sem carimbo de juntada" | ❌ | — | Etapa 5 |
| J1 | Gravidade por achado com regra documentada | 🟡 | severidades espalhadas e fixas | Tabela única de regras |
| J2 | Relevância por convergência e independência | ❌ | — | Etapa 6 |
| J3 | Texto de conclusão por documento (templates) | ❌ | — | Etapa 6 |
| J4 | Conclusão do lote (hipótese técnica) | ❌ | — | Etapa 6 |
| J5 | Ressalvas uma vez só | ❌ | repetidas em cada célula | Etapa 7 |

Resumo: 6 ✅ · 19 🟡 · 29 ❌.

---

## 4. Outros problemas encontrados

| # | Problema | Evidência | Impacto |
|---|---|---|---|
| O1 | **Camada de domínio importa o frontend.** `BatchExcelExportService` (domínio) depende de `AnalysisViewBuilder`, `InvestigationViewBuilder`, `InvestigationStatusResolver` e `BatchExportViewBuilder` | `batch_excel_export_service.py:35-44` | Regras de negócio (contadores do resumo, status) moram em view models; dificulta o motor de conclusão |
| O2 | Mod 10/mod 11/segmentos duplicados | `numeric_line_validator.py:203-239` × `financial_reconciliation_service.py:79-81,546-566` | Risco de divergência |
| O3 | Regras de invalidez duplicadas | `_structural_invalidity_reason` (`barcode_numeric_line_detector.py:807`) × validador | Duas fontes de verdade (S2) |
| O4 | Limiares mágicos sem configuração central | `0.80`, `100/75/55/24 px`, `160`, `0.35`, `60`, `500`, `125` (`barcode_numeric_line_detector.py:34-39,584,928-931,1011-1013`); `70.0` (`financial_reconciliation_service.py:108`); `80`, `54`, `35`, `140`, `18` (`document_identifier_service.py`) | Calibração opaca; coordenadas em px de render 2× acopladas ao DPI |
| O5 | Escala de coordenadas embutida (`* 2`, `/ 2`, `RENDER_SCALE 3`) em vários lugares | `barcode_numeric_line_detector.py:565,581,1028`; `document_identifier_service.py:137-138,154`; `ocr_reader.py:98,108` | Mudar o DPI do OCR quebra a geometria em silêncio |
| O6 | OCR sem pré-processamento, um DPI só (144), PSM padrão, sem whitelist; roda também em PDFs com texto nativo | `ocr_reader.py:41-47,114-129`; `analysis_context_builder.py:76-86` | Erros previsíveis (Iara 13 dígitos, "LE:", "2068"); custo desnecessário |
| O7 | Barcode em um DPI; fallbacks só sem ITF; sem registro de concordância | `barcode_reader.py:102,129` | Não atende A2 |
| O8 | Persistência em dict de classe | `analysis_memory_repository.py:10` (`_analyses = {}`) | Reiniciar o servidor apaga o que a exportação lê; o lote precisa ser reprocessado (o grafo sqlite guarda só parte, sem identificadores: `identifier_observations_available: False` no audit) |
| O9 | Código morto | `LogoFingerprint*Comparator` (não registrados); `app/api/endpoints/pdf.py` (0 linhas); `models/similarity_match.py` (0 linhas) | Ruído |
| O10 | Arquivos soltos na raiz | `*_BACKUP_*.py`, `diagnostico_cfqa*.py`, `docdna_codigo.zip`, `is and batch validation"q`, `project_tree.txt` (UTF-16) | Higiene do repositório; o zip pode conter código/dados antigos |
| O11 | `requirements/*` em UTF-16 com BOM | saída de `cat` | `pip install -r` falha em alguns ambientes |
| O12 | Sem golden test sobre PDFs reais | testes usam stubs/fakes | Regressões de OCR passam |
| O13 | ~40 asserções **fixam o comportamento "inconclusivo"** que será mudado | ex.: `tests/test_cf_qa_002_barcode_numeric_line_safety.py:125-127`, `tests/test_cf_qa_002_5_linha_invalida_contextual_red.py:170-171,277-297` | A Etapa 1 precisa reescrever esses testes (decisão D4) |
| O14 | `BatchExcelExportService` com 3914 linhas | — | As abas novas devem ir em módulos separados (`exports/laudo/*.py`) |
| O15 | Imagens sem posição na página | aba 10: X/Y = 0 para todas | Impede filtrar layout por posição |

---

## 5. Plano de implementação (Fase 2)

Cada etapa traz: código, teste unitário, golden test atualizado e um resumo do antes × depois na planilha. Impacto = efeito esperado sobre a distância até o laudo (A = alto, M = médio, B = baixo).

| Etapa | Entrega | Arquivos (novos ★ / alterados) | Testes | Impacto | Esforço |
|---|---|---|---|---|---|
| **0** | Golden test em vermelho + fixture do lote | ★`tests/golden/test_laudo_vivo.py`, ★`tests/golden/conftest.py` (roda o pipeline nos 6 PDFs uma vez, ~30 s, marcador `golden`) | todas as asserções da seção 7 marcadas `xfail(strict=True)` por etapa | — (régua) | P |
| **1** | Validador determinístico + DVs nos dois módulos + distância posicional + promoção para divergência confirmada + unificação de PAYMENT_LINE_INVALID | ★`rules/febraban.py`, `rules/numeric_line_validator.py`, `detectors/barcode_numeric_line_detector.py` (remove `_structural_invalidity_reason`; candidata por 4×12 + ITF), `models/numeric_line_validation.py` (+`violations`, `dv_by_module`, `positional_distance`), `analysis_view_builder.py:886` | unit dos validadores; reescrita das ~40 asserções de O13 (D4) | **A**: resumo sai de 0/0/7 para 0 válidas / 6 inválidas / 0 inconclusivas; divergências confirmadas = 6; S2 e S3 resolvidos | M |
| **2** | Decomposição ITF/Pix + CRC + txid + tríade Alta | ★`rules/brcode.py`, `financial_reconciliation_service.py` (consome febraban/brcode; `values` ganham `decomposition`), ★evidência `PRINTED_AMOUNT_DIVERGES_FROM_ENCODED`, `upload_document_use_case.py` (anexa a evidência) | unit TLV/CRC/txid; golden A, C, D | **A**: S4 e S5 | P-M |
| **3** | Extração cadastral estruturada + segmentação + OCR melhor | ★`services/invoice_field_extractor.py` (titular, endereço, telefone, datas, plano×2, I.E., loja); `document_identifier_service.py` (preserva `formatted_value` do débito; desempate por confiança/formato); `printed_numeric_line_reader.py` (segmenta concatenação); `ocr_reader.py` (pré-processamento com PIL: escala de cinza, autocontraste, limiarização; 3× para regiões numéricas; `tessedit_char_whitelist` em recortes numéricos; votação entre 2 passagens) | unit por extrator; golden E | **A**: S6 (pré-requisito de S7 e S9) | **G** (maior risco: OCR) |
| **4** | Similaridade de identificadores + famílias de modelo + sinais de fabricação | ★`services/identifier_similarity_engine.py`, ★`services/template_family_service.py`, ★`rules/fabrication_signals.py` | unit para Hamming, prefixo, multiconjunto, probabilidade; golden F, G | **A**: S7, S8 | M |
| **5** | Coerência de contexto + proveniência | ★`services/context_coherence_service.py` (UF loja × titular, I.E. × UF, DDD/9º dígito, plano, datas), ★`services/provenance_extractor.py` (CNJ, Projudi, PJe, e-SAJ, título do PDF), cruzamento de signatários no lote | unit com tabela DDD×UF e regex de carimbo; golden H, I | M: S9, S10 | M |
| **6** | Motor de gravidade/convergência + textos | ★`services/finding_catalog.py` (código interno → rótulo do laudo, gravidade, regra e `data_source` para independência), ★`services/convergence_engine.py`, ★`services/conclusion_writer.py` (templates determinísticos) | unit das faixas e da independência; golden J (todos ALTA) | **A**: S1 | M |
| **7** | Abas novas 01-06 + limpeza das técnicas (renumeradas 07+) | ★`app/domain/exports/laudo/*.py` (uma classe por aba), `batch_excel_export_service.py` (orquestra; corrige `_extract_comparison_document_names`; filtro de layout; tradução de códigos; ressalvas só em 01/06) | testes de estrutura do XLSX (abas, cabeçalhos, nenhuma célula "Documentos envolvidos" vazia) | **A**: S11, S12 | M-G |
| **8** | Rodar o lote, gerar a planilha, comparativo item a item com o laudo | `benchmark/COMPARATIVO.md` | golden completo verde | — | P |

**Princípios transversais:**
- Toda evidência nova traz `trace = {pdf_sha256, page, bbox, source (native|ocr|barcode), reading_confidence, rule_id}`.
- Os códigos internos continuam iguais nas abas técnicas. Rótulos do laudo só na face.
- Nada é removido. `INCONCLUSIVE` continua existindo, restrito à leitura ilegível ou de baixa confiança.

### Proposta inicial para o motor de convergência (a validar em D2)

- **Independência:** cada achado declara a `data_source` de origem: `ITF`, `PIX`, `PRINTED_LINE`, `PRINTED_AMOUNT`, `CADASTRAL_IDS`, `HEADER`, `PHONE`, `CYCLE`. Achados com a mesma `data_source` contam como **1** indício (os 4 identificadores cadastrais idênticos = 1 "reforçado").
- **Faixas:**
  - **ALTA**: ≥ 3 indícios Alta independentes;
  - **MÉDIA**: 1-2 Alta, ou ≥ 3 Média independentes;
  - **BAIXA**: só Média < 3 e/ou Baixa;
  - **SEM INDÍCIOS**: nenhum achado acima de informativo;
  - **ANÁLISE LIMITADA**: elementos-chave ilegíveis (ITF não decodificado e linha ilegível).
- **Gravidade por achado:** a tabela da seção J do enunciado, com uma ressalva. "Mesmo ITF em titulares distintos" e "mesmo Pix dinâmico em titulares distintos" só são Alta quando os titulares foram extraídos e são distintos. Sem titular, caem para Média.

---

## 6. Decisões pendentes (preciso da sua resposta antes da Etapa 1)

| ID | Pergunta | Minha recomendação |
|---|---|---|
| **D1** | Quando o cabeçalho da linha é inválido, em qual módulo contar "quantos DVs conferem"? (Creuza: mod 11 = 1/4; mod 10 = 0/4; o laudo diz 0/4) | Reportar **os dois** ("mod 10: 0/4; mod 11: 1/4") e usar como principal o módulo indicado pelo **ITF**. É o que a linha deveria ser, e reproduz o laudo. O golden test não exigiria "nenhum confere" para Creuza. |
| **D2** | Faixas e pesos do motor de convergência (seção 5) | Aprovar a proposta como v1, versionada em `finding_catalog.py`, com o texto da regra exportado na aba 06 |
| **D3** | Nomes das abas novas e renumeração das atuais para 07+ | Usar exatamente os nomes do enunciado; as atuais viram `07 - Resumo técnico` … `17 - Imagens`. Isso quebra links internos da planilha e testes que procuram "00 - Resumo"; vou ajustar os testes. |
| **D4** | Posso reescrever as ~40 asserções que fixam "inconclusivo" (O13)? | Sim, só nos casos em que a regra é determinística; manter as de OCR fraco/ambíguo |
| **D5** | Proveniência TJBA/TJRJ não está no PDF (S10). O golden test aceita "arquivo sem carimbo de juntada" + tribunal/processo pelo CNJ? Ou haverá um campo manual para colar a origem? | Golden test com o que está no arquivo; campo manual opcional numa etapa futura |
| **D6** ✅ | *Resolvida na Etapa 0:* lido em alta resolução. Titular SERGIO DIAS OLIVEIRA (Rio de Janeiro/RJ; loja Rio de Janeiro/RJ); conta 00009415872603; cliente 00008647395125; fatura **0000059731846, impressa com 13 dígitos** (anomalia do próprio documento, não erro de OCR: candidata a sinal de formato na Etapa 5); débito 92638157408-5 (10 primeiros dígitos com 0-9, uma vez cada); ciclo 06/2026 · 13/07/2026 · 26/07/2026. Pergunta original: RJ não está no laudo. Expectativas: linha `539184…` inválida (começa com 5), distância 39, pandigital; conta `00009415872603`, cliente `00008647395125`. Fatura e débito estão errados no OCR atual (13 e 12 dígitos). Você confirma visualmente os valores corretos do RJ para eu fixar no golden test? | Eu leio a imagem em alta resolução, proponho os valores e você confirma |
| **D7** | Pré-processamento de OCR: só PIL (sem dependência nova) ou adicionar `opencv-python-headless` (deskew, limiarização adaptativa)? | Começar só com PIL; avaliar o opencv se o golden test de OCR não fechar |
| **D8** | Persistência (O8): mantenho fora do escopo? | Fora do escopo; anotado como risco |
| **D9** | Remover código morto e arquivos soltos (O9, O10)? | Não nesta fase; listar e você decide |

---

## 7. Golden test: especificação ajustada aos fatos

Asserções sobre **dados do documento**, nunca sobre número de processo. Os documentos são identificados pelo titular extraído e, como fallback, pelo hash do arquivo.

```text
Todos (6):
  ITF == 84680000006096900481000112943786092506903643; segmento 4 (telecom); id. valor 6 (mod 10);
       DV geral 8 confere; valor 609,69; empresa 0048
  linha derivada == 846800000065096900481001011294378606925069036430; presente_no_documento == False
  Pix: dinâmico; PSP "santander"; recebedor "TELEFONICA BRASIL"; txid 81c0cb88-ffc3-486c-a76a-a003bfaf18c0;
       valor 1,00; CRC 3899 confere
  valor impresso 109,90 (≥ 2 ocorrências) → achado Alta "Valor impresso diverge do valor codificado"
  linha impressa: status == INVALID (nenhuma INCONCLUSIVE); 4/4 blocos pandigitais
  relevância == ALTA
Específicos:
  Ines/Maria 835271…: motivos ⊇ {segmento 3 ≠ ITF 4, 3º dígito 5 inexistente}; distância 38
  Diva 583914…: motivo "não começa com 8"; distância 39
  RJ 539184…: motivo "não começa com 8"; distância 39
  Iara 407392…: motivo "não começa com 8"; DVs 0/4 (ambos os módulos); distância 40
  Creuza 918374…: motivo "não começa com 8"; distância 41; DVs conforme D1
  débito Ines/Maria == "38175092647-8"; Creuza == "38175096241-7"; Iara == "38175094267-8"; nenhum Ambíguo/Inconclusivo
  par Ines × Maria: conta/cliente/fatura/débito EXACT → 1 indício reforçado + quadro lado a lado
  quase iguais: 00006184273586 × 00006184273589 (Hamming 1); 00006184273589 × 00006184273598 (transposição, mesmo doc);
                prefixo 3817509 em ≥ 3 débitos; débito Iara × Ines mesmo multiconjunto (4267 × 2647)
  Creuza: loja Candeias/MG × titular Candeias/BA
  Ines: telefone 45-9991-7879 com 8 dígitos
  I.E. 77452443 em ≥ 2 UFs
  provenance Projudi (Ines, Maria): signatário "Vinicius de Almeida Santana Melo", mov. 1.2, arq. CR, data de juntada
  provenance TJSP/TJBA/TJRJ: "arquivo sem carimbo de juntada" + tribunal pelo CNJ (D5)
Planilha:
  resumo: inválidas ≥ 6, divergências confirmadas ≥ 6, inconclusivas == 0
  nenhuma linha de comparação com "Documentos envolvidos" vazio
  abas 01-06 presentes; nenhum código interno em inglês nas abas 01-06
```

---

### Próximo passo

Quando D1-D9 estiverem respondidas (ou aprovadas como recomendado), começo pela **Etapa 0** (golden test em vermelho) e sigo para a **Etapa 1**.

---

## 8. Registro de execução

### Etapa 0: golden test (concluída)

- Arquivos: `tests/golden/{conftest.py, expected.py, facts.py, test_laudo_vivo.py}`.
- A fixture de sessão roda o caminho de produção (`BatchProcessor` → `BatchCrossValidationService` → `BatchExcelExportService`) sobre os 6 PDFs, com todas as escritas de `storage/` redirecionadas para um diretório temporário (~30 s). Marcador `golden` (`pytest -m "not golden"` pula).
- `facts.py` documenta o **contrato planejado** de cada etapa (nomes de campos e códigos); as etapas implementam esse contrato.
- Resultado: **59 passed / 117 xfailed (strict)**. Conferido com `--runxfail`: todo xfail falha por funcionalidade ausente, não por erro do teste.
- Os casos negativos (ex.: "loja em outra UF" só em Creuza; "celular de 8 dígitos" só em Ines) **não** levam marcador e já passam: protegem contra falso positivo.

| Etapa | xfails que ela deve virar verde |
|---|---|
| 1 | 2 (candidatas Iara/RJ) + 6×6 (linha inválida, motivos, DVs, distância, derivada, divergência) + 1 resumo = 39 |
| 2 | 6 (ITF decomposto) + 6 (Pix) + 6 (tríade Alta) = 18 |
| 3 | 6 (multi-DPI) + 3 (ids OCR) + 6 (débito) + 2 (sem ambiguidade) + 6 (campos) + 1 resumo = 24 |
| 4 | 6 + 5 (sinais) + 6 (lote) = 17 |
| 5 | 1 + 1 + 1 + 6 = 9 |
| 6 | 6 |
| 7 | 4 |

### Etapa 1: validador determinístico, DVs, distância, divergência confirmada (concluída)

- **Novo** `app/domain/rules/febraban.py`: fonte única para módulo 10/11, decomposição do código de 44, linha derivada, DVs por módulo e distância posicional. O detector, o validador e a reconciliação financeira delegam a ele (os `_modulo_10`/`_modulo_11_collection` antigos viraram delegações finas).
- **Validador**: regra violada → `INVALID` com `violations` (`FIRST_DIGIT_NOT_8`, `SEGMENT_INVALID`, `SEGMENT_MISMATCH_ITF`, `VALUE_ID_INVALID`, `BLOCK_CHECK_DIGITS`, `GENERAL_CHECK_DIGIT`) e `check_digits_by_module` (D1). `INCONCLUSIVE` fica restrito a comprimento fora do padrão, ou 48 dígitos sem o prefixo 8 e sem a inscrição em 4 blocos. O segmento é confrontado com o único ITF íntegro do documento.
- **Contexto de pagamento**: um rótulo ou ITF adjacente faz o detector revalidar a sequência como arrecadação (`payment_context=True`). Assim a regra continua morando só no validador; `_structural_invalidity_reason` foi removido.
- **Divergência confirmada** pelo critério de S3: ITF íntegro, leitura integral (OCR ≥ 80 por token, texto nativo posicionado ou duas releituras localizadas ≥ 80), associação única e distância ≥ 1 em 44 posições. Distância 0 (só o DV de bloco difere) continua `observed_mismatch`. Detalhes gravados em `evidence_details`: `positional_distance`, `differing_positions`, `derived_line`, `derived_line_found_in_document`, `line_violations`, `check_digits_by_module`.
- **Candidata**: 4 blocos de 12 impressos + um único ITF na página bastam (Iara e RJ).
- **Testes**: 36 unitários novos (`tests/domain/rules/`). As asserções antigas que fixavam "inconclusivo" foram reescritas só onde a regra é determinística (D4); permanecem as de OCR fraco, associação ambígua, ITF concorrente etc. Os scripts `benchmark_forensic.py`, `verify_forensic_upload.py` e `export_case_audit.py` aceitam o achado localizado nos dois níveis (observado/confirmado).
- **Golden**: 39 xfails da Etapa 1 viraram verdes; suíte 2241 passed / 78 xfailed.

| Planilha (lote real) | Antes | Depois |
|---|---|---|
| Linhas inválidas | 0 | **6** |
| Validações inconclusivas | 7 | **1** (concatenação de 40 dígitos de Creuza; Etapa 3) |
| Divergências confirmadas | 0 | **6** |
| Incompatibilidades observadas | 6 | 0 (promovidas) |
| Documentos com divergência linha × código | 0 | **6** |
| Candidatos com suporte contextual | 4 | **6** |
| Documentos com registros financeiros inconclusivos | 6 | 1 |
| Situação dos 6 documentos / do lote | Revisão recomendada | **Alta prioridade** |
| 03 - Evidências: severidades | 105 Informativo, 4 Médio | 99 Informativo, **6 Alto**, 4 Médio |
| 04 - Financeiro: status das linhas | 7 Inconclusiva, 6 Incompatibilidade observada | **6 Inválida, 6 Divergência identificada**, 1 Inconclusiva |
| 02 - Achados por tipo | `BARCODE_LINE_OBSERVED_MISMATCH` | `BARCODE_LINE_MISMATCH` |

### Etapa 2: ITF e Pix decompostos; tríade de valores vira achado Alto (concluída)

- **Novo** `app/domain/rules/pix_br_code.py`: TLV em bytes, CRC16-CCITT, decomposição do BR Code (ponto de iniciação, URL/PSP, txid da URL quando dinâmico, 62.05, MCC, moeda, valor, país, recebedor, cidade, CRC recebido × calculado). A reconciliação financeira delega TLV e CRC a ele.
- **Novo** `app/domain/services/payment_instrument_service.py`:
  - `analysis["payment_instruments"] = {"itf": {...}, "pix": {...}}` com todos os campos posição a posição e as ocorrências (página, índice, caixa em pontos PDF). Vários conteúdos distintos ⇒ ambíguo (vazio), nunca escolha arbitrária.
  - Achado `PRINTED_AMOUNT_DIVERGES_FROM_ENCODED` (**Alto**): lê a comparação de mesma página já feita pela reconciliação (ITF e Pix únicos, total impresso localizado com OCR ≥ 70) e dispara quando o total impresso difere de **todos** os valores codificados. Detalhes: página, valor impresso com caixa/confiança OCR, cada valor codificado com a conferência de integridade (DV geral / CRC16). Usa `value_reference` (não `reference`) para não entrar na cadeia de observação linha × ITF.
- **Triagem**: removida a frase "não equivale ao status INVALID do validador estrito" (falsa desde a Etapa 1); a triagem cita o achado de valor em lugar de "vínculo ainda não confirmado".
- **Testes**: 14 unitários novos (Pix, serviço) + 1 de triagem; reescrita da asserção que fixava "reconciliação não gera Evidence" (era exatamente uma tríade).
- **Golden**: 18 xfails da Etapa 2 viraram verdes.

| Planilha (lote real) | Depois da Etapa 1 | Depois da Etapa 2 |
|---|---|---|
| 02 - Achados por tipo | 3 tipos | 4 (+ Valor impresso diverge dos valores codificados) |
| 03 - Evidências: Alto | 6 | **12** (6 de divergência linha × código + 6 de valor) |
| Texto do achado | (não existia) | "Na página 1, o total impresso (R$ 109,90; OCR 96/100 em …) difere do valor codificado no código de barras (R$ 609,69; DV geral confere) e no QR Code Pix (R$ 1,00; CRC16 confere)…" |
| Triagem por documento | "Diferença observada entre ITF e Pix…; vínculo ainda não confirmado" + ressalva falsa sobre INVALID | "Total impresso diverge dos valores codificados… integridade conferida (ver 03 - Evidências)"; ressalva corrigida |
| Decomposição ITF/Pix | ausente | disponível na análise; entra na planilha na aba "03 - Leitura das barras" (Etapa 7) |

### Etapa 3: campos cadastrais, separação de campos colados, OCR localizado e leituras do ITF (concluída)

- **D10** (decisão do usuário, "Faixa prevalece"): a releitura da **faixa de valores** do canhoto (logo abaixo da fileira de rótulos, sem rótulo e sem fio, escala 4×, cinza com autocontraste, só dígitos) substitui a releitura de região (`OCR_REGION`) do mesmo campo. A leitura substituída fica em `superseded_readings`. Um conflito que sobra continua **AMBÍGUO**, com as leituras e as caixas.
- **Identificadores** (`DocumentIdentifierService`):
  - `propose_value_bands` só considera fileiras que contêm apenas rótulos (o canhoto), com geometria pela mediana, então ícones e fios inflados não deslocam a faixa.
  - `extract_value_bands` gera leituras `OCR_CELL` por coluna.
  - Escalonamento em 6× só para campos sem nenhuma leitura confiável.
  - O agrupamento de linhas tolera ruído no início sem encadear linhas vizinhas.
- **Débito automático**: com o campo `CONFIRMED`, a forma impressa com DV separado (`38175092647-8`) é preservada em `formatted_value`, desde que seja única entre as leituras. `value` continua só com dígitos, que é o contrato de comparação. O DV não é validado, porque o algoritmo da Vivo não é público.
- **Novo** `app/domain/services/invoice_field_extractor.py` → `analysis["invoice_fields"]`:
  - Campos: titular, CEP/cidade/UF do titular, cidade/UF e endereço da loja, I.E., telefone, mês de referência, emissão e vencimento.
  - Cada campo registra valor, status, fonte (`OCR_BOX` / `OCR_LINE`), método (rótulo ou bloco), página, caixa em pixels OCR 2×, confiança mínima das caixas do valor e confirmação pelo texto nativo.
  - **Status**: `CONFIRMED` exige uma destas condições: OCR ≥ 80; o valor aparece no texto nativo; o titular se repete no canhoto; a mesma leitura aparece em outra posição do documento; ou uma releitura local concorda com confiança ≥ 80. Duas leituras confiáveis divergentes → `AMBIGUOUS` (ambas em `readings`). Uma divergência de baixa confiança é registrada, mas não muda o status.
  - **Releitura local** (`OcrReader.read_line`, psm 7, escalas 6/5/4, alfabeto opcional): roda só em campo fraco. Exemplo: a linha de CEP do titular RJ, ilegível no OCR da página ("SAAE RIO SE SaNEIRO"), foi relida a partir da margem do bloco como "21241-051 RIO DE JANEIRO - RJ" (88–96).
- **ITF**: `BarcodeReader.reread_region` relê o recorte do símbolo em 2× e 4×. Em `payment_instruments.itf` ficam `reads` (escala, página, recorte, conteúdo) e `reads_agree`. Os 6 ITFs concordam nas 3 leituras.
- **Testes**: 28 unitários novos (faixa e supersessão 9, extrator 11, leituras do ITF 3, releitura real de linha e de barras em PDF gerado 5); dois testes de desempenho ganharam o estágio `invoice_fields`. Golden: 24 xfails da Etapa 3 resolvidos. O débito da Creuza passou a ser **ambíguo, com a leitura do laudo entre as alternativas** (D10). Novo teste de rastreabilidade de `invoice_fields`. Suíte: **2332 passed / 36 xfailed** (todos das Etapas 4–7).

| Leitura (lote real) | Antes | Depois |
|---|---|---|
| Iara: fatura / débito / cliente | inconclusivo (77) / inconclusivo (região 381750942067-8, 59) / só no texto agregado | **confirmados** (faixa 90 / 89; cliente por caixa 92) |
| RJ: conta | inconclusiva (63/77) | **confirmada** (escalonamento 6×, 90) |
| Creuza: débito | ambíguo (região 82 × caixa 31) | **ambíguo** (faixa 85 × caixa 31), leituras 38175096247-7 e 38175096241-7 registradas; a imagem mostra 38175096241-7 |
| Creuza: 40 dígitos colados | sequência inconclusiva | **campos concatenados** (débito + conta + fatura), excluída da validação |
| Campos cadastrais (6 docs × 10) | ausentes | **60/60 com valor correto**; 58 confirmados; I.E. de Creuza e RJ inconclusiva (valor certo, nenhuma leitura ≥ 80) |
| ITF | 1 leitura | 3 leituras concordantes (3× página, 2× e 4× recorte) |

| Planilha (lote real) | Depois da Etapa 2 | Depois da Etapa 3 |
|---|---|---|
| Validações inconclusivas | 1 | **0** |
| Comparações inconclusivas | 1 | **0** |
| Documentos com registros financeiros inconclusivos | 1 | **0** |
| Concatenações excluídas | 2 | **3** |
| 04 - Financeiro: status | 1 Inconclusiva, 1 Comparação inconclusiva | 0 e 0 (passam a "Não aplicável": concatenação) |
| 03 - Evidências | 116 linhas | 137 (+21 `DOCUMENT_IDENTIFIER_OBSERVED` informativos: leituras da faixa) |
| Campos cadastrais | ausentes | na análise (`invoice_fields`); entram na planilha nas abas 01/02 da Etapa 7 |

### Etapa 4: quase igualdade de identificadores, sinais de fabricação, Pix reaproveitado e famílias de modelo (concluída)

- **Novo** `app/domain/services/identifier_similarity_engine.py` (`IdentifierSimilarityEngine`). Complementa a coincidência exata por tipo, que continua no `DocumentIdentifierService`. Pares podem ser de **tipos diferentes** e do **mesmo documento**. Só entram leituras confirmadas. Cada participante leva página, fonte, confiança e trecho. Uma relação por par:
  - `TRANSPOSITION`: uma troca de dígitos vizinhos.
  - `SAME_MULTISET`: os mesmos algarismos rearranjados em ≤ 3 posições. O rearranjo global ficou de fora porque, neste lote, gerava 18 pares por acaso: os identificadores têm algarismos pouco repetidos.
  - `HAMMING`: 1 a 3 posições, no máximo 1 diferença a cada 4 algarismos significativos; zeros de preenchimento não contam.
  - `SHARED_PREFIX`: ≥ 7 algarismos significativos comuns a valores distintos de ≥ 2 documentos; registra o maior prefixo.
- **Novo** `app/domain/rules/fabrication_signals.py` + `services/fabrication_signal_service.py` → `analysis["fabrication_signals"]`:
  - `PANDIGITAL_BLOCKS`: os 4 blocos da linha confrontada com o ITF contêm 0–9. A probabilidade é calculada em tempo de execução, por inclusão-exclusão: 6,2 × 10⁻³ por bloco e 1,5 × 10⁻⁹ para 4 blocos. O texto informa também a ausência de "00".
  - `UNIQUE_DIGITS_CODE`: os 10 primeiros algarismos significativos formam uma permutação de 0–9 (10!/10¹⁰ = 3,6 × 10⁻⁴). Em campo ambíguo, só dispara se **todas** as leituras sustentarem o sinal (caso da Creuza).
  - Ambos são sinais **estatísticos** (indício técnico), com página, caixa e sistema de coordenadas.
- **Novo** `comparators/pix_dynamic_reuse_comparator.py` → `PIX_DYNAMIC_REUSED`: um achado único por txid de Pix dinâmico com CRC conferido. É **Alto** quando os titulares confirmados são distintos e Médio nos demais casos. Os achados por par de QR continuam existindo.
- **Novo** `services/template_family_service.py` → `TEMPLATE_FAMILY`: componentes conexos do grafo de artefatos fortes (mesmo ITF, mesmo Pix, mesmo identificador). Relações aproximadas não ligam documentos sozinhas, mas aparecem como reforço. Cada ligação guarda o artefato e o valor.
- **Testes**: 23 unitários novos. Golden: os 17 xfails da Etapa 4 passaram. Suíte: **2372 passed / 19 xfailed** (todos das Etapas 5–7).

| Lote real | Antes | Depois |
|---|---|---|
| Comparações de identificadores | 4 (EXACT Ines × Maria) | 4 + **6**: transposição conta × fatura (Iara, mesmo documento); 1 dígito fatura Ines/Maria × conta Iara; 2 dígitos fatura Ines/Maria × fatura Iara; rearranjo 2647 × 4267 nos débitos; prefixo 3817509 (3 docs); prefixo 61842735 (3 docs) |
| Sinais de fabricação | nenhum | 6 linhas pandigitais (1,5 × 10⁻⁹ cada); débito com 0–9 uma vez em Ines, Maria, Creuza (ambíguo, todas as leituras), Iara, RJ; RJ também na conta (9415872603) |
| Achados de lote | 15 pares de QR, sem agregação | + **1 Pix dinâmico reaproveitado** (6 docs, 6 titulares, Alto) + **1 família de modelo** (6 docs: ITF, Pix e identificadores; 6 relações aproximadas de reforço) |

| Planilha | Depois da Etapa 3 | Depois da Etapa 4 |
|---|---|---|
| 08 - Comparações | 64 linhas | **72** (+6 relações de identificadores, +1 Pix reaproveitado, +1 família) |
| Maior severidade comparativa | Médio | **Alto** (Pix dinâmico reaproveitado) |
| Sinais de fabricação | — | na análise (`fabrication_signals`). Entram na convergência (Etapa 6) e nas abas 01–03 (Etapa 7). Ainda não viram `Evidence`, para não mexer na triagem antes de os pesos serem definidos. |

### Ajuste da Etapa 2 (decisão do usuário na Etapa 5)

- Total impresso que **coincide com um** valor codificado e **diverge do outro** → `PRINTED_AMOUNT_DIVERGES_FROM_ONE_ENCODED`, **Médio**, com os dois lados em `evidence_details` (`matching` e `encoded`). Divergir de todos continua Alto. A triagem trata os dois códigos. No lote real, nada muda: 109,90 difere de 609,69 e de 1,00.

### Etapa 5: coerência de contexto e proveniência processual (concluída)

- **Novo** `services/context_coherence_service.py` → `analysis["context_findings"]`. Usa só campos `CONFIRMED` de `invoice_fields`; cada achado cita valor, página, caixa, fonte e confiança dos campos.
  - **Determinísticos**: `MOBILE_PHONE_8_DIGITS` (celular sem o nono dígito, obrigatório desde 2016); `PHONE_AREA_CODE_INVALID` (DDD fora do plano nacional); `DATE_ORDER_INCONSISTENT` (emissão depois do vencimento ou referência depois da emissão).
  - **Contextuais**: `STORE_UF_DIFFERS_FROM_HOLDER` (indica cidade homônima quando é o caso); `PHONE_AREA_CODE_OTHER_UF`.
- **Novo** `comparators/state_registration_comparator.py` → `STATE_REGISTRATION_ACROSS_UFS` (**Médio**): a mesma I.E. em lojas emissoras de UFs diferentes. Só pesam I.E. e UF confirmadas; leituras de baixa confiança do mesmo número ficam listadas à parte.
- **Novo** `services/provenance_extractor.py` → `analysis["provenance"]`:
  - **Número CNJ** (título do PDF ou nome do arquivo) com o **DV conferido por módulo 97**. O tribunal só é atribuído quando o DV confere.
  - **Carimbo Projudi**: processo, movimento, signatário (CPF mascarado), data, evento, arquivo, identificador de validação e linha de origem. Também registra se o processo do carimbo é o mesmo do arquivo.
  - **Carimbo PJe** ("Assinado eletronicamente por … Num."), quando presente.
  - **Sem carimbo**: "arquivo sem carimbo de juntada", acrescido de "impressão de tela do navegador" quando o gerador é Chrome/Edge (Skia), conforme D5.
- **Testes**: 14 unitários novos + 1 reescrito (decisão da Etapa 2). Golden: os 9 xfails da Etapa 5 passaram. Suíte: **2395 passed / 10 xfailed** (Etapas 6–7).

| Lote real | Resultado |
|---|---|
| Creuza | loja Candeias/MG × titular Candeias/BA (cidade homônima em outra UF) |
| Ines | celular 45-9991-7879 com 8 dígitos (determinístico) |
| I.E. 77452443 | 4 documentos confirmados em 3 UFs (BA, PR, SP) + leituras de baixa confiança em MG e RJ |
| Datas e DDD | coerentes nos 6 (nenhum achado) |
| Proveniência | Ines/Maria: TJPR, Projudi, Vinicius de Almeida Santana Melo, mov. 1.2, juntada 24/08/2026 e 01/09/2026, Arq. CR, processo do carimbo = arquivo. Diva: TJSP, sem carimbo. Creuza/Iara: TJBA, sem carimbo, impressão do navegador. RJ: TJRJ, PJe pelo título, sem carimbo, impressão do navegador. DV do CNJ confere nos 6. |

| Planilha | Depois da Etapa 4 | Depois da Etapa 5 |
|---|---|---|
| 08 - Comparações | 72 | **73** (+ Mesma I.E. em UFs diferentes, Médio) |
| Coerência de contexto e proveniência | — | na análise (`context_findings`, `provenance`); entram na convergência (Etapa 6) e nas abas 01/02/05 (Etapa 7) |

### Etapa 6: catálogo de achados, motor de convergência e conclusões por modelo (concluída)

- **Novo** `services/finding_catalog.py` (D2 v1): para cada código interno, guarda o rótulo do laudo, a gravidade (seção J do enunciado), a regra e a **fonte de dado** (`ITF`, `PIX`, `PRINTED_LINE`, `PRINTED_AMOUNT`, `CADASTRAL_IDS`, `HEADER`, `PHONE`, `CYCLE`). Gravidades fora da seção J ficam marcadas como `provisional`:
  - blocos pandigitais e código com algarismos únicos → Média;
  - DDD de outra UF → Baixa;
  - datas fora de ordem → Média.
  A linha inválida só por contexto (`PAYMENT_LINE_INVALID_STRUCTURE`) fica Média, porque o vínculo com o pagamento não está provado.
- **Regras de rebaixamento:**
  - "Mesmo ITF", "mesmo Pix dinâmico" e "identificadores idênticos" só são Alta com **titulares distintos confirmados**; sem isso, Média.
  - Dígitos invertidos, quase idênticos ou rearranjados são **Alta no mesmo documento** e **Média entre titulares** ("débito/conta quase idênticos aos de outro titular").
- **Novo** `services/convergence_engine.py`:
  - Um indício por fonte de dado, com a maior gravidade e a lista de achados que o sustentam (`reinforced`).
  - Faixas: ALTA (≥ 3 Alta independentes); MÉDIA (1–2 Alta ou ≥ 3 Média); BAIXA; SEM INDÍCIOS; ANÁLISE LIMITADA (sem Alta, com ITF não decodificado e linha não lida).
  - Cada achado normalizado leva a origem: referência da evidência, página, caixa, probabilidade ou campos.
  - A relevância é um campo novo (`relevance`) e não substitui status nem triagem. No upload sai com escopo "documento"; o cruzamento do lote a recalcula com escopo "lote" e a grava na análise.
- **Novo** `services/conclusion_writer.py`: modelos determinísticos para o texto por documento e para a conclusão do lote (elementos comuns, repetição integral, quase iguais, famílias, hipótese técnica). A hipótese só aparece com ITF **e** Pix repetidos entre titulares distintos. A ressalva fica num único campo (`caveat`), para as abas de conclusão e limitações.
- **Testes**: 12 unitários novos. Golden: os 6 xfails da Etapa 6 passaram. Suíte: **2413 passed / 4 xfailed** (Etapa 7).

| Documento | Relevância | Alta independentes | Média |
|---|---|---|---|
| Ines | ALTA | 5 (identificadores idênticos, mesmo ITF, Pix reaproveitado, valor, linha) | I.E. entre UFs; telefone inexistente |
| Maria | ALTA | 5 (idem) | I.E. entre UFs |
| Iara | ALTA | 5 (dígitos invertidos no mesmo documento, ITF, Pix, valor, linha) | I.E. entre UFs |
| Diva | ALTA | 4 | I.E. entre UFs |
| Creuza | ALTA | 4 | algarismos únicos no débito; loja em outra UF |
| RJ | ALTA | 4 | algarismos únicos (conta e débito) |

Conclusão do lote (gerada): "Foram analisados 6 comprovantes; 6 com relevância ALTA. Comum a todos: o mesmo código de barras (ITF 8468…3643, valor R$ 609,69); o mesmo QR Code Pix dinâmico (txid 81c0cb88-…18c0); o mesmo total impresso (R$ 109,90), diferente dos valores codificados; e a linha digitável impressa, inválida e incompatível com as barras em todos. Repetição integral: INES MILDA KUNTZ × MARIA CLAUDIA KUGLER têm código do cliente, débito automático, número da conta e número da fatura idênticos. Numeração quase idêntica: 6 relações… 1 família de modelo identificada; ela reúne 6 documentos… Hipótese técnica: documentos montados sobre um mesmo modelo, com os dados do titular trocados e o código de barras e o QR Code mantidos."

| Planilha | Depois da Etapa 5 | Depois da Etapa 6 |
|---|---|---|
| Todas as abas | — | **sem mudança**. A relevância, os indícios e os textos estão na análise (`relevance`, `convergence`, `conclusion`) e na conclusão do lote (`BatchCrossValidationService.batch_conclusion`); passam para as abas 01–06 na Etapa 7. |

### Etapa 7: abas 01–06 no padrão do laudo e renumeração das técnicas (concluída)

- **Novo** `services/laudo_sheets_builder.py`. Cria as abas 01–06 à frente da planilha e só lê resultados já produzidos (Etapas 2–6), sem rodar detectores. A identidade visual (24184F/29366B) é a mesma das abas técnicas. Na face da planilha só entram rótulos do laudo; os códigos internos ficam nas abas 07+.
  - **01 - Conclusão**: sentenças da conclusão do lote; quadro-resumo (processo, titular, tribunal, principais inconsistências, relevância colorida, arquivo); conclusão por documento; ressalva (única ocorrência fora da 06).
  - **02 - Documentos e origem**: processo, DV do CNJ, tribunal e de onde foi inferido, sistema, origem da juntada (signatário, CPF mascarado, data, movimento, evento), carimbo com fonte e linha, SHA-256 e gerador do PDF.
  - **03 - Leitura das barras**: decomposição posicional do ITF (produto, segmento, identificador de valor, DV geral, valor, empresa, campo livre, linha derivada e concordância das releituras) e do BR Code (campos EMV, txid, CRC16 recebido × calculado). Um bloco por ITF ou Pix distinto, com os documentos onde foi lido.
  - **04 - Análise por documento**: dados do comprovante (valor, status, confiança, página, caixa, fonte); elementos de pagamento e identificadores, cada um com página, caixa e fonte; inconsistências numeradas [1], [2]… por gravidade. Leituras ambíguas mostram todas as alternativas, sem escolher.
  - **05 - Cruzamentos**: quadro lado a lado da repetição integral (Idêntico/Diferente); numeração quase idêntica (valores, posições, documentos, mesmo documento); elementos comuns e achados do lote com gravidade do catálogo.
  - **06 - Recomendações e limitações**: diligências geradas a partir dos achados (ofício à operadora agrupando titulares com os mesmos identificadores, varredura por ITF, txid e prefixos, origem da juntada dos arquivos sem carimbo). Limitações: ressalva, regra de relevância, modelo estatístico, gravidades provisórias, leituras sem confirmação e arquivos sem carimbo.
- A frase "não substitui perícia oficial" é retirada das descrições nas abas 04 e 05, porque a ressalva aparece uma vez em 01 e uma vez em 06.
- **Renumeração (D3):**

  | Antes | Depois |
  |---|---|
  | 00 - Resumo | 07 - Resumo técnico |
  | 01 - Documentos | 08 - Documentos |
  | 02 – 10 | 09 – 17 (mesmos nomes) |

  As referências "ver NN - …" nos motivos da triagem passaram a usar as constantes. Os scripts `audit_exported_batch.py`, `export_case_audit.py` e `validate_financial_checkpoint.py` procuram a aba pelo nome sem número e leem exportações nos dois formatos.
- **Comparações**: "Documentos envolvidos" é preenchido a partir do id da análise quando a evidência não traz nomes (58 linhas estavam vazias).
- `PAYMENT_LINE_INVALID_STRUCTURE` (Média) também ficou marcada como provisória no catálogo.
- **Testes**:
  - 8 unitários novos: ordem das abas, ressalva única, ausência de códigos internos, quadro lado a lado, origem dos identificadores, agrupamento na recomendação, robustez e remoção da ressalva.
  - 4 testes ajustados aos nomes novos das abas.
  - Golden: os 4 xfails da Etapa 7 passaram, e não resta nenhum xfail.
  - Suíte: **2425 passed / 0 xfailed**.

| Planilha | Depois da Etapa 6 | Depois da Etapa 7 |
|---|---|---|
| Abas | 11 (00–10) | 17: 01–06 do laudo + 07–17 técnicas |
| Primeira aba | 00 - Resumo | 01 - Conclusão (6 × ALTA, hipótese técnica, ressalva) |
| Abas técnicas (07–17) | — | conteúdo idêntico, desconsiderando ids e horários da execução |
| 15 - Comparações, "Documentos envolvidos" | 58 linhas vazias | 0 vazias |
| Ocorrências de "perícia oficial" nas abas 01–06 | — | 2 (01 e 06) |

### Etapa 8: execução do lote do zero e comparativo com o laudo (concluída)

- **Execução.** Os 6 PDFs passaram pelo caminho de produção, com storage isolado e sem reaproveitar análises, em ~33 s. A exportação final foi guardada em `benchmark/docdna_lote_final_etapa8.xlsx`.
- **Código.** Nenhuma mudança nesta etapa. A suíte segue com **2425 passed / 0 xfailed**, e o golden passa inteiro.
- **Novo** `benchmark/COMPARATIVO.md`: confronta as 132 afirmações do laudo (itens 2 a 8) com a planilha.
  - **95** coincidem, **17** coincidem em parte, **16** estão ausentes e **4** divergem com justificativa: DVs de Creuza (D1), origem PJe de Creuza e Iara (D5) e aplicativo bancário.
  - Relevância ALTA nos 5 documentos do laudo e no 6º (TJRJ).
  - Lacunas principais:
    - "ciclo e plano padronizados" (Baixa, 5 documentos);
    - relações de numeração de Creuza (3 diferenças em 10 algarismos e débito ambíguo);
    - linhas extras no quadro lado a lado;
    - itens (b) e (c) do ofício.
  - Nenhuma lacuna altera a relevância. A seção 6 do comparativo lista os próximos passos, com as decisões que dependem do usuário marcadas.

### Após a Etapa 8: reforço de numeração dentro da família (decisão do usuário)

- **Decisão.** O limiar global de quase igualdade **não** foi afrouxado. O critério frouxo vale só dentro de uma família de modelo, como reforço que não conta na relevância.
  - **Motivo:** numeração de operadora é emitida em faixas. "6 algarismos iniciais iguais" ocorre entre clientes legítimos, e o número de pares cresce com o quadrado do lote. No laudo, a semelhança de Creuza corrobora uma ligação já provada pelo ITF e pelo Pix.
- **`IdentifierSimilarityEngine.family_reinforcement`:**
  - relação `FAMILY_NEAR_MATCH`, aplicada só a pares de documentos distintos da mesma `TEMPLATE_FAMILY`;
  - critério: pelo menos 6 algarismos significativos iniciais comuns e 1 a 3 posições diferentes, sem o limite de 1 diferença a cada 4 algarismos;
  - pares que já têm relação estrita não se repetem;
  - severidade Informativo e marca `reinforcement`;
  - fora do catálogo, portanto ignorado pela convergência;
  - fora da contagem de apontamentos da aba 08 e dos motivos da triagem.
- **Onde aparece:** uma frase na conclusão do lote; uma seção própria na aba 05 ("não conta como indício"), com a justificativa; as linhas na aba 15.
- **No lote real:** exatamente os 2 pares do laudo 5.2 (conta de Creuza × fatura de Ines/Maria; conta de Creuza × conta de Iara), sem nenhum par a mais. Relevâncias e contagens inalteradas (Creuza: 4 Alta, 2 Média).
- **Testes:** 4 unitários e 1 golden. Suíte: **2430 passed**. COMPARATIVO atualizado: 97 coincidem, 18 em parte, 13 ausentes, 4 com justificativa.

### Campos cadastrais lidos em sequência ≠ linha digitável (pós-Fase 2)

Problema: na página de investigação, a sequência `38175092647-8 00006184673258 00006184273586 07/2026`
(débito automático, conta, fatura, mês) aparecia como "Sequência 1", com retângulo vermelho, como a linha
digitável. A classificação de domínio já estava correta (`concatenated_fields`, validação "não aplicável").

**B — classificação mais robusta (determinística)**
- Novo sinal independente da confiança dos dígitos: se a faixa visual *imediatamente* acima da sequência
  traz ≥ 2 rótulos de identificador (Cód. Débito Automático, Nº da Conta, Nº da Fatura; Mês Referência só
  como complemento), lidos com confiança ≥ 80 (OCR ou texto nativo), a sequência é de campos cadastrais.
  Proteções: distância ≤ 2 alturas e faixa sem números. Sem a segunda proteção, a linha digitável de
  Creuza era capturada (os rótulos ficam duas faixas acima dela).
- Sinais de formato (token com DV "-d" misturado a blocos simples; data MM/AAAA) ficam só como
  **corroboração** em `format_signals`. Um hífen de DV sozinho não basta: a arrecadação é comumente
  impressa em 4 blocos "11 dígitos-DV".
- Medição no lote: as faixas de identificadores de Maria e Ines → 4 rótulos (OCR + texto nativo);
  Creuza → 2 rótulos; todas as linhas digitáveis (incluindo RJ, Diva, Iara) → nenhum rótulo.
  Classificação do lote inalterada: os três casos já eram classificados por identificadores confirmados.

**A — apresentação**
- Imagem anotada: o vermelho fica reservado à linha digitável. Os campos cadastrais recebem um retângulo
  azul (#1F5FBF) e uma legenda numa faixa no pé da imagem, que não cobre nada impresso e mantém as
  coordenadas do OCR.
- Página de investigação: "Localização das sequências" é dividida em "Linha digitável e sequências
  candidatas" e "Campos cadastrais lidos em sequência (não são linha digitável)", com campo × valor e a
  base da classificação. A sequência some de "Código de barras e linha digitável" e da revisão forense.
- Planilha: sem mudança (a aba 14 já rotulava "Observação numérica — campos concatenados").
