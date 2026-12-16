# DocDNA — Implementação da rota híbrida após a 24ª auditoria

O checkout continha o export mestre e o Excel `3f5a1cde`. A busca local e no histórico Git não encontrou `AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md` nem `DOCDNA_EXPORT_AUDITORIA_24_ROTA_ABC_3f5a1cde.md`. O escopo verificado segue os critérios explícitos da solicitação. O Excel de referência e os seis PDFs de regressão foram preservados.

## Marcos verificados

| Marco | Implementação e evidência |
|---|---|
| A — Motor determinístico | A revisão aberta do dashboard seleciona o achado e o confronto por uma relação `derived_from` inequívoca. A página do PDF original é conferida por SHA-256. O contorno azul usa a caixa da linha em OCR 2× convertida para pontos PDF e o laranja usa a caixa do ITF em pontos PDF. Os recortes individuais continuam disponíveis. Os testes conferiram os pixels dos dois contornos e a preservação dos bytes do original. |
| B — Revisão humana | O envio valida os hashes do achado e do alvo. O arquivo SQLite guarda a decisão, a justificativa e os snapshots com a proveniência. Um processo Python novo recuperou e verificou o registro. Uma justificativa adulterada foi detectada pelo checksum do registro mesmo com o snapshot original intacto. O dashboard e o PDF sinalizam a divergência de integridade. |
| C — Grafo documental | O grafo do lote distingue identidade de conteúdo `pdf_sha256:<digest>` de execução analítica. A aresta `represents_pdf` vincula cada análise ao conteúdo. O agrupamento `same_decoded_content` conserva a origem de cada leitura por documento, código e página e exige mais de um SHA-256 de origem. Reabertura com o arquivo SQLite reproduziu o grafo. |
| PDF técnico | O relatório gerado do grafo arquivado inclui a referência do achado, o hash do seu snapshot, o hash do registro da revisão e as origens da evidência. A extração de texto confirmou as referências e a exclusão da justificativa alterada do relatório. |

## Controles e resultados

- **Integração visual:** dashboard renderizado com link para o achado, seleção de um único confronto e três PNGs retornados pelas rotas. Caixa fora da página e PDF com bytes alterados foram recusados.
- **Revisão:** referência desconhecida retornou HTTP 404 e hash desatualizado retornou HTTP 409. O envio aceito redirecionou à revisão focada. A recuperação em processo novo verificou o hash do achado, do alvo e do registro. A alteração exclusiva da justificativa invalidou o registro.
- **Grafo:** três análises de um mesmo SHA-256 produziram um nó de identidade. A correlação entre documentos só apareceu após introduzir um segundo SHA-256. O QR de conteúdo idêntico continuou fora da relação ITF.
- **Benchmark:** sete PDFs sintéticos, cinco ITFs corretamente decodificados, zero falsos positivos e zero falsos negativos na decodificação, sete totais localizados e sete resultados contextuais e de elegibilidade corretos. O ITF com DV inválido foi decodificado e excluído da reconciliação monetária. Tempo registrado de 2,51 s.
- **Suíte:** 151 testes direcionados em 3,89 s e 2.093 testes completos em 63,42 s. `git diff --check` passou. Permaneceu o aviso de depreciação Starlette/httpx no TestClient.

## Artefatos reproduzíveis

O diretório `storage/reports/audits/3f5a1cde/abc_implementation/` contém o PDF sintético, a página com os dois destaques, os recortes, HTML gerado, grafo e histórico em JSON, relatório técnico PDF, benchmark em JSON e o script local de verificação. O exemplo visual usa geometria e leituras da fixture de integração. O benchmark percorre os leitores reais.

## Arquivos e limites

- Rotas e apresentação: `app/main.py`, `app/frontend/templates/pages/investigation_detail.html`, `batch_result.html` e `forensic_review.html`.
- Domínio e persistência: `forensic_visual_evidence.py`, `forensic_evidence_graph.py`, `forensic_pdf_report.py` e `forensic_review_repository.py` nos diretórios existentes.
- Validação e documentação: `scripts/benchmark_pdf_readers.py`, `tests/test_forensic_hybrid_integration.py`, `DOCDNA_EXPORT.md` e este relatório.

