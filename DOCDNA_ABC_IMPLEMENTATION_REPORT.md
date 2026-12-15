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
