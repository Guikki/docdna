# DocDNA — continuidade e checkpoints

Este arquivo registra trabalho verificado no repositório local. Não substitui
o código nem representa a recuperação integral das conversas anteriores.

## 2026-11-16 — CF-QA 003.9.5: cobertura da correlação e agregação

### Contexto

- Checkpoint anterior informado pelo usuário: 1.896 testes aprovados.
- O repositório já continha numerosas alterações locais; foram preservadas.
- A etapa `qr_visual_concealment_correlation` já estava implementada entre
  inspeção estrutural QR e análise de prompt injection. Seu contrato de
  performance foi preservado.

### Mudanças

- Adicionados 17 casos diretos para `QrVisualConcealmentCorrelator`, cobrindo
  remoção de evidência tipográfica de grupo confirmado e preservação em casos
  de incerteza, truncamento, payload divergente, hash incompatível, página,
  fonte ou região diferente, evidências incompletas/reordenadas e texto
  instrucional misturado com bits.
- Os testes verificam a preservação de texto branco, baixo contraste e texto
  minúsculo independente. Usam registros estruturais sintéticos já confirmados;
  não validam reconstrução ou decodificação real de QR.
- Corrigido `BatchFindingAggregationService._aggregate_visual_concealment()`:
  `low_contrast_text_findings` agora participa das ocorrências, documentos
  afetados, prevalência e confiança máxima de ocultação visual.
- Adicionados dois testes de regressão: documento apenas com baixo contraste
  e lote com achados mistos. Nenhuma aba Excel foi criada.

### Validação executada

Ambiente confirmado pelo PyCharm: Python 3.12.10 em `.venv`, gerenciador `pip`.

Antes da correção, o comando abaixo apresentou **2 failed, 26 passed**:

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider tests/domain/concealment/services/test_qr_visual_concealment_correlator.py tests/domain/services/test_batch_finding_aggregation_service.py
```

As duas falhas demonstraram a omissão de baixo contraste na agregação.
Após a correção, foi executada a suíte completa:

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider
```

Resultado: **1.915 passed in 54.99s**. Verificação de whitespace dos dois
arquivos rastreados alterados: `git diff --check`, sem erros.

### Limitações e próximos passos

- Não houve validação funcional dos cinco PDFs históricos nem comparação com
  laudo externo; não se conclui que os 195 alertas históricos eram falsos.
- O filtro `_span_is_qr_graphics()` da análise de prompt injection ainda usa
  critérios geométricos menos estritos que o correlacionador de ocultação.
  Caracterizar e reconciliar esse contrato em alteração separada.
- Auditar/expor `qr_structural_findings` nos dashboards e no Excel, incluindo
  justificativa rastreável da correlação e estados inconclusivos.
- Avaliar a preservação de coordenadas nas evidências de texto minúsculo.
- Validar decodificação real e casos variados, preservando alertas independentes
  e análise semântica de payloads potencialmente maliciosos.
- Nenhum commit, push ou upgrade de dependências foi executado.

## 2026-11-16 — auditoria funcional do lote f502ebd5 e melhorias de triagem

### Identidade e escopo

- Localizado `storage/reports/batches/docdna_lote_f502ebd5.xlsx`.
- Os seis PDFs em `storage/uploads/<ID da análise>.pdf` tiveram SHA-256
  conferido contra a aba `01 - Documentos`: seis correspondências exatas.
- Isso vincula os PDFs à exportação; não demonstra identidade com os processos
  diferentes citados no laudo externo. O laudo externo não foi revalidado.
- O Excel original e os PDFs originais foram preservados. Nenhum documento
  foi enviado a serviços externos.

### Diagnóstico funcional local

- Nos três PDFs com camada nativa, cada grupo matricial QR obteve
  `CONFIRMED_PAYLOAD_MATCH` usando os leitores/decodificadores reais. Cada um
  passou de 65 para zero evidências tipográficas após a correlação.
- Os três PDFs escaneados não possuíam texto nativo nem alertas tipográficos
  nessa análise. Os detectores nativos não demonstram ausência de ocultação
  em imagens rasterizadas.
- A segmentação textual do OCR separava blocos numéricos que estavam na mesma
  linha visual. Foram recuperados candidatos adicionais de 48 dígitos nos
  três PDFs escaneados: comprimentos [40] → [40,48], [] → [48], [] → [48].
- Todos os candidatos numéricos dessa auditoria continuam INCONCLUSIVE no
  validador estrito. Captura não equivale a validação ou confirmação de fraude.
- Conta/cliente foram extraídos, mas titular e débito automático continuaram
  não identificados nos seis documentos. Parte das faturas também não foi
  lida. Esses campos não foram inferidos a partir de outros arquivos.

### Alterações

- `PrintedNumericLineReader.read()` aceita opcionalmente `ocr_text_boxes`.
  Complementa o texto agregado com quatro blocos ASCII de 12 dígitos próximos
  na mesma linha/página. Não altera dígitos, não fatia fluxos maiores e não
  flexibiliza `NumericLineValidator`. O builder de contexto fornece as caixas.
- Dashboard do lote: resumo comparativo independente, com maior severidade,
  documentos afetados e documentos sem achados individuais que possuem
  apontamentos comparativos. A classificação individual foi preservada.
- Excel: findings `PAYMENT_LINE_INVALID_STRUCTURE` participam da justificativa
  de triagem, com referência a `03 - Evidências` e explicação da diferença
  frente ao status INVALID estrito. A contagem de validações não foi adulterada.
- Campos cadastrais não extraídos são explicitados como limitações na triagem,
  quando há identificadores observados. Ausência de leitura não aumenta por
  si só a prioridade nem significa ausência do campo no PDF.
- Descrição QR passou a "Mesmo conteúdo QR com imagens diferentes". O código
  persistido `QRCODE_REGENERATED` e a severidade foram preservados. O texto
  esclarece que a causa da diferença visual não foi determinada.
- Adicionado `scripts/audit_exported_batch.py`: auditoria local reproduzível,
  com bloqueio de inspeção quando o PDF falta ou seu hash diverge. Registra
  falhas separadamente, sem convertê-las em ausência de findings.
- Nenhuma aba Excel adicional foi criada.

### Validação executada na versão final

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider
```

Resultado: **1.931 passed in 51.83s** (16 testes novos desde o checkpoint 1.915).
Os testes abrangem geometria com controles negativos, integração de export,
triagem contextual e integridade da auditoria. `git diff --check` dos arquivos
rastreados envolvidos passou. Não foi realizada inspeção visual em navegador.

```powershell
& '.\.venv\Scripts\python.exe' -B -m scripts.audit_exported_batch --workbook storage/reports/batches/docdna_lote_f502ebd5.xlsx --output storage/reports/audits/f502ebd5/audit_current.json
```

Resultado: **INSPECTED_HASH_VERIFIED: 6**. O JSON local contém hashes e métricas,
sem payloads QR. Arquivos de auditoria em `storage/reports` permanecem ignorados
pelo Git. A auditoria executa extração e correlação; não recria o lote original,
não atualiza repositórios em memória e não equivale ao processamento completo
de um novo lote ou à revisão visual humana das regiões detectadas.

### Continuidade

- Reprocessar os seis documentos em um novo lote para conferir as novas
  localizações, findings contextuais, dashboard e exportação integrada.
- Investigar OCR localizado dos campos cadastrais não lidos, com recortes
  generalizáveis e controles negativos; não preencher dados por semelhança.
- Ampliar controles reais de ocultação em PDFs nativos e rasterizados.
- Permanece pendente reconciliar o filtro geométrico da análise tipográfica
  de prompt injection e expor registros estruturais QR na apresentação.
- Sem commits, pushes, upgrades ou sobrescrita das alterações locais anteriores.

## 2026-11-16 — localização integral e confiança OCR no Excel

### Problemas demonstrados

- No lote `8ad01dad`, quatro candidatos de 48 dígitos tinham localização
  registrada com apenas 47. A ordenação priorizava a hipótese bancária de
  47 posições sobre o candidato integral de estrutura desconhecida.
- Na aba de localizações, a confiança OCR em 0–100 passava por um helper de
  proporções 0–1. Valores como 42,25 eram limitados a 1 e exibidos como 100%.
- Antes das correções, os testes centrais apresentaram **8 failed, 12 passed**.

### Correções controladas

- `NumericLineVisualEvidenceBuilder._build_candidate_targets()` prioriza o
  conteúdo integral. A busca de todas as ocorrências continua ativa, mantendo
  bloqueios por ambiguidade. Subseções continuam disponíveis quando o conteúdo
  integral não é encontrado. Localização não altera a validação estrutural.
- `BatchExcelExportService` converte explicitamente a confiança de localizações
  `numeric_line` de porcentagem OCR para proporção Excel. Assim, 42,25 vira
  0,4225 e 0,5 vira 0,005. Outros tipos mantêm seu contrato anterior.
- Os dados analíticos e limites de confiança do detector foram preservados.
- Adicionados 14 casos de regressão e controle.

### Testes executados

Testes centrais reproduzíveis:

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider tests/test_cf_qa_002_4_localizador_seguranca.py tests/frontend/exports/test_numeric_location_confidence_excel.py
```

O conjunto ampliado, incluindo extração/localização, contexto financeiro,
geometria ITF, corroboração nativa e baixo contraste no Excel, passou:
**55 passed in 0.84s**.

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider
```

Suíte completa: **1.945 passed in 47.22s**. `git diff --check` dos arquivos
rastreados envolvidos passou.

### Validação funcional com os seis PDFs

- Os seis hashes dos PDFs foram conferidos contra `docdna_lote_8ad01dad.xlsx`.
- Executados `BatchProcessor.process()` e `BatchExcelExportService.export()`
  reais, em processo local separado: **6 concluídos, 0 falhas**.
- Novo lote: `d9fb7647-02d9-4e04-870a-aac08888c7a2`.
- Novo Excel: `storage/reports/batches/docdna_lote_d9fb7647.xlsx`.
- Manifesto: `storage/reports/audits/8ad01dad/numeric_locations_checkpoint.json`.
- O hash do Excel original foi novamente verificado após o processamento:
  permaneceu inalterado.
- As nove localizações exportadas correspondem integralmente aos respectivos
  candidatos. Os seis candidatos de 48 dígitos preservam seus 48 dígitos.
- As nove confianças exportadas coincidem com a confiança OCR original / 100.
- Findings contextuais `PAYMENT_LINE_INVALID_STRUCTURE`: **2 → 4 documentos**.
  Os dois últimos continuam bloqueados por baixa confiança e falta de
  corroboração nativa; não foram promovidos artificialmente.
- As nove validações estritas permanecem inconclusivas. Não houve alteração
  para forçar divergência linha × código.
- Esse lote foi gerado em processo separado do servidor web; seu Excel está
  disponível no disco, mas seu estado em memória não foi inserido na sessão
  do servidor em execução. Não houve validação visual de navegador.

### Pendências preservadas

- Os candidatos de 40/42 dígitos oriundos de campos concatenados ainda exigem
  tratamento contextual, sem remover ocorrências legítimas indiscriminadamente.
- Aproveitar spans nativos com geometria para fatura/débito automático e
  avaliar OCR localizado para documentos escaneados.
- Corrigir a apresentação de "0/4 DVs" quando o método de cálculo não foi
  selecionado, sem tratar esse estado como quatro DVs reprovados.
- Continuam pendentes a exposição dos registros estruturais QR e controles
  reais variados de ocultação. CF-QA 003.9.5 não foi declarado concluído.
- Sem commits, pushes, upgrades ou substituição dos exports anteriores.

## 2026-11-16 — integridade numérica e identificadores posicionados

### Causa raiz e distinção implementada

O leitor encontrava candidatas pelo total de dígitos, mas não transportava
evidência de que parte delas vinha de campos diferentes da mesma linha visual.
O extrator cadastral tinha associação OCR de cabeçalho/valor, porém não recebia
spans nativos posicionados e não separava a região do valor da região do rótulo.

- `PrintedNumericLine` ganhou metadados opcionais, preservando conteúdo bruto,
  normalizado, fonte e índice. Campos comprovadamente unidos são marcados como
  `concatenated_fields`; os casos sem prova suficiente permanecem `unclassified`.
- O leitor exige ocorrência OCR integral única, pelo menos dois campos de tipos
  distintos, página e sistema de coordenadas conhecidos, valores em células
  não sobrepostas na ordem textual e na mesma linha física. Suporte OCR para
  exclusão usa o piso conservador existente de 80%; suporte nativo não recebe
  confiança OCR inventada. Não existe regra por fornecedor, processo ou valor.
- A observação concatenada permanece armazenada e localizada, mas não entra
  como linha de pagamento nos caminhos legado e canônico de comparação ITF.
  O validador mantém INCONCLUSIVE e explica por que a validação de pagamento
  não se aplica. Não foi modificado o cálculo dos padrões bancários.
- O domínio forense preserva o elemento bruto e os metadados no normalizado.
  O detector contextual não promove concatenações comprovadas a findings.
- A estrutura existente de comparação/validação/localização continua distinguindo
  candidata incerta, localização confirmada e associação financeira suficiente.
  Uma localização sozinha não demonstra linha de pagamento nem vínculo com ITF.

### Identificadores nativos e integração

- `DocumentIdentifierService` reutiliza seu motor existente de associação OCR
  para spans nativos normalizados. Internamente utiliza escala equivalente a
  Matrix(2,2); retorna `NATIVE_SPAN`, `pdf_points`, página e retângulos nativos.
  A confiança exportada desses dados é None, não um percentual OCR fabricado.
- Campos empilhados agora preservam `value_region` separada do rótulo.
- `AnalysisContextBuilder` extrai uma vez e compartilha os identificadores com
  o leitor e o contexto. O caso de uso reutiliza esses resultados.
- Metadados chegam ao schema, view model, investigação financeira, aba 01,
  justificativas da aba 04 e classificação das localizações da aba 07.
- Não foram adicionadas abas. Campos cadastrais continuam observacionais.

### Testes e controles executados

Antes da implementação: **2 failed, 3 passed in 0.15s** no módulo novo,
demonstrando a concatenação não tipificada e a ausência da região do valor.
Na fase nativa: **1 failed, 6 passed in 0.27s**, demonstrando a integração ausente.

Comando direcionado final:

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider tests/domain/readers/test_numeric_line_field_context.py tests/domain/readers/test_printed_numeric_line_reader_preservation.py tests/domain/readers/test_printed_numeric_line_reader_geometry.py tests/domain/services/test_barcode_numeric_line_candidate_selector.py tests/domain/services/test_numeric_line_forensic_element_adapter_location.py tests/test_cf_qa_002_barcode_numeric_line_red.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/test_cf_qa_002_financial_reconciliation_red.py tests/test_cf_qa_003_6_identificadores.py tests/test_cf_qa_003_8_geometria_canhoto_real.py tests/domain/concealment/services/test_qr_visual_concealment_correlator.py
```