Os checksums verificam a consistência com os valores armazenados. A identidade do revisor continua declarada, sem autenticação ou assinatura digital. Registros anteriores sem checksum integral ficam com verificação indeterminada. O corpus real independente, a inspeção visual manual em navegador e a avaliação do PDF pelos critérios formais da rota permanecem pendentes. Nenhum commit, push ou publicação foi executado.

## Continuidade após a 25ª auditoria

O Excel `5817c478` estava disponível. A busca local e no histórico Git
não encontrou `AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md`
ou `DOCDNA_EXPORT_AUDITORIA_25_ROTA_ABC_5817c478.md`. Os marcos abaixo
seguem a solicitação. Não houve novo processamento dos seis PDFs de
regressão nem geração de Excel.

### Demonstração da cadeia

| Marco | Comportamento verificado |
|---|---|
| A — Evidência e decisão automática | O upload HTTP analisou quatro PDFs gerados com ITF real. Na prova inicial, a leitura nativa e o OCR produziam dois achados para a mesma caixa, página, inscrição e ITF. A correção emite um achado nesse caso e preserva as duas leituras, posições, validações e comparações. Uma leitura idêntica em página distinta conserva seu achado no controle unitário. |
| B — Revisão | O teste seguiu o link do dashboard real até o achado e confirmou linha, ITF, duas caixas e regra aplicada. Baixou a página destacada e os dois recortes, registrou decisão inconclusiva e recuperou histórico e dashboard arquivados após esvaziar a memória. O snapshot da revisão inclui as duas leituras. Os hashes do achado, alvo e registro foram conferidos, assim como a identidade do PDF original. |
| C — Grafo | A relação `same_visual_observation` liga os dois confrontos da mesma inscrição. O grafo do lote preservou três identidades PDF para quatro uploads, incluindo uma cópia exata, e um agrupamento de conteúdo ITF. Os grafos individual e de lote foram recuperados sem diferença. O controle com legenda distante não gerou incompatibilidade observada. |
| PDF técnico | O relatório foi gerado a partir da projeção arquivada e o texto extraído confirmou a decisão automática e a referência do achado revisado. |

O benchmark independente usou sete PDFs sintéticos com leitores reais.
Foram cinco ITFs decodificados, sem falso positivo ou negativo, sete
totais localizados e sete resultados contextuais e de elegibilidade
esperados. Houve controles de QR, DV inválido e ITF em outra página.
O tempo da rodada gravada foi 2,70 s.

Passaram **153 testes direcionados em 7,52 s** e **2.095 testes na suíte
completa em 64,78 s**. Houve o aviso de depreciação do Starlette para
o uso de httpx no TestClient. `git diff --check` passou.

### Reprodução

A partir da raiz do repositório, com o ambiente PyCharm e o Tesseract
configurados no projeto, execute no PowerShell:

```powershell
& '.\.venv\Scripts\python.exe' -m scripts.verify_forensic_upload --artifact-dir storage/reports/audits/5817c478/abc_upload
& '.\.venv\Scripts\python.exe' -m scripts.benchmark_pdf_readers
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/test_forensic_hybrid_integration.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/test_cf_qa_003_5_financeiro_tres_fontes.py tests/domain/services/test_batch_finding_aggregation_service.py tests/frontend/exports --tb=short
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
```

Os artefatos em `storage/reports/audits/5817c478/abc_upload/` incluem
`verification.json`, o PDF original sintético, `overview.png`,
`grafo.json`, `grafo_lote.json`, `historico.json` e `relatorio.pdf`.

### Arquivos alterados nesta rodada

- `app/domain/models/barcode_line_comparison.py`,
  `app/domain/detectors/barcode_numeric_line_detector.py` e
  `app/domain/services/forensic_evidence_graph.py`.
- `app/main.py`, `app/frontend/view_models/analysis_view_builder.py` e
  os templates `batch_result.html`, `investigation_detail.html`,
  `forensic_review.html` e `forensic_analysis_archive.html`.
- `scripts/verify_forensic_upload.py`, `scripts/benchmark_pdf_readers.py`,
  `tests/test_forensic_hybrid_integration.py`, `DOCDNA_EXPORT.md` e este relatório.

A comprovação usa renderização HTTP no TestClient. A inspeção manual em
navegador, a autenticação do revisor, a validação formal do PDF e a
avaliação em corpus real independentemente rotulado permanecem pendentes.
Nenhum commit, push ou publicação foi executado.