Resultado: **152 passed in 0.45s**. Controles incluem linhas válidas de 47/48,
concatenação de 40/48, fontes/retângulos nativos, campos sem rótulo, páginas e
linhas diferentes, geometria rotacionada sem associação horizontal, repetição,
baixa confiança, comparação financeira e preservação QR/ocultação.

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider
```

Resultado final: **1.958 passed in 53.56s**; 13 casos novos desde 1.945.
`git diff --check` dos arquivos envolvidos passou.

### Validação funcional reproduzível

```powershell
& '.\.venv\Scripts\python.exe' -B -m scripts.validate_financial_checkpoint --workbook storage/reports/batches/docdna_lote_f81da90c.xlsx --reference storage/reports/batches/docdna_lote_f502ebd5.xlsx --reference storage/reports/batches/docdna_lote_8ad01dad.xlsx --output-dir storage/reports/audits/f81da90c/field_context_verified
```

Executados BatchProcessor, caso de uso, comparadores e exportador reais:
**6 concluídos, 0 falhas**, hashes dos seis PDFs conferidos contra f81da90c.
Os hashes dos três exports de referência foram preservados.

- Lote final: `fed0f92e-cf5e-4d11-9e5d-b5ae89d56653`.
- Excel: `storage/reports/batches/docdna_lote_fed0f92e.xlsx`.
- Manifesto completo: `storage/reports/audits/f81da90c/field_context_verified/checkpoint.json`.
- Dashboard do lote e seis investigações financeiras: HTTP 200 via TestClient;
  presença da explicação de campos concatenados conferida no HTML.
- Foram conferidas as abas 01, 03, 04, 07, 08 e 09. Os nove valores numéricos
  originais (conteúdo/índice/documento) e os 18 valores financeiros foram
  comparados ao baseline e preservados pelo script.

| Documento (prefixo identificador) | Antes | Depois | Campos recuperados |
|---|---|---|---|
| 0006078-36 | 42 + 48 candidatas genéricas | 42 como campos concatenados; 48 preservada | débito automático |
| 0005510-67 | 42 + 48 candidatas genéricas | 42 como campos concatenados; 48 preservada | fatura e débito automático |
| 4002640-82 | 48 candidata | 48 preservada | fatura e débito automático |
| 8004804-14 | 40 + 48 candidatas | ambas preservadas como incertas | nenhum novo campo |
| 8001785-54 | 48 candidata | preservada como incerta | nenhum novo campo |
| 0878681-35 | 48 candidata | preservada como incerta | nenhum novo campo |

As nove observações permanecem no relatório: duas são identificadas como
concatenações e sete permanecem candidatas incertas (incluindo a de 40 dígitos).
Continuam nove validações e nove comparações inconclusivas, zero INVALID e
zero MISMATCH, com quatro PAYMENT_LINE_INVALID_STRUCTURE. As diferenças
PRINTED/ITF/PIX continuam com vínculo pendente; nenhum valor foi alterado.

As comparações passaram de **62 para 64** exclusivamente por duas coincidências
DOCUMENT_IDENTIFIER_EXACT_MATCH adicionais: fatura e débito automático dos
dois primeiros documentos. ITF, QR e imagens mantiveram as contagens anteriores.
A descrição da comparação de candidatas agora explicita seus limites.

Aviso observado no experimento HTTP: StarletteDeprecationWarning sobre uso de
httpx no TestClient. Nenhuma dependência foi instalada ou atualizada. O teste
HTTP confere renderização de servidor/conteúdo, não inspeção visual em navegador.
O lote de validação viveu em processo separado do servidor web em execução.

### Continuidade e limites

O próximo experimento é OCR localizado de região identificada por cabeçalhos no
canhoto escaneado, começando pelo caso de 40 dígitos, para obter suporte suficiente
à associação de campos sem inferir dados nem usar regras por fornecedor.
Os campos faltantes continuam faltantes; os dois últimos documentos não foram
promovidos artificialmente a findings contextuais. Identidade com o laudo externo
não foi demonstrada. CF-QA 003.9.5 não foi encerrado.

Sem commits, pushes, exclusões de dados, upgrades ou alteração dos baselines.

## 2026-11-16 — continuidade do lote 67f7242f: OCR localizado e papéis numéricos

### Defeitos e escopo demonstrados

- A classificação de concatenações usava apenas caixas OCR, mesmo quando a
  observação vinha de texto nativo. Agora cada fonte utiliza sua própria
  geometria; o motor de associação existente foi preservado.
- A aba 07 chamava sequências não reconhecidas de "Linha digitável". A
  apresentação agora distingue concatenação comprovada, candidata sustentada
  por contexto e sequência inconclusiva, sem alterar os estados do validador.
- O OCR integral omitia campos em canhotos escaneados. Foram adicionados
  recortes derivados de cabeçalhos detectados, sem coordenadas fixas, fornecedor,
  processo, prefixo numérico ou valor monetário usado como regra de detecção.

### Implementação

- `PrintedNumericLineReader` recebe o documento normalizado para localizar
  observações nativas; observações OCR continuam vinculadas às caixas originais.
- `BarcodeNumericLineDetector.classify_candidates()` reutiliza os critérios de
  localização confiável, rótulo e contexto ITF existentes. Marca
  `payment_line_candidate` ou `unresolved_numeric_sequence`; mantém
  `concatenated_fields` intacto. Página, confiança observada e geometria são
  preservadas mesmo quando não há suporte para confiar na associação.
- Localização de candidata não equivale a validação nem vínculo de cobrança.
  Os metadados usam `CONTEXTUAL_NOT_PROVEN`/`UNRESOLVED` explicitamente.
- `DocumentIdentifierService.propose_ocr_regions()` utiliza cabeçalhos de
  campos já suportados e seu tamanho visual. O orçamento local é de quatro
  regiões por documento; nenhuma régua global de validação foi relaxada.
- `OcrReader.read_regions()` lê os recortes a 4x/PSM 6 e converte posições
  para a escala OCR original 2x. O OCR integral não é substituído. Páginas
  rotacionadas conservam o processamento original; o recorte adicional é
  omitido quando sua transformação não foi comprovada.
- Leituras recuperadas são `OCR_REGION`, com confiança real, configuração e
  regiões de origem. Elas não completam dígitos nem corrigem valores por heurística.
- Uma divergência observada entre OCR integral e localizado gerou um controle
  adicional: `reading_conflict`, com `alternative_readings` e justificativa.
  Ambas as leituras são preservadas; a conflitante não sustenta comparação
  cadastral nem exclusão da sequência por suposta concatenação.
- O comparador ITF conserva em metadados os três papéis:
  `payment_line_candidate`, `observed_concatenated_identifiers` e
  `unresolved_numeric_sequence`. Só concatenações comprovadas são excluídas
  dos valores comparados; sequências incertas continuam visíveis.
- Dashboard financeiro e abas 01, 03, 07 e 08 explicitam a distinção e os
  conflitos. A planilha continua unificada, sem abas novas.

### Testes efetivamente executados

Antes das mudanças: **3 failed, 14 passed in 0.37s** para integração nativa
e rótulos; **4 failed in 0.48s** para recuperação por região; posteriormente
**1 failed, 5 passed in 0.39s** para preservação do conflito entre leituras.

Comando direcionado final:

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider tests/domain/readers/test_identifier_region_ocr.py tests/domain/services/test_numeric_candidate_context_roles.py tests/domain/readers/test_numeric_line_field_context.py tests/frontend/exports/test_numeric_location_context_labels.py tests/test_cf_qa_002_barcode_numeric_line_red.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/test_cf_qa_003_4_barcode_multileitura.py tests/test_cf_qa_003_6_identificadores.py tests/test_cf_qa_003_8_geometria_canhoto_real.py tests/frontend/exports/test_numeric_location_confidence_excel.py tests/domain/concealment/services/test_qr_visual_concealment_correlator.py
```

Resultado: **112 passed in 1.42s**.

```powershell
& '.\.venv\Scripts\python.exe' -B -m pytest -q -p no:cacheprovider
```

Resultado final: **1.972 passed in 63.92s**, 14 casos novos desde 1.958.
`git diff --check` dos arquivos desta etapa passou. Os controles incluem
linhas válidas, ITF curto, páginas/linhas diferentes, baixa confiança,
transformação de coordenadas, rotação sem atribuição indevida e conflito OCR.

### Processamento real e artefatos

```powershell
& '.\.venv\Scripts\python.exe' -B -m scripts.validate_financial_checkpoint --workbook storage/reports/batches/docdna_lote_67f7242f.xlsx --reference storage/reports/batches/docdna_lote_f81da90c.xlsx --reference storage/reports/batches/docdna_lote_f502ebd5.xlsx --reference storage/reports/batches/docdna_lote_8ad01dad.xlsx --output-dir storage/reports/audits/67f7242f/ocr_context_verified
```

- Lote final: `e2d72d38-0976-40af-a76f-326af9ab6f95`.
- Excel: `storage/reports/batches/docdna_lote_e2d72d38.xlsx`.
- Manifesto: `storage/reports/audits/67f7242f/ocr_context_verified/checkpoint.json`.
- **6/6 concluídos, 0 falhas**. PDFs conferidos por SHA-256, não por ID interno.
- Os quatro exports de referência permaneceram intactos. As nove observações
  originais e os 18 registros de valores foram comparados e preservados.
- Dashboard do lote e seis páginas financeiras: HTTP 200 via TestClient.
  Não houve inspeção visual em navegador. O lote viveu em processo separado
  do servidor web; o Excel e os HTMLs locais estão disponíveis no disco.
- Abas 01, 03, 04, 07, 08 e 09 conferidas. A aba 08 identifica candidatas e
  sequências incertas por documento, incluindo a sequência BA de 40 dígitos.

### Antes/depois em relação a 67f7242f

| Indicador | Antes | Depois |
|---|---:|---:|
| Observações numéricas/localizações | 9/9 | 9/9 |
| Concatenações comprovadas | 2 | 2 |
| Candidatas com suporte contextual explicitado | sem papel separado | 4 |
| Sequências explicitamente inconclusivas | sem papel separado | 3 |
| Observações cadastrais | 19 | 24 |
| Comparativos | 64 | 64 |
| PAYMENT_LINE_INVALID_STRUCTURE | 4 | 4 |
| INVALID/MISMATCH estritos | 0/0 | 0/0 |

| Documento (prefixo) | Papéis das observações numéricas | Recuperação OCR |
|---|---|---|
| 0006078-36 | 42: concatenação; 48: candidata contextual | sem novo campo |
| 0005510-67 | 42: concatenação; 48: candidata contextual | sem novo campo |
| 4002640-82 | 48: candidata contextual | sem novo campo |
| 8004804-14 | 40: inconclusiva; 48: candidata contextual | débito automático como leitura conflitante |
| 8001785-54 | 48: inconclusiva | fatura/débito como leituras OCR, com confiança limitada |
| 0878681-35 | 48: inconclusiva | fatura/débito como leituras OCR |

As 24 observações não equivalem a 24 identificadores confirmados. No caso BA
de 40 dígitos, o OCR integral leu o fragmento normalizado `381750962417`, enquanto
o recorte leu `381750962477`. O conflito permanece visível na aba 03, com ambas
as leituras; o candidato não foi forçado a concatenação nem a linha válida.
As novas observações não criaram comparativos adicionais.