## Verificação da consistência do arquivo forense

A leitura anterior dava precedência ao estado mutável do processo. Uma
alteração em memória podia mudar o grafo e a comparação com a revisão até
o próximo reinício. As rotas forenses de análise e lote agora consultam
primeiro o snapshot arquivado. Análises e lotes sem snapshot continuam
consultáveis pela memória. O mesmo verificador de envelope agora é usado
na leitura e na repetição de uma gravação, inclusive quando o digest
armazenado coincide com o do pedido.

| Contrato | Evidência da execução |
|---|---|
| A | Quatro uploads HTTP sintéticos passaram pelos leitores reais. O link do dashboard abriu o achado com linha impressa, ITF decodificado, caixas, página e regra. Foram baixados a página anotada e os dois recortes. O PDF original conferiu com o SHA-256 registrado. |
| B | A decisão de teste foi inconclusiva, com justificativa, snapshots e hashes persistidos em SQLite. O histórico mostrou a correspondência com a evidência após mutação em memória e após reabertura do banco. A integração reabriu o histórico também em um processo Python novo. |
| C | O JSON do lote contém quatro análises, três identidades PDF e um nó de ITF compartilhado. Os grafos coincidiram antes e depois de esvaziar a memória. O teste manteve o grafo estável também ao alterar a lista de membros em memória. |
| Controles negativos | A legenda distante gerou zero achados de incompatibilidade observada. Mesmo SHA-256 e QR de mesmo conteúdo foram exercitados no controle de correlação ITF. Hash desatualizado e snapshot arquivado inconsistente retornaram HTTP 409. Uma tentativa de repetir a gravação sobre o snapshot corrompido foi rejeitada. |
| PDF técnico | O relatório da execução foi gerado depois de esvaziar a memória. A extração de texto conferiu a referência do achado e o estado automático. |

O benchmark de leitores, com fixtures separadas do upload e das faturas Vivo,
obteve cinco ITFs corretos em sete PDFs sintéticos, zero falsos positivos
e negativos, sete totais localizados e sete resultados esperados de contexto
e elegibilidade em 2,90 s.

Artefatos em `storage/reports/audits/5817c478/abc_archive_consistency/`.
O manifesto `verification.json` identifica o achado pelo SHA-256 e pelos
índices de linha e ITF. A pasta também contém os grafos, histórico,
três PNGs, HTML arquivado, relatório técnico e benchmark.

Arquivos modificados nesta verificação:

- `app/main.py`
- `app/infrastructure/repositories/forensic_archive_repository.py`
- `tests/test_forensic_hybrid_integration.py`
- `DOCDNA_EXPORT.md`
- `DOCDNA_ABC_IMPLEMENTATION_REPORT.md`

Para reproduzir, use os comandos de pytest da seção anterior. Para
gerar os artefatos desta rodada, use o mesmo comando de upload com
`--artifact-dir storage/reports/audits/5817c478/abc_archive_consistency`
e execute `scripts.benchmark_pdf_readers` como na seção anterior.

A validação cobre HTTP com TestClient e PDFs sintéticos. Permanecem
pendentes inspeção manual em navegador, validação formal do PDF e
avaliação em corpus real rotulado de forma independente. A identidade
do revisor é declarada. Os três Markdown complementares citados na
solicitação continuaram ausentes no projeto e no histórico Git.
A implementação desta rodada incidiu sobre as rotas e a persistência
forense. O Excel de referência serviu como identificador do checkpoint.
Nenhum commit ou push foi executado.

Passaram **153 testes direcionados em 8,53 s** e **2.095 testes na suíte completa em 76,61 s**. A única advertência foi a depreciação Starlette/httpx no TestClient.

## Continuidade após a 26ª auditoria

A busca local e no histórico Git encontrou o Excel `3bc156d0` e o
export mestre. `AGENTS.md`, `DOCDNA_EXPORT_ROTA_HIBRIDA_ABC_2026-11-30.md`
e `DOCDNA_EXPORT_AUDITORIA_26_ROTA_ABC_3bc156d0.md` não foram localizados.
A correspondência de marcos abaixo segue as prioridades da solicitação;
os critérios completos dos documentos ausentes não puderam ser conferidos.

| Marco | Resultado verificável |
|---|---|
| G0 | No levantamento inicial, não havia listener detectado nas portas 8000 e 8080 nem processo Python/Uvicorn identificado pela consulta local. Um Uvicorn de verificação, PID 17632, respondeu via HTTP com HEAD `1afc6a6dbe1f96ae50f7d931863c83885af6ad44`, Python 3.12.10 e SHA-256 das fontes `e296de07d6550e9546591f1e636a94727309ea4a4975ff5de8b56d5ba0e62836`. O disco conferiu com a identidade capturada na importação. O HEAD identifica a base Git e o SHA-256 identifica o conjunto de arquivos Python locais. O teste de drift preservou a identidade inicial e marcou divergência. Análises legadas permanecem com versão indisponível. |
| A1 | Quatro uploads sintéticos via TestClient exercitaram Tesseract e o leitor de ITF. A revisão aberta do dashboard exibiu a linha, ITF, caixas, regra e SHA-256 do backend. Após esvaziar a memória, os recortes da linha, do ITF e da página anotada foram regenerados com bytes idênticos. O manifesto registra os três hashes. |
| B1 | Uma decisão inconclusiva de teste foi persistida com justificativa e snapshots com checksum. O histórico recuperado conservou a identidade de backend dentro do alvo revisado. O teste em outro processo recuperou o histórico e o relatório. O controle com justificativa adulterada foi sinalizado e a justificativa foi omitida do PDF. |
| C1 | O grafo arquivado manteve quatro análises, três identidades PDF e uma relação de conteúdo ITF compartilhado. O vínculo do achado com o confronto e a associação entre duas leituras da mesma inscrição foram conferidos. Os controles negaram correlação exclusivamente pelo mesmo PDF ou por QR com o mesmo texto e mantiveram a legenda distante sem achado observacional. |
| E1 | O relatório técnico do snapshot arquivado inclui SHA-256 do backend, do PDF e do grafo, decisão automática, revisão e anexo visual com três imagens. O teste de fonte alterada conferiu a indicação de indisponibilidade e a ausência das imagens. |

O SHA-256 identifica os arquivos Python em `app/` no início do processo.
A identificação não constitui uma atestação dos binários, das bibliotecas,
do Tesseract, dos templates ou das configurações da máquina. A identidade
do processo que produziu o Excel histórico permanece indeterminada.
Nenhum dos seis PDFs históricos foi reprocessado. A revisão informa
autor declarado. A conformidade formal do PDF, a inspeção visual em
navegador e um corpus real com rótulos independentes permanecem pendentes.

### Reprodução

Na raiz, com o ambiente PyCharm e o Tesseract configurados:

```powershell
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 18726
# Em outro terminal, consulte o processo que acabou de iniciar.
Invoke-RestMethod http://127.0.0.1:18726/runtime-version
& '.\.venv\Scripts\python.exe' -m scripts.verify_forensic_upload --artifact-dir storage/reports/audits/3bc156d0/abc_runtime
& '.\.venv\Scripts\python.exe' -m scripts.benchmark_pdf_readers
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/test_forensic_hybrid_integration.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/test_cf_qa_003_5_financeiro_tres_fontes.py tests/domain/services/test_batch_finding_aggregation_service.py tests/frontend/exports --tb=short
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
```

O diretório `storage/reports/audits/3bc156d0/abc_runtime/` contém
`runtime_http.json` da consulta ao Uvicorn, `verification.json` da cadeia
de upload em TestClient, os grafos, o histórico, os três PNGs, a fonte
sintética e o relatório PDF. Os dois experimentos registraram o mesmo
SHA-256 das fontes Python.

Arquivos modificados nesta rodada:

- `app/config/runtime_identity.py`, `app/main.py` e
  `app/domain/use_cases/upload_document_use_case.py`.
- `app/domain/services/forensic_evidence_graph.py`,
  `app/domain/services/forensic_pdf_report.py` e
  `app/frontend/templates/pages/forensic_review.html`.
- `scripts/verify_forensic_upload.py`,
  `tests/test_forensic_hybrid_integration.py`,
  `DOCDNA_EXPORT.md` e este relatório.

Nenhum detector foi alterado. Nenhum commit ou push foi executado.