Os seis documentos continuam em revisão, com nove validações e nove comparações
estritas inconclusivas. As diferenças PRINTED/ITF/PIX mantêm vínculo pendente.
QR/ocultação não foi alterado nem declarado resolvido neste checkpoint.

### Avisos, controle de versão e continuidade

O experimento HTTP emitiu StarletteDeprecationWarning sobre httpx/TestClient.
Nenhuma dependência foi instalada ou atualizada. Uma checagem auxiliar de
texto foi refeita por codificação de literais acentuados no PowerShell; a
verificação corrigida confirmou os papéis na aba comparativa.

`git diff --stat` foi registrado em `git_diff_stat.txt` na pasta de auditoria.
Esse diff inclui mudanças preexistentes de checkpoints anteriores e não inclui
arquivos ainda não rastreados; não representa apenas esta etapa.

Próximo experimento: confrontar visualmente a célula com conflito e testar uma
segunda leitura localizada independente, mantendo as duas versões até obter
suporte suficiente. Não escolher dígitos pelo valor esperado ou pelo laudo.
Sem commits, pushes, exclusões, upgrades ou envio de PDFs a serviços externos.

## 2026-11-18 — conciliação de OCR em identificadores documentais

### Diagnóstico

- `git status --short` iniciou sem alterações. `AGENTS.md` e
  `DOCDNA_EXPORT_CF_QA_fb4a8384.md` não foram localizados no repositório.
- `DocumentIdentifierService` agrega OCR integral, spans nativos, textos
  agregados e leituras de recorte produzidas pelo `AnalysisContextBuilder`.
  A deduplicação por tipo, valor e página escolhia uma fonte pela confiança
  e descartava ocorrências distintas com o mesmo valor. O texto agregado
  equivalente também perdia sua proveniência.
- A checagem anterior só comparava o recorte com tokens integrais isolados
  em campos que já tinham geometria de valor. Assim, leituras fragmentadas
  ou parcialmente reconhecidas podiam ficar de fora. Um registro coincidente
  sem a marca de conflito podia sustentar o cruzamento cadastral.

### Implementação

- A conciliação usa tipo de campo, página e sobreposição da região do valor.
  Pontos do PDF são comparados com pixels OCR 2x quando os sistemas de
  coordenadas são compatíveis. Recortes são extraídos separadamente e cada
  leitura conserva a origem, o trecho, a confiança, as coordenadas e os
  parâmetros do recorte quando disponíveis.
- Leituras completas divergentes na mesma ocorrência ficam ambíguas. Leituras
  parciais ou sem suporte suficiente ficam inconclusivas. O piso de confiança
  OCR de 80, já usado para comparações aproximadas e contexto numérico, passa
  a valer também para coincidências exatas. Os estados descrevem a leitura
  observada, sem atestar vínculo cadastral ou autenticidade do documento.
- Leituras de regiões distintas continuam separadas. Valores distintos do
  mesmo tipo no documento suspendem o cruzamento desse tipo, inclusive quando
  falta geometria para afirmar que se trata de um conflito na mesma ocorrência.
  Os demais tipos continuam elegíveis. Observações incertas também ficam
  impedidas de justificar a exclusão de linhas numéricas por concatenação.
- O dashboard financeiro e a aba `03 - Evidências` do Excel unificado exibem
  as leituras, seus estados e a proveniência. Usam as mesmas evidências
  persistidas. Nenhuma regra depende de fornecedor.

### Validação executada

Python 3.12.10 do ambiente `.venv`, confirmado pelo PyCharm.

```powershell
& '.\.venv\Scripts\python.exe' -m pytest -q tests/domain/services/test_identifier_reconciliation.py tests/domain/readers/test_identifier_region_ocr.py tests/domain/readers/test_numeric_line_field_context.py tests/test_cf_qa_003_6_identificadores.py tests/test_cf_qa_003_7_ocr_palavra_por_palavra.py tests/test_cf_qa_003_8_geometria_canhoto_real.py tests/test_cf_qa_002_financial_excel_export.py tests/frontend/exports/test_batch_excel_triage_cfqa001.py tests/domain/builders/test_analysis_context_builder_performance.py
```

Resultado direcionado: **98 passed in 1.10s**. Controles incluem leituras
idênticas, divergentes, fragmentadas e parciais, regiões e páginas distintas,
baixa confiança, combinação com texto nativo, HTML renderizado e linhas da
aba de evidências do Excel.

```powershell
& '.\.venv\Scripts\python.exe' -m pytest -q
```

Suíte completa: **1990 passed in 52.20s**. `git diff --check` passou.

O checkpoint cobre testes automatizados com evidências sintéticas. Os lotes
históricos não foram reprocessados, e não houve inspeção visual em navegador.

## 2026-11-18 — lote e5c52e5e e propagação da seleção de identificadores

O repositório já continha as alterações locais do checkpoint anterior.
`AGENTS.md` e `DOCDNA_EXPORT_CF_QA_e5c52e5e.md` não foram localizados nas
áreas de trabalho nem no histórico Git. O checkpoint foi executado a partir
do pedido, deste registro e do Excel de referência `docdna_lote_e5c52e5e.xlsx`.

Antes da correção, o reprocessamento confirmou que o recorte de débito
automático retornava `381750962477` (confiança 82). O OCR integral retornava
`381750962417` (confiança 31), com uma aspa inicial no trecho bruto. O filtro
numérico descartava esse token e a aba 01 exibia o valor do recorte isolado.
Uma segunda falha reproduzida em teste deixava uma leitura concordante
marcada como confirmada quando a alternativa divergente estava registrada
em outra observação da mesma região.

A conciliação agora tolera aspas nas bordas do token, preserva o trecho
bruto e propaga alternativas entre observações do mesmo campo e região.
O estado da seleção no documento alimenta o cruzamento cadastral, o
dashboard financeiro e as abas 01 e 03 sem promover valores ambíguos.

Foi inspecionado um recorte local, renderizado a 6x a partir do PDF conferido
por SHA-256. A leitura adicional com PSM 7 retornou `38175096241-7`
(confiança 69); o PSM 13 não forneceu uma leitura numérica utilizável.
O recorte e essas passagens não estabeleceram um valor definitivo.

- Reprodução antes da correção: **3 falhas, 17 aprovados** em
  `tests/domain/services/test_identifier_reconciliation.py`.
- Direcionados: **78 aprovados em 0,98 s**. Incluíram conciliação, OCR por
  região, contexto numérico, comparação cadastral, dashboard e Excel.
- `python -m pytest -q`: **1.994 aprovados em 67,94 s**.
- Reprocessamento real: **6/6 PDFs concluídos**, com hash verificado.
  As nove observações numéricas, os 18 registros financeiros e os quatro
  cruzamentos cadastrais exatos desse reprocessamento foram preservados.
- No documento em questão, a aba 01 exibe **Ambíguo** e a aba 03 e o
  dashboard financeiro preservam as duas leituras. Nenhum dos dois números
  consta como identificador em um cruzamento cadastral na aba 08.
  Dashboard do lote e seis rotas financeiras responderam HTTP 200.
- Novo Excel: `storage/reports/batches/docdna_lote_de1ee5d8.xlsx`.
  Manifesto e HTMLs: `storage/reports/audits/e5c52e5e/ocr_selection_verified/`.
  O Excel de referência permaneceu com o mesmo SHA-256.

## 2026-11-18 — lote 9bf85890, linha impressa e ITF decodificado

O Excel da sétima auditoria estava disponível. `AGENTS.md` e
`DOCDNA_EXPORT_CF_QA_9bf85890.md` não foram localizados nas áreas de trabalho
nem no histórico Git. O diagnóstico usou o código, o export mestre e os
seis PDFs vinculados ao Excel por SHA-256.

Antes de alterar o comparador financeiro, o reprocessamento confirmou
`Ambíguo` no dashboard financeiro, com as duas leituras de débito automático
e nenhum valor selecionado. Nenhuma das leituras apareceu nos quatro
cruzamentos cadastrais. A lógica de conciliação OCR foi preservada neste
checkpoint.

As nove comparações paravam antes da seleção de ITF por ausência de
validação estrutural. Duas observações são concatenações identificadas
por posição, duas têm 48 dígitos com referência de arrecadação desconhecida
e cinco ficam fora dos formatos reconhecidos (uma de 40 dígitos e quatro
de 48 sem o prefixo de arrecadação aceito pelo validador atual). A mensagem
da comparação agora inclui a causa registrada pelo validador.

Para linha estruturalmente válida com ITFs distintos na mesma página, o
comparador passou a aceitar correspondência quando a linha tem uma
localização integral confiável, todos os códigos têm geometria nessa
página, apenas um conteúdo ITF satisfaz o critério existente de sobreposição
horizontal e distância vertical e o conteúdo convertido é idêntico ao do
ITF próximo. A localização ausente ou ambígua e a diferença de conteúdo
nesse cenário mantêm a comparação inconclusiva.

O teste de reprodução registrou **4 falhas e 13 aprovados** antes da
alteração. O conjunto direcionado registrou **92 aprovados em 1,81 s**.
Os controles incluem múltiplos ITFs próximos, ITF sem geometria, ITF
correspondente distante, OCR fraco, localização duplicada, QR e linhas
com impedimento estrutural.

A suíte completa, executada com `python -m pytest -q`, registrou
**2.003 aprovados em 49,07 s**. `git diff --check` passou.

O reprocessamento final concluiu **6/6 PDFs**, com nove comparações
ainda inconclusivas e a causa de cada uma conferida na aba 04 e no
HTML financeiro. O dashboard do lote e as seis investigações responderam
HTTP 200. Foram preservados as abas, as nove observações numéricas, os
18 valores financeiros, os quatro achados contextuais e as contagens
comparativas de QR, ITF, imagem e identificadores. A correspondência
por geometria exclusiva foi demonstrada em teste sintético.

Novo Excel: `storage/reports/batches/docdna_lote_3f74bf0b.xlsx`.
Manifesto e HTMLs: `storage/reports/audits/9bf85890/financial_verified/`.
O Excel de referência permaneceu com o mesmo SHA-256.

## 2026-11-26 — lote af9003ca, elegibilidade e confronto observacional

As alterações locais encontradas no início foram preservadas. O checkpoint
da oitava auditoria foi fornecido na conversa. A busca local não encontrou
`AGENTS.md` nem o laudo independente de 18 páginas. O reprocessamento de
controle `11ffaaef` reproduziu exatamente os nove status e textos de
comparação da aba 04 do `af9003ca`.

O bloqueio estava em `BarcodeNumericLineDetector.compare` e em
`NumericLineConverter.convert_to_barcode`, que condicionavam o confronto a
`VALID`. O validador emitia `INCONCLUSIVE` para duas concatenações com
evidência posicional, duas linhas de 48 dígitos com referência desconhecida,
quatro sequências de 48 dígitos com outro prefixo e uma sequência de 40
dígitos. O caminho para linhas válidas também podia declarar divergência com
um único ITF pela página comum, sem demonstrar o vínculo.

### Fluxo e contratos

- `AnalysisContextBuilder.build` liga `OcrReader.read` e `read_regions`,
  `PrintedNumericLineReader.read` e `_classify_field_concatenation`, e
  `BarcodeReader.read`. `NumericLineVisualEvidenceBuilder._locate_line` e
  `NumericLineLocation` registram a menor confiança dos tokens além da
  média. `NativeNumericLineCorroborator.confirms` fornece corroboração
  integral na mesma região quando a confiança OCR é baixa.
- `numeric_line_validation.py` e `barcode_line_comparison.py` passam a
  representar `NOT_APPLICABLE` para concatenações comprovadas. As sequências,
  posições e observações cadastrais continuam disponíveis. A triagem exclui
  esses registros do total de inconclusivos.