D1 foi exercitado pelo benchmark de leitores com sete PDFs sintéticos, separados dos uploads da demonstração. Em 2,40 s, foram cinco ITFs corretos, zero falsos positivos ou negativos, sete totais localizados e sete resultados esperados de contexto e elegibilidade. Os controles incluem QR, ausência de código, ITF em outra página e DV inválido. O ensaio compartilha o gerador de fixtures da integração e mede desempenho apenas nesses casos.
Passaram **154 testes direcionados em 8,51 s** e **2.096 testes na suíte completa em 71,43 s**. As duas execuções emitiram o aviso de depreciação do Starlette/httpx no TestClient.

## Continuidade após a 27ª auditoria

O checkout e o histórico Git não continham `AGENTS.md`,
`DOCDNA_EXPORT_27_DESBLOQUEIO_EXECUTAVEL.md`,
`docdna_runtime_gate.py`, `docdna_runtime_manifest.py` ou
`test_docdna_runtime_manifest_fixture.py`. A busca incluiu o projeto,
a área da sessão e as pastas locais de documentos, downloads e desktop.
O export mestre e a implementação existente orientaram a execução. O
verificador novo em `scripts/docdna_runtime_gate.py` usa o manifesto
existente em `app/config/runtime_identity.py`.

| Marco | Resultado |
|---|---|
| Runtime | Na primeira consulta, o servidor da porta 8000 respondeu como worker PID 1784 com manifesto v1, HEAD `1afc6a6d` e SHA-256 `e296de07d6550e9546591f1e636a94727309ea4a4975ff5de8b56d5ba0e62836`. O listener inicial pertencia ao processo de auto-recarga 17136. A porta ficou indisponível durante os trabalhos. A validação final usou um Uvicorn real e controlado na porta 18727, worker 19532. O gate confirmou manifesto v2, HEAD `1afc6a6dbe1f96ae50f7d931863c83885af6ad44` e SHA-256 `27219e25d94ae501e416cde89487baa65257b8589b4a4b861a23ae839e3d1152`, com `disk_source_matches: true`. O upload de integração registrou a mesma identidade. O gate rejeitou digest divergente e disco alterado em teste. |
| A | A rota `forensic-finding`, acessível da revisão focada, reconstrói achado, alvo, observações, duas validações normativas, proveniência, relações, hash do grafo e URLs dos recortes. Em quatro uploads sintéticos com leitores reais, a rota recompôs o mesmo JSON depois de limpar a memória e os três recortes foram regenerados com bytes idênticos. Uma referência desconhecida retornou HTTP 404. |
| B | A gravação exige credencial individual de revisor provisionado. Token ausente, token errado e identidade sem autorização retornaram HTTP 403. As decisões aceitas conservam a identidade autorizada no checksum, sem armazenar o token. O SQLite rejeitou `UPDATE`, `DELETE` e `INSERT OR REPLACE`. Um processo Python novo recuperou o histórico e conferiu os hashes. Após remover deliberadamente o gatilho em banco descartável, o teste confirmou a detecção de adulteração no histórico e no PDF. |
| C | Foram reconstruídas quatro análises, três identidades PDF e um nó ITF compartilhado. A mesma inscrição mantém duas observações ligadas por `same_visual_observation`. A deduplicação de identidade não suprime execuções. Os controles cobrem QR de mesmo conteúdo, cópia exata e legenda distante. |
| Benchmark | Sete PDFs sintéticos em ensaio separado do upload produziram cinco ITFs esperados, zero falsos positivos e negativos, sete totais localizados e sete resultados contextuais e de elegibilidade corretos. Tempo observado de 2,96 s. |
| PDF | O relatório foi gerado do snapshot arquivado, com três imagens no anexo, referência do achado, identidade do backend e revisão autorizada. A integração verifica a indicação de fonte não verificável quando os bytes originais divergem. |

### Autorização e limites

Configure `DOCDNA_REVIEWER_TOKEN_HASHES` no ambiente do processo com um
objeto JSON que mapeie o identificador de cada revisor ao SHA-256 hexadecimal
minúsculo do seu token aleatório. Informe o identificador e o token no
formulário. A configuração vazia deixa a gravação indisponível. O escopo
da autorização é a gravação de revisões no aplicativo. Em uso remoto,
a credencial deve trafegar por HTTPS. Registros legados conservam a
identificação declarada e não ganham autorização retroativa.

Os gatilhos impõem inserção exclusiva no SQLite enquanto estiverem instalados.
O checksum detecta a alteração exercitada no teste. Um administrador com
acesso integral ao banco controla o esquema e os checksums, portanto os
registros não constituem uma assinatura externa. O benchmark usa PDFs
gerados e não estima desempenho em corpus real independente. A conformidade
formal do relatório continua pendente dos critérios ausentes.

### Reprodução

```powershell
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 18727
# Em outro terminal
& '.\.venv\Scripts\python.exe' -m scripts.docdna_runtime_gate --url http://127.0.0.1:18727
& '.\.venv\Scripts\python.exe' -m scripts.verify_forensic_upload --artifact-dir storage/reports/audits/27/abc_verified
& '.\.venv\Scripts\python.exe' -m scripts.benchmark_pdf_readers
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/test_forensic_hybrid_integration.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/test_cf_qa_003_5_financeiro_tres_fontes.py tests/domain/services/test_batch_finding_aggregation_service.py tests/frontend/exports --tb=short
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
```

Artefatos em `storage/reports/audits/27/abc_verified/`, incluindo
`runtime_gate.json`, `finding.json`, `grafo_lote.json`,
`historico.json`, três PNGs, benchmark e PDF.

Arquivos modificados nesta rodada:

- `app/config/runtime_identity.py`, `app/main.py` e
  `scripts/docdna_runtime_gate.py`.
- `app/domain/services/forensic_evidence_graph.py`,
  `app/domain/services/forensic_pdf_report.py`,
  `app/infrastructure/repositories/forensic_review_repository.py` e
  `app/frontend/templates/pages/forensic_review.html`.
- `scripts/verify_forensic_upload.py`,
  `tests/test_forensic_hybrid_integration.py`, `DOCDNA_EXPORT.md` e este relatório.

Nenhum detector foi ajustado, nem os seis PDFs de regressão foram reprocessados.
Nenhum Excel novo, commit ou push foi gerado.

Passaram **155 testes direcionados em 8,86 s** e **2.097 testes na suíte completa em 68,59 s**. As duas execuções registraram o aviso de depreciação do Starlette/httpx no TestClient.

## Dossiês forenses individuais e de lote

O serviço `app/domain/services/docdna_case_audit.py` projeta o grafo
persistido ou ativo. Reutiliza a reconstrução de achados, a comparação
de identificadores, as relações tipadas de ITF e o renderizador de
recortes. Novas análises arquivam as observações cadastrais com suas
alternativas de OCR. As conclusões e os limiares dos detectores
permanecem os mesmos.

A abertura pelo dashboard individual, pela revisão focada ou pelo
dashboard de lote chega ao dossiê HTML, com links para Markdown e
JSON. Quando a memória perdeu o lote, o dashboard redireciona ao
dossiê reconstruído do arquivo. Os três formatos usam a mesma
projeção de domínio. O documento original só é servido após conferir
seus bytes com o SHA-256 do grafo. Diante de associação inconsistente,
o dossiê conserva o registro original e suprime o vínculo ao confronto
e aos recortes. Achados legados sem referência estruturada permanecem
visíveis com essa lacuna.

Os valores de Impresso, ITF e Pix aparecem por fonte, com as observações
brutas e as relações registradas na conciliação. A projeção conserva
o estado `SAME_PAGE_UNCONFIRMED`, as leituras inconclusivas e as
alternativas de OCR disponíveis. O cruzamento cadastral usa somente
coincidências exatas aceitas pelo comparador existente e exige
participantes de PDFs distintos.

### Regressão 8f5818aa

- Os seis IDs de análise e respectivos SHA-256 conferiram com a aba
  de documentos do Excel. As seis referências observacionais
  conferiram com a aba de evidências.
- Cada confronto observado apresentou linha, ITF, página, caixas,
  regra, proveniência e status. Os 18 PNGs foram recuperados pelas
  rotas existentes. Os quatro achados contextuais sem referência
  localizada continuaram registrados com associação indisponível.
- A sequência de 40 dígitos manteve `inconclusive`. O lote arquivado
  expôs um agrupamento por ITF. Seus snapshots históricos não continham
  observações cadastrais estruturadas. O relatório informa a lacuna
  em cada documento, sem completar relações a partir da planilha.