- `NumericLineValidator.validate` separa comprimento, prefixo, segmento e
  referência como motivos técnicos. A arrecadação conhecida verifica quatro
  DVs de bloco e o DV geral. `NumericLineConverter.collection_barcode_data`
  preserva a ordem dos dados e remove os DVs de bloco. A reconstrução pelo
  ITF de 44 dígitos verifica o DV geral antes de derivar os quatro blocos.
  O boleto de 47 dígitos conserva a regra independente dos DVs de campo.
  [Leiaute de arrecadação FEBRABAN](https://portal.febraban.org.br/pagina/3425/33/pt-br/layout-febraban)
- `BarcodeNumericLineDetector.classify_candidates` registra suporte
  contextual, insuficiência ou leituras sobrepostas em conflito.
  `compare` exige localização integral inequívoca e posição do ITF.
  Para uma diferença em arrecadação, exige um ITF de 44 dígitos na página
  e vínculo por rótulo e alinhamento ou por quatro blocos centralizados
  imediatamente acima das barras. A segunda via exige que a linha ocupe
  pelo menos 85% da largura das barras, com margens equilibradas e
  separação vertical de até 1,5 vez a altura da linha. A presença de outra
  sequência plausível na mesma região impede a seleção arbitrária.
  `OBSERVED_MISMATCH` preserva a validação original e os dados de origem.
- `BarcodeLineComparisonResponse` e `AnalysisViewBuilder.build` propagam
  o novo resultado e sua proveniência. `InvestigationViewBuilder._build_financial_card`
  distingue a incompatibilidade observada. A rota `batch_result` e os
  templates `batch_result.html` e `investigation_detail.html` exibem as
  duas leituras, o método e os contadores. `BatchExportViewBuilder.build`
  agrega os mesmos indicadores e `BatchExcelExportService._build_summary_sheet`
  e `_build_financial_sheet` os registram nas abas existentes. O confronto
  traz conteúdo bruto, SHA-256 do PDF, página, duas caixas, fontes e confiança.
- `DuplicateItfDifferentNumericLineComparator.compare` mantém observações
  inconclusivas como evidência documental e exclui concatenações comprovadas
  da assinatura. O achado tem severidade média e seu escopo de confiança
  cobre a igualdade do ITF e os valores observados. O catálogo de apresentação
  explicita esse método. O fluxo de QR, incluindo
  `QrMatrixPayloadCorrelator.inspect`, e a reconciliação ITF/Pix foram
  revisados quanto à separação dos resultados.

### Verificação

- Direcionados, incluindo `test_cf_qa_002_barcode_numeric_line_safety.py`,
  `test_numeric_line_field_context.py`, integração, OCR e Excel, registraram
  **274 aprovados em 1,92 s**. Os casos positivos cobrem correspondência,
  divergência vinculada, DV geral inválido, diferença limitada ao DV de
  bloco impresso e referência não suportada com vínculo visual. Os controles
  incluem dois ITFs, página distinta, OCR fraco, leituras em regiões
  coincidentes ou distintas, prefixo incompatível, boleto de 47 dígitos,
  QR e ITF curto. Um teste de Excel verifica os nove registros por motivo.
- A suíte `python -m pytest -q` registrou **2.023 aprovados em 54,29 s**.
- O reprocessamento concluiu **6/6 PDFs**, verificados previamente por
  SHA-256 contra o Excel. O resultado do confronto mudou de nove
  inconclusivos para **5 inconclusivos, 2 não aplicáveis e 2 incompatibilidades
  observadas**. As validações ficaram em sete inconclusivas e duas não
  aplicáveis. Houve zero divergências confirmadas.
- As duas incompatibilidades observadas são dos documentos `0005510` e
  `0006078`. A página 1 traz os quatro blocos imediatamente acima de um
  ITF único de arrecadação. O texto nativo corroborou a sequência na região,
  e a reconstrução a partir das barras produziu outra sequência. O
  indicador impresso desconhecido mantém a validação normativa inconclusiva.
  A inspeção dos nove recortes confirmou a disposição visual. No caso de
  40 dígitos, a região contém células cadastrais rotuladas e o processamento
  mantém a sequência inconclusiva, com as duas leituras do débito automático
  marcadas como ambíguas.
- Permaneceram os 18 valores observados, os 14 registros de leitura de
  códigos, as 79 observações cadastrais, os dez achados dos detectores e
  as 64 comparações documentais, incluindo as quatro coincidências cadastrais
  de proveniência `NATIVE_SPAN`. Os seis documentos seguem com revisão
  recomendada. A rota do lote e as seis rotas financeiras responderam HTTP
  200. Os dois resultados observacionais, as duas leituras e a proveniência
  coincidem no Excel e nos HTMLs.

Excel final em `storage/reports/batches/docdna_lote_e6a70ba1.xlsx`.
Manifesto, verificação e HTMLs em
`storage/reports/audits/af9003ca/visual_link_verified/`. Recortes dos originais
em `storage/reports/audits/af9003ca/verified/recortes.png`. Os dois Excel de
referência mantiveram seus hashes.

As quatro linhas de 48 dígitos com prefixo fora do padrão de arrecadação
e a observação de 40 dígitos requerem evidência adicional para conclusão
automática. O novo confronto de diferenças cobre arrecadação de 48 × 44.
As verificações históricas de ocultação visual e Prompt Injection e a
validação em amostras maiores permanecem abertas.

## 2026-11-26 — lote c93dc8c0, verificação do ITF e severidade comparativa

O arquivo mestre foi lido integralmente. A busca local e no histórico Git
localizou o Excel `c93dc8c0`, mas não localizou
`DOCDNA_EXPORT_CF_QA_c93dc8c0.md` nem `AGENTS.md`. Este checkpoint seguiu as
cinco prioridades fornecidas na conversa e preservou as alterações locais
existentes. O lote de controle `485fccf6` reproduziu os estados do Excel de
referência antes das mudanças de apresentação.

### Verificação dos PDFs originais

- Os seis SHA-256 corresponderam ao Excel. Uma nova decodificação ZXing dos
  recortes renderizados diretamente dos originais recuperou o mesmo ITF de 44
  dígitos nos seis documentos. Um cálculo de módulo 10 separado do validador
  conferiu o DV geral e reconstruiu os quatro DVs de bloco.
- Em `0005510` e `0006078`, os quatro blocos impressos coincidiram integralmente
  com o texto nativo na região. Na página 1, a linha ocupa 93,2% da largura
  das barras e está 7 pontos acima delas. As margens e a posição conferem com
  a regra de vínculo visual. As duas linhas impressas começam com `835`.
  A reconstrução começa com `846` e difere do impresso. O indicador impresso
  `5` mantém a validação normativa inconclusiva. O resultado estabelece
  incompatibilidade documental e o vínculo visual entre linha e barras.
- Os recortes confirmaram quatro blocos nos quatro casos restantes de 48
  dígitos. Os prefixos `918`, `407`, `539` e `583` ficaram fora do padrão
  comparável. O primeiro teve confiança mínima por token de 90 e o último
  coincidiu integralmente com o texto nativo no recorte. Os casos `407`
  e `539` tiveram mínimos de 40 e 13. A sequência de 40 dígitos ocupa a
  região dos campos rotulados de débito automático, conta e fatura. O
  processamento conservou as duas leituras ambíguas do débito automático e
  a decisão inconclusiva. As duas concatenações posicionalmente comprovadas
  seguiram como não aplicáveis.

### Correção e testes

- `BatchExcelExportService._build_summary_sheet`, `batch_result.html` e
  `batch_comparison.html` chamam o indicador de **Maior severidade
  comparativa**. `EvidenceReport.highest_severity` calcula o máximo. Na aba
  08, a distribuição é 42 Informativos, 11 Médios e 11 Baixos. O máximo
  continua Médio. Quatro dos 42 informativos são coincidências cadastrais
  acrescentadas à aba 08, fora dos 60 achados do relatório comparativo.
  O resumo do dashboard exibe as contagens das severidades presentes no
  relatório.
- `AnalysisViewBuilder.build` associa o status da validação normativa ao
  confronto pelo índice da linha. `investigation_detail.html` e
  `batch_result.html` exibem esse status junto da incompatibilidade
  observada, do escopo documental, das duas leituras e da proveniência.
  A classificação analítica dos seis documentos segue em revisão
  recomendada. Os contratos de OCR, conciliação cadastral, QR e associação
  financeira foram preservados.
- `test_batch_comparative_export_regression.py` verifica o máximo em um
  Excel com maioria de registros informativos.
  `test_cf_qa_002_barcode_numeric_line_safety.py` testa quatro blocos em
  posição equivalente com prefixo compatível e incompatível. Os controles
  existentes incluem 40/42 dígitos, leituras OCR conflitantes, ITF curto,
  múltiplos códigos, outras páginas e boletos de 47 dígitos.
- No Python 3.12.10 do PyCharm, **117 testes direcionados passaram em
  1,26 s**. `python -m pytest -q` registrou **2.028 aprovados em 66,92 s**.
  `git diff --check` passou.

O lote final `27a42793` concluiu os seis PDFs. O confronto conservou **duas
incompatibilidades observadas, duas ocorrências não aplicáveis, cinco
inconclusivas e zero divergências confirmadas**. A aba 04 preservou os
nove textos, estados, leituras e proveniências comparadas. Foram conferidos
79 registros cadastrais, 14 leituras técnicas de código, dez achados de
detector, 64 comparações e as quatro coincidências de fonte `NATIVE_SPAN`.
O dashboard e as seis investigações financeiras retornaram HTTP 200 via
TestClient. A verificação conferiu os novos rótulos e a proveniência no
HTML renderizado pelo servidor.

- Excel em `storage/reports/batches/docdna_lote_27a42793.xlsx`.
- Manifesto, HTML e verificação em `storage/reports/audits/c93dc8c0/verified/`.
- Recortes e verificação técnica em `storage/reports/audits/c93dc8c0/`.

As cinco comparações inconclusivas exigem evidência adicional. A reprodução
comprova o vínculo visual nos dois casos observados e deixa em aberto a
situação da cobrança, a autenticidade e a hipótese de fraude.

## 2026-11-26 — lote 7920a374, confrontos inconclusivos e ordem cadastral

O arquivo mestre foi lido integralmente. A busca no projeto e no histórico
Git encontrou o Excel de referência, mas não localizou
`DOCDNA_EXPORT_CF_QA_7920a374.md` nem `AGENTS.md`. O trabalho seguiu as
prioridades do pedido e preservou as alterações locais preexistentes.

### Cinco confrontos inconclusivos

Os seis PDFs tiveram SHA-256 conferido antes da inspeção. Uma nova
decodificação dos recortes das barras recuperou em todos o mesmo ITF de
44 dígitos. O cálculo separado conferiu o DV geral e os quatro blocos.
As cinco sequências abaixo vieram do OCR da página. O experimento
releu as regiões a 4× e 6× com PSM 7 e consultou as palavras do texto
nativo na mesma região.

| Documento e sequência | OCR original, mínimo por token | Origem e releitura | Posição e motivo da inconclusão |
|---|---:|---|---|
| `8004804`, 40 dígitos | 25 | Campos rotulados de débito automático, conta e fatura. Os dois recortes renderizados não reproduziram os 40 dígitos. | Cerca de 32,7 pt acima das barras. Comprimento fora do padrão e conflito no identificador de débito automático. |
| `8004804`, `918…` | 90 | As duas releituras reproduziram os 48 dígitos. | 7,7 pt acima das barras. Prefixo incompatível e geometria insuficiente para a regra de legenda direta. |
| `8001785`, `407…` | 40 | Ao retirar da margem do recorte a faixa que alcançava o ITF, a leitura a 4× coincidiu. A leitura a 6× não confirmou o conteúdo integral. | 3,7 pt acima das barras. Prefixo incompatível e geometria insuficiente. |
| `0878681`, `539…` | 13 | A releitura a 4× coincidiu. A de 6× alterou dígitos. | 7,7 pt acima das barras. Prefixo incompatível e geometria insuficiente. |
| `4002640`, `583…` | 0 | As duas releituras coincidiram. O texto nativo também confirmou integralmente a sequência. | 7,3 pt acima das barras. Prefixo incompatível e geometria insuficiente. |

Os quatro casos de 48 dígitos mostram quatro blocos impressos acima das
barras, mas não atendem à regra da legenda centralizada nas caixas
medidas. A proximidade sozinha é insuficiente para o confronto. O caso
de 40 dígitos conserva as duas alternativas do OCR cadastral. Os critérios
financeiros permaneceram os mesmos.

### Correção estrutural e resultado

`DocumentIdentifierService.compare` processava tipos e valores na ordem de
inserção e `_participants` ordenava pelo ID da análise. IDs novos podiam
inverter os participantes e a proveniência. Tipos e valores agora são
percorridos em ordem estável. Participantes são ordenados pelo nome do
arquivo, com SHA-256 para desempatar nomes iguais e o ID como último
desempate. O Excel preserva a associação entre participante e fonte.

Os testes em `test_identifier_reconciliation.py` reproduziram duas falhas
antes da correção, com nomes distintos e nomes iguais. O controle negativo
verifica que inverter leituras conflitantes continua impedindo o cruzamento.
Foram **140 testes direcionados aprovados em 1,37 s** e **2.031 aprovados
em 69,86 s** na suíte completa `python -m pytest -q`.

O reprocessamento `72a2f052` concluiu os seis PDFs. As quatro coincidências
cadastrais mantiveram conteúdo e fonte `NATIVE_SPAN`. A ordem por tipo e a
ordem dos participantes se mantiveram ao trocar os IDs e inverter a entrada
das observações reais. Foram preservadas as 64 comparações, as 79 observações
cadastrais, as 14 leituras de códigos e os dez achados dos detectores.

As incompatibilidades observadas de `0005510` e `0006078` conservaram
corroboração integral pelo texto nativo, separação de 7 pt e cobertura de
93,2% da largura do ITF. O lote e as seis investigações financeiras
retornaram HTTP 200. A conferência do HTML verificou nos dois dashboards
as sequências, a proveniência e a validação normativa inconclusiva ao lado
da incompatibilidade observada. O Excel manteve **cinco confrontos
inconclusivos, duas concatenações não aplicáveis, duas incompatibilidades
observadas e zero divergências normativas confirmadas**.

- Excel em `storage/reports/batches/docdna_lote_72a2f052.xlsx`.
- Manifesto, HTML e verificação em `storage/reports/audits/7920a374/verified/`.
- Recortes e medições em `storage/reports/audits/7920a374/`.

## 2026-11-26 — lote 9baa599d, desempate de proveniência e caso 4002640

Os Excel `7920a374` e `9baa599d` confirmam a inversão histórica de campos,
participantes e proveniência. O código local já ordenava tipos e valores
e ordenava participantes por arquivo e SHA-256. As quatro linhas
cadastrais serializadas pelo checkout atual reproduziram a ordem de
`9baa599d`. A sequência histórica de implantações não foi inferida a
partir dos Excel. `AGENTS.md` não foi localizado.

O defeito residual reproduzido estava em `DocumentIdentifierService.compare`.
Para duas ocorrências confirmadas do mesmo valor e tipo, de mesma qualidade
e no mesmo documento, a ordem de entrada determinava a página publicada
como proveniência. O teste de três documentos falhou antes da correção
por inverter a página 1 com a página 2. O desempate agora conserva a
qualidade como critério principal e usa página conhecida, menor página,
fonte, trecho e confiança como critérios estáveis. Origem, confiança,
relações, valores e IDs continuam ligados a cada participante.

O teste sintético cobre três documentos, fontes distintas, observações
invertidas e um campo independente que compartilha o mesmo valor.
Os controles de homônimos e OCR conflitante foram mantidos. As **720
permutações** dos seis documentos arquivados, com ordem das observações
invertida, geraram serialização idêntica. A escrita isolada da aba 08
produziu as quatro coincidências esperadas com proveniência alinhada.
Os Excel de referência preservam a composição de 64 comparações e
as 56 linhas financeiras coincidem após excluir o identificador de análise.
Esse controle reaproveitou as observações arquivadas verificadas por hash e
não executou novamente os demais comparadores.

### Caso focal 4002640

O PDF original corresponde ao SHA-256 do Excel. Na página 1, o candidato
`583914…` aparece em quatro blocos acima das barras. A leitura OCR da
página teve média 22,25 e mínimo 0. O texto nativo confirmou integralmente
a sequência na mesma posição. Uma nova decodificação do recorte recuperou
o ITF de 44 dígitos do Excel. O módulo 10 confirmou o DV geral e produziu
os quatro blocos derivados.

A linha ocupa 87,7% da largura do ITF e está 7,33 pt acima das barras.
A diferença entre as margens é 22,83 pt, acima dos 6 pt de altura da linha
que a regra de legenda direta admite. A sequência começa por `5`, e o
validador não a reconhece como arrecadação. A classificação fica
**inconclusiva**. A posição sustenta a investigação, e a evidência
disponível é insuficiente para estabelecer codificação comparável e
vínculo no confronto. O controle focal com OCR fraco corroborado e
alinhamento suficiente manteve o prefixo incompatível inconclusivo.
O controle com cabeçalho comparável permitiu incompatibilidade observada,
mantendo a validação normativa inconclusiva. O comparador financeiro, as
views e o Excel não receberam regras novas.

### Testes e artefatos

- `python -m pytest -q tests/domain/services/test_identifier_reconciliation.py -k tied_provenance`
  antes da correção demonstrou **1 falha** de proveniência.
- Direcionados com `test_identifier_reconciliation.py`,
  `test_cf_qa_002_barcode_numeric_line_safety.py`,
  `test_cf_qa_003_6_identificadores.py`, `test_numeric_line_field_context.py`
  e `tests/frontend/exports` passaram com **143 testes em 1,20 s**.
  Quatro testes de ordem e conflito passaram com cada uma das sementes
  `PYTHONHASHSEED=1` e `97`.
- `python -m pytest -q` passou com **2.034 testes em 48,88 s**.
- Evidência em `storage/reports/audits/9baa599d/verification.json` e
  `storage/reports/audits/9baa599d/recorte_4002640.png`.
  O checkpoint não disparou novo lote nem alterou os Excel existentes.

## 2026-11-26 — lote 47357c3f e confronto literal de legenda de ITF

O Excel `47357c3f` foi localizado. A busca local e no histórico Git
não encontrou `DOCDNA_EXPORT_DIAGNOSTICO_CFQA_47357c3f.md` nem `AGENTS.md`.
O trabalho seguiu os critérios expressos no pedido e os contratos
registrados neste mestre.

`BarcodeNumericLineDetector.compare` encaminhava casos inconclusivos
somente quando o validador atribuía o tipo `COLLECTION`.
`_compare_linked_collection` exigia novamente o cabeçalho de arrecadação.
O candidato de 48 dígitos sem prefixo `8` era excluído antes que o
confronto avaliasse sua associação física às barras.

O confronto agora admite inscrição de 48 dígitos de formato desconhecido
como literal, quando há quatro caixas OCR com blocos completos, separados,
na mesma linha e com confiança mínima de 80 por token. A linha deve ocupar
pelo menos 85% da largura do ITF, com margem esquerda e distância vertical
de até 1,5 vez a altura da linha. A faixa entre os elementos deve estar
livre e deve existir um único ITF de 44 dígitos candidato na página, com
DV geral válido. A comparação usa os quatro blocos reconstruídos do ITF.
Nenhuma conversão é atribuída à inscrição desconhecida. A validação
normativa fica inconclusiva e o resultado, quando diferente, é
`OBSERVED_MISMATCH`. O caminho estabelecido de arrecadação foi mantido.

O teste focal em `test_cf_qa_002_barcode_numeric_line_safety.py` registrou
**1 falha e 10 controles aprovados** antes da alteração. Depois da correção,
os **253 testes direcionados passaram em 1,91 s** e
`python -m pytest -q` registrou **2.045 aprovados em 55,03 s**.
Os controles incluem OCR fraco ou conflitante, bloco ausente, outra página,
dois ITFs, ITF distante, texto entre os elementos, DV geral inválido,
concatenação e linha legítima compatível.

Foi executado o caso de uso de análise individual apenas para
`8004804-14.2026.8.05.0044.pdf`, com SHA-256 conferido contra o Excel.
A sequência `918374…` ficou em **Incompatibilidade observada**. A página 1
apresentou quatro caixas OCR com confianças 90, 90, 90 e 92, linha a
7,67 pt das barras e aproximadamente 88% da sua largura. A validação
normativa continuou inconclusiva. A sequência de 40 dígitos e as duas
leituras conflitantes do débito automático foram preservadas. O HTML
financeiro retornou HTTP 200 e a linha produzida isoladamente pelo
exportador preservou o status, as duas leituras e a proveniência.

Verificação em `storage/reports/audits/47357c3f/focal_verification.json`
e HTML em `storage/reports/audits/47357c3f/financial.html`. Os demais PDFs
não foram reprocessados e nenhum novo lote foi gerado.

## 2026-11-26 — lote 2f935864 e corroboração nativa de cada bloco

O Excel `2f935864` estava disponível. O projeto e o histórico Git não
continham `DOCDNA_EXPORT_CF_QA_2f935864.md` nem `AGENTS.md`. O trabalho
seguiu as prioridades da conversa e o histórico deste mestre.

O confronto literal validava as quatro caixas OCR, porém só admitia
confiança alta na própria leitura OCR. Em `4002640`, a localização
integral já era corroborada por texto nativo e os quatro tokens OCR
tinham o conteúdo esperado, mas a confiança média de 22,25 e mínima de 0
bloqueava o confronto. Em `8001785` e `0878681`, as menores confianças
eram 40 e 13 e a região correspondente não fornecia texto nativo dos
quatro blocos.

`BarcodeNumericLineDetector._verified_caption_support` preserva a via
de OCR forte. Para OCR fraco, `NativeNumericLineCorroborator.confirms`
passa a exigir, nessa via, uma ocorrência integral única de quatro
blocos nativos com os mesmos dígitos e sobreposição individual às quatro
caixas OCR. Os requisitos de segmentação, posição em relação às barras,
faixa livre e ITF único com DV válido foram preservados. O confronto
continua literal, e a validação normativa permanece separada.

O teste de PDF sintético em `test_cf_qa_002_7_corrobora_texto_nativo.py`
registrou **1 falha e 4 controles aprovados** antes da alteração. A
inscrição de prefixo desconhecido passou com corroboração por bloco.
Dígito diferente, texto deslocado para outra linha, ausência de nativo e
ITF concorrente ficaram inconclusivos. Os controles anteriores de OCR
forte e associação financeira também passaram. Foram **258 testes
direcionados em 2,06 s** e **2.050 testes em 50,15 s** na suíte
`python -m pytest -q`. `git diff --check` passou.

O reprocessamento conferiu o SHA-256 dos seis PDFs antes da análise.
O lote `d8abbcc8` registrou **4 incompatibilidades observadas, 3
confrontos inconclusivos, 2 não aplicáveis e 0 divergências confirmadas**.
A única mudança foi `4002640` (`583914…`), com os quatro blocos
corroborados individualmente na mesma posição. `8001785` (`407392…`),
`0878681` (`539184…`) e a sequência de 40 dígitos permaneceram
inconclusivos. As duas leituras ambíguas do débito automático, as duas
concatenações, os tipos de evidência e as 64 comparações documentais
foram preservados.

O Excel e os HTMLs do lote e das análises individuais exibiram as
quatro incompatibilidades com validação normativa inconclusiva, as
duas leituras e a proveniência. As sete rotas retornaram HTTP 200.
O Excel está em `storage/reports/batches/docdna_lote_d8abbcc8.xlsx`.
Manifesto, HTMLs e verificação estão em
`storage/reports/audits/2f935864/verified/`.

## 2026-11-27 — lote 9979292f e corroboração OCR de inscrições rasterizadas

O Excel da 14ª auditoria estava disponível. A busca local e no histórico
Git não encontrou `AGENTS.md` nem `DOCDNA_EXPORT_CF_QA_9979292f.md`.
O checkpoint usou o Excel, os PDFs conferidos por SHA-256 e o histórico
deste export.

### Critérios implementados

- A inscrição de 48 dígitos de formato desconhecido pode seguir para
  corroboração localizada quando a leitura original é fraca e há uma única
  localização integral, sem leitura sobreposta conflitante.
- A via preserva os quatro blocos e os requisitos de geometria da legenda,
  faixa livre, ITF único na página e DV geral válido. As verificações
  precedem os recortes. As vias de OCR original forte e texto nativo
  posicionado continuam disponíveis.
- Na página sem palavras nativas e sem rotação, `OcrReader` relê a região
  delimitada em 4×/PSM 7 e 5×/PSM 6, com área e tempo limitados.
  Cada passe deve retornar exatamente os quatro blocos, com os mesmos
  dígitos, confiança de pelo menos 80/100 por token e sobreposição individual
  com a caixa original de pelo menos 80% na horizontal e 50% na vertical,
  tomando a maior dimensão em cada eixo. Os dois passes usam o mesmo
  motor e medem a estabilidade da leitura sob configurações diferentes.
- O aceite gera somente incompatibilidade observada quando os blocos
  diferem do ITF reconstruído. A proveniência registra as configurações e as
  menores confianças por passe, preservando a confiança original. As regras
  normativas e a conciliação cadastral continuam separadas. A geração de
  alertas normativos não repete os recortes observacionais.

### Investigação dos três casos

| Sequência | Evidência medida | Resultado |
|---|---|---|
| `407392…` | Página sem palavras nativas. Linha a 3,67 pt do ITF e com 88,3% da largura. Em 4×, quatro blocos coincidiram e o mínimo foi 42/100. Em 5×, três blocos discordaram e o mínimo foi 33/100. | Confronto inconclusivo |
| `539184…` | Página sem palavras nativas. Linha a 7,67 pt do ITF e com 88,1% da largura. Em 4×, quatro blocos coincidiram e o mínimo foi 70/100. Em 5×, um bloco discordou e o mínimo foi 18/100. | Confronto inconclusivo |
| `381750…` | A sequência de 40 dígitos tem grupos de 12, 14 e 14. A fatura local coincidiu com um grupo no OCR de recorte (91/100). A conta local permaneceu inconclusiva (78/100) e o débito automático manteve duas leituras conflitantes. A conta em outra região não prova a origem do grupo local. | Observação inconclusiva, com indícios de concatenação |

Os dois ITFs dos casos de 48 dígitos apresentaram DV geral válido. A
geometria sustentou a investigação, mas a instabilidade dos recortes não
permitiu corroborar a sequência integral. No caso de 40 dígitos, só um
campo na região atingiu o suporte exigido pelo classificador existente.

### Validação e artefatos

- `python -m pytest -q -p no:cacheprovider`: **2.079 aprovados em 60,62 s**.
  O conjunto direcionado passou com **218 testes em 2,74 s**. A cobertura
  inclui aceite sintético, desacordo entre recortes, confiança insuficiente,
  bloco deslocado, leituras ambíguas, ITFs concorrentes, DV inválido, rotação
  e limite do recorte. `git diff --check` passou.
- Reprocessamento do Excel `9979292f` pelo script
  `scripts.validate_financial_checkpoint`: **6 concluídos, 0 falhas**.
  O lote `4e88a88c` manteve **4 incompatibilidades observadas, 3
  confrontos inconclusivos, 2 concatenações não aplicáveis e 0 divergências
  normativas confirmadas**. Os valores financeiros observados, as duas
  leituras do débito automático ambíguo e as 64 comparações documentais
  foram preservados.
- As sete rotas dos dashboards retornaram HTTP 200. Nos HTMLs individuais
  e do lote, foram conferidos os estados financeiros, o ITF e a
  proveniência das quatro incompatibilidades com validação normativa
  inconclusiva e a limitação dos dois confrontos de 48 dígitos. O painel
  individual também exibiu a leitura observada e a alternativa do débito.
  A conferência usou HTML renderizado pelo servidor e as células do Excel.
- Excel em `storage/reports/batches/docdna_lote_4e88a88c.xlsx`.
  HTMLs, manifesto e verificação em `storage/reports/audits/9979292f/final/`.
  Medições dos recortes em
  `storage/reports/audits/9979292f/checkpoint/ocr_probe.json`.

Os três casos seguem pendentes de evidência suficiente. O Excel de
referência foi preservado. Nenhum commit ou push foi executado.

## 2026-11-27 — 15ª auditoria, lote fb063fd2 e recortes por bloco

O Excel `fb063fd2` foi usado como referência, junto com este export.
`AGENTS.md` e `DOCDNA_EXPORT_CF_QA_fb063fd2.md` não foram encontrados
na busca local nem no histórico Git.

### Causas e correção

- Em `8001785-54…` (`407392…`), a primeira caixa da inscrição tinha 24 px
  de altura e as outras três tinham 12 px, com uma faixa comum de 12 px.
  `BarcodeNumericLineDetector._verified_caption_support` exigia que cada
  caixa tivesse pelo menos 75% dos 24 px da região total, ou 18 px. O fluxo
  retornava antes da corroboração OCR. Agora a faixa vertical comum precisa
  ocupar pelo menos 75% da altura mediana dos quatro blocos. A distância
  das barras é medida a partir dessa faixa. Caixas escalonadas continuam
  bloqueadas.
- Em `0878681-35…` (`539184…`), o fluxo chegava a
  `_localized_ocr_caption_support`. O OCR da linha inteira em 4×/PSM 7
  repetia os quatro blocos, mas um deles tinha 70/100. Em 5×/PSM 6, um
  bloco divergia e chegava a 18/100. A segmentação e o reconhecimento
  sobre a linha inteira não sustentavam a leitura.
- `OcrReader.read_caption_passes` passou a reler cada caixa separadamente
  em 4×/PSM 8 e 5×/PSM 13, sem restringir o alfabeto. O recorte usa até
  2 pt de margem, limitado pelos pontos médios entre os blocos e pelo topo
  das barras. A área total é limitada a 10.000 pt² e o OCR tem orçamento
  conjunto de 8 s. Cada recorte precisa produzir um token. Os oito tokens
  precisam reproduzir o conteúdo original, atingir 80/100 e se sobrepor
  às posições esperadas. Os controles de ITF, DV, ambiguidade e
  faixa livre continuam ativos. A proveniência registra os dois modos e
  seus mínimos por token.

### Resultados efetivos

- O teste da caixa inflada falhou antes da correção. Os testes direcionados
  passaram com **218 aprovados em 5,37 s** e a suíte completa passou com
  **2.081 aprovados em 56,84 s**. Os controles incluem caixas escalonadas,
  recorte deslocado, desacordo, confiança insuficiente, ITF concorrente,
  DV inválido, leitura conflitante e rotação.
- Antes de gerar o lote, foram conferidos os hashes dos seis PDFs e
  executados os leitores reais de OCR e ITF e o comparador financeiro.
  Os dois candidatos foram corroborados. Os mínimos de 4× e 5×
  foram **87/81** em `407392…` e **85/85** em `539184…`. A validação
  normativa dos dois continuou inconclusiva.
- No teste separado de `381750…` (12 + 14 + 14 dígitos), os dois recortes
  repetiram a fatura com 91/100. Os grupos do débito e da conta divergiram
  do OCR original nos dois modos, com mínimos de 0/100 e 10/100,
  respectivamente. A sequência permaneceu inconclusiva e as duas
  leituras cadastrais do débito automático foram preservadas.
- O reprocessamento final gerou o lote `a37ef4ea`, com **6 concluídos,
  0 falhas**. Os confrontos passaram de **4 para 6 incompatibilidades
  observadas** e de **3 para 1 inconclusivo**. Permaneceram **2 não
  aplicáveis**, **0 divergências normativas confirmadas** e as 64
  comparações documentais. Os quatro confrontos anteriores, os valores
  financeiros e o Excel de referência foram preservados.
- Os seis dashboards individuais e o de lote retornaram HTTP 200.
  O HTML e o Excel exibiram os dois novos confrontos com proveniência
  do OCR por bloco e validação normativa inconclusiva. O painel individual
  preservou a leitura observada e a alternativa do débito automático.

Excel em `storage/reports/batches/docdna_lote_a37ef4ea.xlsx`. Verificação
focal, medições da sequência de 40 dígitos, HTMLs e manifesto em
`storage/reports/audits/fb063fd2/`. A sequência de 40 dígitos permanece
pendente de corroboração cadastral suficiente. Nenhum commit ou push
foi executado.

## 2026-11-30 — 16ª auditoria, lote f6cae9ab e confiabilidade do OCR por bloco

O checkpoint usou o Excel `f6cae9ab`, os seis PDFs conferidos por SHA-256
e este export mestre. `AGENTS.md` e `DOCDNA_EXPORT_CF_QA_f6cae9ab.md`
não foram localizados no projeto nem no histórico Git. As prioridades
expressas no pedido orientaram a execução.

### Controles com o Tesseract real

Os controles rasterizados têm conteúdo de referência conhecido. Os dois
passes usam o mesmo Tesseract e recortam a mesma região indicada pelo OCR
original. A confiança é a pontuação do token emitida pelo motor.

| Controle | OCR da página | 4×/PSM 8 | 5×/PSM 13 |
|---|---|---|---|
| Positivo, quatro blocos numéricos | Quatro blocos corretos | Quatro corretos, mínimo 90 | Quatro corretos, mínimo 91 |
| Letra `O` em `4O7392572419` | Leu como zero, 79 | Repetiu o zero, 91 | Repetiu o zero, 92 |
| Letra `I` em `4073925724I9` | Leu como 1, 23 | Repetiu o 1, 37 | Leitura discrepante, 46 |
| Dígito extra à esquerda, fora da caixa fornecida | Detectou o dígito em token separado | Omitiu o dígito no recorte, 91 | Omitiu o dígito no recorte, 91 |

O controle com `O` demonstrou uma substituição compartilhada de alta
confiança, inclusive no OCR original. O controle de recorte demonstrou
uma omissão compartilhada no leitor de blocos, com o dígito extra
visível para o OCR da página. Esses controles isolam a leitura OCR.
A aceitação do confronto completo também depende dos filtros de
geometria, ambiguidade e vínculo com o ITF.

A mudança de produção ficou restrita à proveniência. O texto descreve
os dois passes como releituras pelo mesmo motor e explicita a possibilidade
de repetição de erro. As pontuações dos passes e a confiança original
continuam disponíveis. Os controles não sustentaram um limiar novo ou
uma promoção normativa.

### Reprocessamento e dashboards

O lote `7ee5953e` concluiu os seis PDFs com **6 incompatibilidades
observadas, 1 confronto inconclusivo, 2 não aplicáveis e 0 divergências
normativas confirmadas**. As sete rotas retornaram HTTP 200. A conferência
por arquivo e SHA-256 no HTML renderizado encontrou os seis casos nos
painéis individuais e no lote, com validação normativa inconclusiva.
Os registros `407392…` e `539184…` exibiram a limitação do mesmo motor.
As 64 comparações documentais, os valores financeiros e as observações
numéricas originais foram preservados. O script conferiu novamente o hash
do Excel de referência no fim da execução.

### Sequência de 40 dígitos e cadastro

O OCR original localizou os três grupos de 12, 14 e 14 dígitos com
confianças 31, 31 e 25. Em recortes isolados, a fatura repetiu o terceiro
grupo com 91 nos dois passes. Os recortes do primeiro grupo retornaram
leituras divergentes do original com 0 nos dois passes. Os do segundo
grupo divergiram com 10 e 14. O recorte cadastral que inclui o rótulo da
conta teve 78, e a conta corroborada em outra região não resolve a
atribuição posicional. A sequência segue inconclusiva. O débito automático
permaneceu ambíguo, sem valor selecionado, com as leituras
`381750962417` e `381750962477` disponíveis no painel financeiro.

### Testes e artefatos

- Testes direcionados de confronto, OCR, cadastro e exportação:
  **191 aprovados em 4,63 s**.
- Suíte completa com `pytest -q -p no:cacheprovider`:
  **2.081 aprovados em 65,77 s**.
- Controle rasterizado e medições em
  `storage/reports/audits/f6cae9ab/negative_controls.json`.
- Manifesto, HTMLs e verificação em
  `storage/reports/audits/f6cae9ab/final/`. Excel reprocessado em
  `storage/reports/batches/docdna_lote_7ee5953e.xlsx`.
- Nenhum commit ou push executado.

## 2026-11-30 — Controle de completude da inscrição confrontada com ITF

O controle anterior de OCR mostrou que um dígito detectado na página
podia ficar fora dos recortes por bloco. Dois testes de ponta a ponta no
comparador reproduziram a aceitação indevida com um token numérico
adjacente à esquerda ou à direita. O controle com token distante passou.

O detector usa a faixa vertical comum dos quatro blocos para verificar
tokens numéricos contíguos à inscrição na mesma página. Um token externo
a até uma altura mediana dos blocos, com sobreposição vertical de pelo
menos metade da menor altura, deixa a associação inconclusiva antes dos
recortes. O controle usa a geometria e o OCR já disponíveis, sem regras
por fornecedor. A proteção depende de o OCR da página detectar o token
extra. Um erro compartilhado de reconhecimento de glifos segue possível.

Os **191 testes direcionados passaram em 4,28 s**. A suíte completa
registrou **2.085 aprovados em 66,41 s**. O lote `d1a45e5a` concluiu os
seis PDFs verificados por SHA-256. Preservou seis incompatibilidades
observadas, uma comparação inconclusiva, duas não aplicáveis, zero
divergências normativas confirmadas e 64 comparações documentais.
Os sete dashboards retornaram HTTP 200. A aba de evidências trouxe
seis achados observacionais informativos. A sequência de 40 dígitos
permaneceu inconclusiva e as duas leituras de débito foram preservadas,
sem valor selecionado.

O Excel está em `storage/reports/batches/docdna_lote_d1a45e5a.xlsx`.
Manifesto, HTMLs e verificação estão em
`storage/reports/audits/f6cae9ab/adjacent_numeric_tokens/`.
`AGENTS.md` e `DOCDNA_MISSAO_AUTONOMA_AUDITORIA_FORENSE_18_PLUS.md`
não foram localizados. Este checkpoint comprova apenas a correção
descrita acima. A execução das etapas A–F depende do documento da missão.

## 2026-11-30 — Auditoria 19 e propagação estruturada da evidência financeira

A busca local e no histórico Git localizou este export mestre. Os arquivos
`AGENTS.md`, `DOCDNA_MISSAO_AUTONOMA_AUDITORIA_FORENSE_18_PLUS.md` e
`DOCDNA_AUDITORIA_19_PLANO_DE_DESBLOQUEIO_CODEX.md` não foram localizados.
A execução seguiu as prioridades explícitas do pedido.

Antes de reprocessar, a inspeção do código confirmou o controle de dígitos
adjacentes. Os Excel `7580f0c7`, `d1a45e5a` e `4b2ebd39` apresentavam
56 linhas financeiras, 28 colunas, 109 linhas de evidências e seis achados
observacionais. O controle contra dígitos adjacentes não muda o resultado
desse corpus. Na inspeção inicial não havia processo Python/Uvicorn nem
listener nas portas 8000/8080. A identidade do processo que gerou os
Excel históricos permanece indeterminada.

A perda estrutural ocorria na fronteira entre detector e exportador.
A geometria, página, confiança e critério estavam em texto livre na
proveniência. O exportador preenchia com valores nulos as células
técnicas do confronto. Agora o detector produz detalhes estruturados,
propagados pelo schema e pelas views. A aba 04 preenche as colunas
existentes de página, simbologia, condição e caixa do ITF e acrescenta
referência, SHA-256 do PDF, fonte, caixa da linha em OCR 2×, confiança
original e mínima por token, suporte à leitura e estado normativo.
A mesma referência baseada em hash e índices acompanha o achado existente,
os dois dashboards e a linha da aba 04. Comparações inconclusivas
continuam sem evidência de associação a um ITF.

Antes da implementação, as 17 variações de regressão falharam por ausência
dos detalhes no contrato. Após a mudança, **147 testes direcionados
passaram em 3,57 s** e **2.085 testes da suíte completa passaram em 64,70 s**.
Os controles incluem releitura divergente, confiança baixa, rotação,
ITF concorrente, DV inválido e token adjacente.

No lote `e2ab3384`, um processo novo carregou o código local e reprocessou
seis PDFs conferidos por SHA-256. Na aba 04, as colunas passaram de
28 para 39 com as mesmas 56 linhas. A aba 03 manteve 109 linhas e seis
achados observacionais. As sete rotas responderam HTTP 200. A validação
pareou cada uma das seis referências no dashboard individual, no de lote
e nas abas 03 e 04, e confirmou página, caixas, confiança OCR, fonte e
critério técnico. Permaneceram seis incompatibilidades observadas,
uma comparação inconclusiva, duas não aplicáveis e zero divergências
normativas confirmadas. A sequência de 40 dígitos permaneceu inconclusiva.
O processo local não representa uma implantação no servidor histórico.

Excel em `storage/reports/batches/docdna_lote_e2ab3384.xlsx`. Manifesto,
HTMLs, verificação e diff em
`storage/reports/audits/4b2ebd39/evidence_details/`.
Nenhum commit ou push foi executado.

## 2026-11-30 — Auditoria 20: contrato do achado, reconciliação e comparação

O Excel `72dbee11` estava disponível. A busca no projeto, nas áreas locais
e no histórico Git não localizou `AGENTS.md`,
`DOCDNA_MISSAO_AUTONOMA_AUDITORIA_FORENSE_18_PLUS.md` ou
`DOCDNA_EXPORT_CF_QA_72dbee11.md`. O escopo veio do pedido, do código
e do Excel. O relatório formal PDF segue pendente dos critérios da missão.

O detector criava os seis achados observacionais com confiança fixa de 0.0
e copiava somente a descrição do confronto. Agora `Evidence` e seu schema
transportam a referência e os detalhes do confronto. O repositório em
memória os conserva durante o ciclo da análise. A confiança global é nula
por ausência de estimativa. A confiança OCR observada e o mínimo por token
são campos separados na aba 03, com página, regra técnica, caixas e suporte
à leitura. Na investigação de evidências, cada achado liga à âncora
do confronto e à localização da linha, com imagem anotada disponível.
A associação foi conferida também no dashboard de lote e na aba 04.

Na reconciliação, a checagem de totais impressos distintos agora inclui
leituras localizadas de baixa confiança. Elas podem impedir a escolha de
um total, mas a participação de um total na comparação exige evidência
acima do piso existente. O par ITF/Pix continua disponível quando elegível.
O controle demonstrou que dois totais distintos antes geravam revisão
tripla pela exclusão antecipada do valor OCR fraco. Os valores observados
permanecem armazenados.

O comparador de ITF repetido agora associa aos participantes as referências
dos confrontos que compartilham o ITF e uma sequência incluída na comparação.
O dashboard comparativo oferece o link direto e a aba 08 preserva a
referência. O teste exclui referências de outro ITF e de campos concatenados.

- RED do contrato do achado: **3 falhas e 14 controles aprovados**.
  RED da reconciliação: **1 falha**. RED da rastreabilidade comparativa:
  **1 falha e 3 aprovados**.
- GREEN: **145 testes direcionados em 1,47 s** e **2.086 na suíte completa
  em 62,45 s**. `git diff --check` passou.
- O lote `df908bae` reprocessou os seis PDFs conferidos por SHA-256.
  Verificou seis referências em memória, schema, dashboards e Excel,
  seis links comparativos, seis imagens anotadas e 14 respostas HTTP 200.
  O Excel preservou as 109 linhas de evidência com os mesmos códigos e
  severidades e as 64 comparações documentais. Houve seis incompatibilidades
  observadas, uma inconclusiva, duas não aplicáveis e zero divergências
  normativas confirmadas. As duas leituras ambíguas do débito automático
  permaneceram disponíveis, sem valor selecionado.

Excel em `storage/reports/batches/docdna_lote_df908bae.xlsx`. Manifesto,
HTMLs e verificação em `storage/reports/audits/72dbee11/finding_contract/`.
Nenhum commit ou push foi executado.

## 2026-11-30 — Rota híbrida A + B + C: primeira integração verificável

O Excel `7b5c13d8` estava disponível. A busca no projeto, nas áreas locais
e no histórico Git não localizou `AGENTS.md`,
`DOCDNA_EXPORT_CF_QA_7b5c13d8.md`,
`DOCDNA_MISSAO_AUTONOMA_AUDITORIA_FORENSE_18_PLUS.md` ou
`DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md`. A implementação seguiu
a definição A + B + C explicitada no pedido.

- **A, motor determinístico.** O grafo projeta a validação normativa e o
  confronto documental já armazenados como resultados independentes. A
  projeção conserva estados inconclusivos, valores, justificativas e
  proveniência. Os detectores e seus limiares continuam sendo a fonte
  desses resultados.
- **B, revisão assistida.** A investigação financeira leva à tela de
  revisão. Cada decisão tem alvo validado, justificativa, revisor
  declarado, data UTC e cópia do confronto revisado. O SQLite registra
  decisões em sequência. Uma revisão posterior acrescenta um registro
  e os resultados automáticos permanecem disponíveis. O alvo liga à
  localização financeira existente quando ela está disponível.
- **C, grafo de evidências.** As rotas de análise e lote expõem nós e
  relações tipadas de contenção, avaliação, confronto e derivação.
  Achados se vinculam a um confronto por referência inequívoca. Um nó
  de conteúdo ITF compartilhado relaciona decodificações idênticas em
  documentos distintos. QR com o mesmo texto não participa desse vínculo.
- **PDF.** A rota de download gera um relatório financeiro inicial a
  partir do grafo e do histórico de revisão. O PDF traz SHA-256, estados
  normativos e observacionais, leituras, justificativas e decisões humanas.

O benchmark `scripts.benchmark_forensic` usa oito famílias sintéticas
rotuladas, com 16 variações por família e sem documentos de fornecedor.
Em 128 casos houve 16 verdadeiros positivos, 112 verdadeiros negativos,
zero falsos positivos e zero falsos negativos. Precisão e recall foram
100% nesse corpus, com cobertura de 25% pela regra que exclui
inconclusivos (16 incompatibilidades e 16 não aplicáveis entre 128).
O tempo do ensaio foi 0,0133 s, incluindo geração de casos e confronto.
O ensaio usa entradas OCR sintéticas, portanto não mede desempenho ou
generalização de OCR em documentos reais.

Passaram **140 testes direcionados em 1,72 s** e **2.089 testes na suíte
completa em 60,52 s**. Os testes de integração cobrem o ciclo HTTP, alvo
indevido, justificativa vazia, decisão fora do domínio, histórico reaberto
do banco, preservação do resultado automático, exclusão de QR e leitura
do PDF gerado. Houve o aviso de depreciação Starlette/httpx no TestClient.
`git diff --check` passou.

O lote `95805673` reprocessou os seis PDFs conferidos por SHA-256 e
preservou seis incompatibilidades observadas, uma inconclusiva, duas
não aplicáveis e as 64 comparações documentais. Foram verificadas
26 respostas HTTP 200, seis relatórios PDF e um agrupamento por ITF
idêntico. O Excel e os PDFs estão respectivamente em
`storage/reports/batches/docdna_lote_95805673.xlsx` e
`storage/reports/audits/7b5c13d8/hybrid_abc/`.

A persistência durável cobre as decisões e o snapshot de cada alvo
revisado. As análises e os lotes ainda usam os repositórios em memória.
A conta do revisor não é autenticada e o PDF é uma saída técnica inicial,
sem assinatura digital ou validação integral do CF-QA 007. Restam a
conferência da diretriz integral, um corpus real diverso com rótulos
independentes e a validação de OCR e desempenho de ponta a ponta.
Nenhum commit, push ou publicação foi executado.

## 2026-11-30 — Auditoria 22: base financeira rastreável e revisão vinculada ao alvo

O Excel `e765f053` estava disponível. A busca local e no histórico Git
não encontrou `AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md`
ou `DOCDNA_EXPORT_AUDITORIA_22_ROTA_ABC_e765f053.md`. A execução seguiu
os critérios explícitos do pedido e as decisões registradas neste mestre.

- A agregação mantém confiança sem estimativa como nula até o dashboard e
  a exportação. Um zero numérico registrado continua sendo zero. A
  prevalência e a contagem de ocorrências conservam sua base documental.
- A reconciliação registra os índices das observações efetivamente usadas
  em cada comparação e das comparações que fundamentam a decisão. O grafo
  projeta relações tipadas entre valores, códigos de origem, comparação e
  decisão. Registros legados sem índices continuam consultáveis sem
  reconstrução de vínculos. Os critérios de elegibilidade foram preservados.
- A revisão exibe a imagem anotada da linha quando vinculada à página,
  e oferece revisão das comparações monetárias com suas observações
  estruturadas. O formulário envia o SHA-256 do alvo que foi apresentado.
  Uma versão diferente retorna HTTP 409. Um registro aceito grava uma
  cópia do alvo e o hash no SQLite e conserva o resultado automático.
- O PDF inclui origem e página das observações, seus números de
  referência, comparações que fundamentam a decisão e hash dos alvos
  revisados. O avaliador `scripts.evaluate_forensic_quality` recebe JSONs
  separados de rótulos externos e predições. Ele distingue abstenção,
  ausência de predição e predição sem rótulo e calcula cobertura de
  decisão sem contar inconclusivos ou não aplicáveis.

O RED reproduziu três falhas, uma de confiança e duas de rastreabilidade
financeira. Passaram **83 testes direcionados em 1,57 s** e **2.091 testes
na suíte completa em 60,51 s**. O ensaio controlado do avaliador
reconheceu um falso positivo, dois falsos negativos (um inconclusivo
e uma predição ausente) e uma predição sem rótulo. Falta um corpus real
diverso e independentemente rotulado para medir a qualidade do DocDNA.

A demonstração de ponta a ponta usou seis PDFs conferidos por SHA-256
contra `e765f053`. O Excel foi usado apenas como manifesto de origem e
seu hash permaneceu igual. A verificação confirmou seis achados
observacionais com confiança agregada nula, seis grafos com decisão ligada
às comparações e à origem, seis imagens anotadas servidas por HTTP 200 e
seis relatórios PDF. Uma revisão monetária foi registrada em SQLite
temporário após o controle HTTP 409. A decisão persistida trouxe o mesmo
hash e snapshot e não alterou o grafo automático. Artefatos em
`storage/reports/audits/e765f053/observations_and_review/`.

A identidade do revisor permanece declarada. Não foram validadas
autenticação, assinatura digital ou persistência de análises após reinício.
Nenhum commit ou push foi executado.

## 2026-11-30 — Auditoria 23: evidência visual dupla e histórico verificável

O Excel `1076ff50` foi localizado. A busca local e no histórico Git
não encontrou `AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md`
nem `DOCDNA_EXPORT_AUDITORIA_23_ROTA_ABC_1076ff50.md`. A execução seguiu
os critérios disponíveis na solicitação. Nenhum lote dos seis PDFs
de referência foi reprocessado.

- **A, motor e reconciliação contextual.** As decisões e os limiares
  existentes foram preservados. O grafo só vincula a origem de uma
  observação monetária ao código quando índice, página e conteúdo
  coincidem. Um índice reutilizado em outra página não gera vínculo.
- **B, revisão e evidência visual.** A página mostra lado a lado a linha
  impressa e o ITF. Os recortes são renderizados da página localizada
  depois de verificar o SHA-256 dos bytes do PDF original. Fonte
  alterada, caixa fora da página e alvo sem evidência localizada
  retornam erro. A revisão registra o alvo, o documento e as observações
  e relações de origem. O formulário rejeita alterações nas dependências
  mesmo quando o registro principal é idêntico. A rota de histórico
  reabre o SQLite e verifica o hash do snapshot sem exigir a análise
  em memória. Quando a análise está ausente, a correspondência com a
  evidência atual fica indeterminada.
- **C, grafo documental.** A correlação ITF declara método de igualdade
  exata e escopo documental. Duas análises do mesmo SHA-256 não bastam
  para criar correlação entre documentos distintos. O controle de QR
  com conteúdo idêntico foi mantido.
- **PDF.** O relatório inclui os identificadores das observações de
  origem revisadas. O teste extraiu o texto do PDF e conferiu as
  referências junto da decisão humana e do resultado automático.
- **Benchmark.** `scripts.benchmark_pdf_readers` gerou cinco PDFs
  sintéticos independentes do corpus de regressão. Executou o leitor
  de barcode, o Tesseract e a extração financeira reais. Detectou três
  ITFs esperados, com zero falsos positivos e zero falsos negativos.
  Os controles foram um QR de conteúdo idêntico a um ITF e um documento
  sem código. Localizou o total na página esperada em 5/5 casos.
  Tempo total registrado: 1,55 s. Amostra pequena, gerada, sem estimativa
  de generalização em documentos reais nem de qualidade de OCR adversarial.

Passaram **150 testes direcionados em 1,75 s** e **2.092 testes na
suíte completa em 58,36 s**. Os controles HTTP verificaram os pixels dos
dois recortes, rejeição de PDF com hash alterado, caixa fora da página,
alvo datado, vínculo a código em outra página e histórico reaberto
sem a análise em memória. `git diff --check` passou. O benchmark foi
registrado em
`storage/reports/audits/1076ff50/hybrid_review_provenance/benchmark_pdf_readers.json`.

Arquivos desta rodada: `app/main.py`,
`app/domain/services/forensic_visual_evidence.py`,
`app/domain/services/forensic_evidence_graph.py`,
`app/domain/services/forensic_pdf_report.py`,
`app/frontend/templates/pages/forensic_review.html`,
`scripts/benchmark_pdf_readers.py`,
`tests/test_forensic_hybrid_integration.py` e este export.

O revisor continua sendo identificado por declaração. O hash verifica
a consistência do snapshot armazenado, sem assinatura ou autenticação.
O histórico revisado está disponível após reabrir o SQLite. O grafo
integral e os recortes ainda dependem da análise ativa. Restam o corpus
real independentemente rotulado, a persistência da análise integral e
a validação do PDF pelos critérios formais da rota. Nenhum commit, push
ou publicação externa foi executado.

## 2026-11-30 — Continuidade da auditoria 23: arquivo forense e recuperação após reinício

O Excel `1076ff50` estava disponível, e os Markdown complementares
`AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md` e
`DOCDNA_EXPORT_AUDITORIA_23_ROTA_ABC_1076ff50.md` continuaram ausentes na
busca local e no histórico Git. A execução seguiu o pedido e a rota
já registrada. Nenhum dos seis PDFs de regressão foi reprocessado.

- **A, base determinística.** A saída forense da análise passa a ter
  snapshot JSON versionado no SQLite quando há PDF local. A gravação
  antecede a publicação no repositório em memória. O identificador
  aceita gravação idêntica e rejeita uma versão diferente. A leitura
  confere versão, identidade e SHA-256 do envelope. As regras de
  detecção e os estados normativos/observacionais foram preservados.
- **B, revisão e recortes.** A tela, o histórico e os recortes da linha
  e do ITF podem ser reconstruídos sem a análise em memória. O recorte
  ainda exige o PDF original com SHA-256 conferido. O histórico compara
  o snapshot revisado com a evidência arquivada. O teste reabriu os
  bancos com um processo Python novo e verificou a revisão registrada.
- **C, grafo.** Lotes finalizados com membros arquivados registram sua
  composição. O grafo de lote agrega as projeções recuperadas e lista
  análises indisponíveis separadamente. O controle de adulteração
  do snapshot retornou HTTP 409. O upload real de dois PDFs gerados
  preservou o mesmo grafo de lote após esvaziar a memória.
- **PDF.** O relatório pode ser gerado da projeção arquivada e inclui
  o SHA-256 do grafo, além do SHA-256 do documento. Foi conferido
  após o reinício simulado e em processo novo.
- **Benchmark contextual.** O ensaio independente passou a incluir
  total na página 1 e ITF equivalente na página 2. O leitor recuperou
  o código, e a comparação contextual permaneceu ausente. Nos seis
  casos sintéticos foram quatro ITFs corretos, zero falsos positivos,
  zero falsos negativos, seis totais localizados e seis resultados
  contextuais esperados. Tempo registrado na verificação: 2,31 s.

Passaram **151 testes direcionados em 3,37 s** e **2.093 testes na
suíte completa em 64,41 s**. Houve o aviso de depreciação Starlette/httpx.
`git diff --check` passou. Verificação do upload HTTP sintético e
benchmark em
`storage/reports/audits/1076ff50/durable_forensic_chain/verification.json`.

Arquivos desta rodada: `app/main.py`,
`app/infrastructure/repositories/forensic_archive_repository.py`,
`app/infrastructure/repositories/analysis_memory_repository.py`,
`app/infrastructure/repositories/batch_memory_repository.py`,
`app/domain/services/forensic_evidence_graph.py`,
`app/domain/services/forensic_pdf_report.py`,
`app/frontend/templates/pages/forensic_review.html`,
`scripts/benchmark_pdf_readers.py`,
`tests/test_forensic_hybrid_integration.py` e este export.

O arquivo cobre a projeção forense de novas análises e a composição de
lotes finalizados. Os dashboards gerais continuam ligados ao repositório
em memória. Análises anteriores não foram migradas. A recuperação dos
recortes depende da retenção do PDF original. Permanecem pendentes
a autenticação do revisor, a validação formal do relatório e a avaliação
em corpus real diverso com rótulos independentes. Nenhum commit, push
ou publicação externa foi executado.

## 2026-11-30 — Auditoria 24: do achado à revisão verificável

O Excel `3f5a1cde` estava disponível. `AGENTS.md`, a diretriz da rota
e o Markdown da auditoria 24 não foram localizados. A demonstração
usou PDFs sintéticos e controles de integração. O Excel de referência
e os seis PDFs de regressão não foram reprocessados.

- **A.** Dashboard individual e de lote ligam o achado ao confronto
  inequívoco. A página original conferida por SHA-256 recebe dois
  contornos, um para a linha impressa e outro para o ITF. Os testes
  verificaram pixels nas posições esperadas e a preservação do original.
- **B.** A revisão focada salva anotações, snapshots do achado e do alvo
  e checksum do registro integral. O histórico reaberto em um novo
  processo verificou os três hashes. Um controle que mudou apenas a
  justificativa foi detectado e sinalizado no dashboard e no PDF.
- **C.** O grafo de lote vincula uma ou mais análises ao nó do conteúdo
  PDF identificado pelo SHA-256. As arestas distinguem identidade de
  conteúdo e repetição de ITF entre PDFs distintos. Os controles de
  mesmo PDF e de QR com mesmo conteúdo passaram.
- **PDF e benchmark.** O PDF técnico inclui o achado revisado e os
  hashes associados. Em sete PDFs sintéticos, o benchmark registrou
  cinco ITFs decodificados, zero falsos positivos ou negativos, sete
  totais localizados e sete resultados contextuais e de elegibilidade
  esperados. O ITF com DV inválido ficou sem valor elegível. O ensaio
  levou 2,51 s.

Passaram **151 testes direcionados em 3,89 s** e **2.093 testes completos
em 63,42 s**. `git diff --check` passou. O relatório
`DOCDNA_ABC_IMPLEMENTATION_REPORT.md` registra os arquivos, controles e
pendências. PNGs, histórico, grafo, benchmark e PDF técnico estão em
`storage/reports/audits/3f5a1cde/abc_implementation/`.

Continuam pendentes autenticação, verificação formal do PDF, inspeção
manual em navegador e validação de qualidade em corpus real independente.
Nenhum commit, push ou publicação foi executado.

## 2026-11-30 — Auditoria 25: comprovação do upload ao achado arquivado

O Excel `5817c478` estava disponível. `AGENTS.md`, a diretriz da rota
e o Markdown da auditoria 25 não foram localizados. Nenhum dos seis
PDFs de regressão foi reprocessado e nenhum Excel novo foi gerado.

O upload HTTP de quatro PDFs sintéticos exercitou o OCR e a leitura
de ITF reais. A prova inicial encontrou dois achados para uma única
inscrição lida pela camada nativa e pelo OCR. O detector agora
consolida achados com mesma página, caixas, linha e ITF, preservando
ambas as leituras, validações e comparações. O grafo explicita
`same_visual_observation` e a revisão do achado inclui as duas
leituras no snapshot. O controle com uma inscrição distante
do ITF não gerou incompatibilidade observada.

A integração seguiu o link de um achado no dashboard, conferiu os
dois valores, caixas e regra de proveniência, recuperou as três
imagens e registrou uma decisão inconclusiva com justificativa.
O PDF original manteve o hash. Após esvaziar a memória, o dashboard
arquivado permitiu reabrir o achado, os grafos individual e de lote
coincidiram e o histórico passou na verificação. Quatro uploads,
incluindo uma cópia exata, preservaram três identidades PDF e um
agrupamento de conteúdo ITF. O PDF técnico reaberto trouxe o
achado revisado e a decisão automática.

O benchmark independente de sete PDFs sintéticos decodificou cinco
ITFs, sem falso positivo ou negativo. Localizou os sete totais e
reproduziu os sete resultados contextuais e de elegibilidade em
2,70 s. Passaram **153 testes direcionados em 7,52 s** e **2.095
testes completos em 64,78 s**. `git diff --check` passou.

Comandos, arquivos e limites em `DOCDNA_ABC_IMPLEMENTATION_REPORT.md`.
Demonstração em `storage/reports/audits/5817c478/abc_upload/`.
Seguem pendentes autenticação, inspeção manual no navegador, avaliação
em corpus real independentemente rotulado e validação formal do PDF.
Nenhum commit, push ou publicação foi executado.

## 2026-12-09 — Consistência do arquivo forense após a auditoria 25

As rotas forenses de análise e lote passam a consultar o snapshot antes
do estado em memória. A repetição de uma gravação verifica o envelope
já persistido. Em integração, alterações na lista de achados e nos
membros em memória conservaram a projeção arquivada. Um snapshot
corrompido retornou HTTP 409 mesmo com uma análise ativa.

Quatro uploads sintéticos demonstraram o achado aberto do dashboard
com linha digitável, ITF, geometria e proveniência, uma revisão
recuperada do histórico, três identidades PDF e um vínculo de ITF
compartilhado. O PDF técnico foi gerado após esvaziar a memória.
No benchmark separado, sete PDFs sintéticos produziram cinco ITFs
corretos, zero falsos positivos ou negativos e sete resultados
esperados de localização, contexto e elegibilidade.

Comandos e controles em `DOCDNA_ABC_IMPLEMENTATION_REPORT.md`.
Artefatos em `storage/reports/audits/5817c478/abc_archive_consistency/`.

Passaram **153 testes direcionados** e **2.095 testes na suíte completa**.

## 2026-12-09 — Continuidade após a 26ª auditoria

O backend informa a impressão digital das fontes Python, o HEAD Git e a
versão do Python. Um Uvicorn local respondeu via HTTP com a mesma
identidade usada pelo upload de verificação com TestClient. A análise
registra essa identidade no grafo, no snapshot da revisão e no PDF.
A rota permite detectar divergência entre o estado capturado na importação
e as fontes em disco.

A integração reabriu o achado arquivado, refez os três recortes com bytes
idênticos, conferiu a decisão humana persistida e recompôs as relações
tipadas do lote. O PDF técnico inclui anexo com a linha impressa, o ITF
e a página anotada. O controle de alteração da fonte recusou as imagens.
Os detalhes, limites, arquivos e comandos estão em
`DOCDNA_ABC_IMPLEMENTATION_REPORT.md`. Artefatos em
`storage/reports/audits/3bc156d0/abc_runtime/`.

O benchmark de leitores validou cinco ITFs em sete PDFs sintéticos, com zero falsos positivos ou negativos. Passaram **154 testes direcionados** e **2.096 testes na suíte completa**.

## 2026-12-09 — Implementação após a 27ª auditoria

O verificador HTTP confirmou que um worker Uvicorn carregou o manifesto
v2 com o SHA-256 das fontes Python locais. A mesma identidade aparece
na reconstrução do achado e no snapshot revisado.

O endpoint de reconstrução conecta achado, confronto, observações,
validações, proveniência e recortes. A integração recuperou o JSON e
os recortes após a perda de memória. A gravação de revisões exige
credencial individual provisionada. O banco rejeitou atualização,
exclusão e substituição de registros. O histórico foi reaberto em
processo novo e o grafo recuperado conservou relações tipadas entre
documentos e entre leituras da mesma inscrição.

O benchmark em sete PDFs sintéticos recuperou cinco ITFs esperados
sem falsos positivos ou negativos. O PDF técnico trouxe o anexo visual
e a revisão autorizada. Resultados, comandos e limites em
`DOCDNA_ABC_IMPLEMENTATION_REPORT.md`. Artefatos em
`storage/reports/audits/27/abc_verified/`.

Passaram **155 testes direcionados** e **2.097 testes na suíte completa**.

## 2026-12-09 — Dossiês técnicos a partir do arquivo forense

Os dashboards individual e de lote oferecem dossiês HTML, Markdown e
JSON. A projeção reúne achados financeiros localizados, observações e
validações, valores por fonte, estados de vínculo e relações entre
documentos. Os links de evidência levam ao PDF e aos recortes verificados
por SHA-256. O dossiê também abre com a análise e o lote fora da memória.

As seis referências de confronto de `8f5818aa` coincidiram com o Excel
de referência, e os 18 recortes abriram dos seis originais. A sequência
de 40 dígitos conservou seu estado inconclusivo. As observações
cadastrais passam a integrar novas projeções de grafo. Dossiês históricos
sinalizam a ausência dessa estrutura quando aplicável.

Artefatos individuais e consolidados em
`storage/reports/audits/8f5818aa/case_audit/`. Os controles, comandos e
arquivos modificados constam em `DOCDNA_ABC_IMPLEMENTATION_REPORT.md`.

Passaram **153 testes direcionados** e **2.104 testes na suíte completa**.

O upload de verificação, com armazenamento temporário, reproduziu as seis referências e confirmou as coincidências cadastrais, a observação ambígua e os três formatos. Métricas em current_pipeline_validation.json.

O dossiê agora inclui o SHA-256 do snapshot de cada achado e as
relações do grafo entre decisões, comparações, observações monetárias e
códigos de origem. A associação é conferida com a referência do próprio
confronto e com a página e a geometria registradas nas observações
originais, quando disponíveis. O resumo visual explicita os sistemas de
coordenadas usados pela linha impressa e pelo ITF.

Na rodada atual passaram **156 testes direcionados** e **2.107 testes na
suíte completa**. Os seis dossiês documentais foram reexportados no
consolidado e o caso inconclusivo também foi reexportado individualmente.