- HTML, Markdown e JSON consolidados em
  `storage/reports/audits/8f5818aa/case_audit/`. O dossiê individual
  do documento com a sequência de 40 dígitos está em `individual/`.
  As cópias estáticas usam os recortes salvos e apontam por caminho
  relativo para os originais verificados.

### Reprodução

```powershell
& '.\.venv\Scripts\python.exe' -m scripts.export_case_audit batches 8f5818aa-8f6c-4d05-99ad-66670311cf74 --output-dir storage/reports/audits/8f5818aa/case_audit --workbook storage/reports/batches/docdna_lote_8f5818aa.xlsx
& '.\.venv\Scripts\python.exe' -m scripts.export_case_audit analyses 28fff74d-eae0-4202-adf2-8c277ad474eb --output-dir storage/reports/audits/8f5818aa/case_audit/individual
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/test_docdna_case_audit.py tests/test_forensic_hybrid_integration.py tests/domain/services/test_identifier_reconciliation.py tests/test_cf_qa_002_barcode_numeric_line_safety.py tests/frontend/exports --tb=short
& '.\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
```

Na instância FastAPI, abra
`/batches/8f5818aa-8f6c-4d05-99ad-66670311cf74/case-audit/DOCDNA_CASE_AUDIT.html`
ou o link no dashboard. As extensões `.md` e `.json` selecionam
as outras representações. A verificação de navegação usou HTTP com
TestClient e não incluiu inspeção manual em navegador.

Arquivos desta implementação:

- `app/domain/services/docdna_case_audit.py`,
  `app/domain/services/forensic_evidence_graph.py` e `app/main.py`.
- `app/frontend/exports/docdna_case_audit_html.py`,
  `app/frontend/templates/pages/forensic_case_audit.html` e links nos
  templates `analysis_result.html`, `investigation_detail.html`,
  `batch_result.html`, `forensic_analysis_archive.html` e `forensic_review.html`.
- `scripts/export_case_audit.py`, `tests/test_docdna_case_audit.py`
  e os dois relatórios de continuidade.

Nenhuma planilha nova, commit ou push foi gerado.

Passaram **153 testes direcionados em 8,31 s** e **2.104 testes na suíte completa em 63,71 s**. Ambas as execuções registraram apenas o aviso de depreciação Starlette/httpx do TestClient.

Em validação complementar, foi usado o upload normal do FastAPI com os seis originais conferidos por SHA-256 e armazenamento em diretório temporário. Os três formatos retornaram HTTP 200. As seis referências observacionais coincidiram com as históricas. A sequência de 40 dígitos permaneceu inconclusiva. O dossiê novo registrou coincidências exatas de conta, débito automático, cliente e fatura e conservou uma observação cadastral ambígua. As métricas estão em current_pipeline_validation.json. O arquivo forense original e o Excel mantiveram o SHA-256 inicial.

### Validação atual da cadeia de evidências

- O serviço confere a referência no próprio confronto, os nós que ele
  compara e as páginas e caixas das observações originais quando
  registradas. Os novos controles recusam página incorreta da linha,
  caixa divergente da leitura e referência divergente do confronto.
- O snapshot do achado tem SHA-256 próprio. HTML, Markdown e JSON
  incluem os vínculos armazenados entre a decisão, as comparações,
  as observações monetárias e os códigos de origem. O resumo legível
  indica as unidades das coordenadas da linha e do ITF.
- Os comandos de exportação acima foram executados para o lote e para
  o documento individual. A verificação contra o Excel passou.
- Uma nova execução pelo upload HTTP, isolada em diretório temporário,
  reproduziu as seis referências, abriu os 18 PNGs e conferiu o SHA-256
  dos seis PDFs servidos. O dashboard do lote apresentou o link para o
  dossiê e os três formatos retornaram HTTP 200. A sequência de 40 dígitos
  manteve `inconclusive`. Os identificadores coincidentes abrangeram
  conta, débito automático, cliente e fatura.
- Passaram **156 testes direcionados em 9,02 s** e **2.107 testes na
  suíte completa em 60,78 s**, com o aviso de depreciação do
  Starlette/httpx no TestClient. A navegação foi verificada por HTTP
  com TestClient. A inspeção manual em navegador não foi executada.
