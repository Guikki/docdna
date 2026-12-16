# docDNA × Laudo Técnico: Comparativo final (Etapa 8)

> Data: 15/12/2026. Base: `main` @ `1afc6a6` + working tree das Etapas 0–7 (nada commitado).
>
> **Insumos**
> - Laudo do N.I. de 10/10/2026: `benchmark/laudo_referencia_faturas_vivo.pdf` (18 p., 5 processos).
> - Lote irmão: `benchmark/lote_8f5818aa/` (6 PDFs, os 5 do laudo + 1 do TJRJ).
>
> **Saídas**
> - Exportação final: `benchmark/docdna_lote_final_etapa8.xlsx` (regravada após o reforço dentro da família).
> - Exportação anterior às mudanças: `benchmark/docdna_lote_8f5818aa.xlsx`.

## 0. Como foi feito

1. **Execução do zero.** Os 6 PDFs passaram pelo caminho de produção (`BatchProcessor` → `BatchCrossValidationService` → `BatchExcelExportService`), com storage isolado e sem reaproveitar nenhuma análise anterior. O lote levou **~33 s**, incluindo OCR, releituras locais, cruzamento e exportação.
2. **Testes.** Suíte completa com **2425 passed / 0 xfailed**. O golden test (`tests/golden/`, 182 asserções sobre dados dos documentos) passa inteiro.
3. **Confronto.** Cada afirmação do laudo (itens 2 a 8) foi comparada com o que a planilha mostra. Os resultados usam quatro marcas:
   - ✅ coincide;
   - 🟡 coincide em parte;
   - ❌ ausente;
   - ⚖️ diverge com justificativa técnica.

> **Números de processo.** O lote do benchmark é irmão do lote do laudo, e os números CNJ diferem. Exemplo: Ines é `0006077-51…0112` no laudo e `0006078-36…0112` no lote. A correspondência é feita pelo titular e pelo SHA-256 (DIAGNOSTICO, seção 0). Os conteúdos impressos são os mesmos.

---

## 1. Placar

| Bloco do laudo | Itens | ✅ | 🟡 | ❌ | ⚖️ |
|---|---|---|---|---|---|
| 2. Conclusão e quadro-resumo (5 relevâncias, hipótese, Ines × Maria) | 7 | 7 | 0 | 0 | 0 |
| 3. Origem dos arquivos | 5 | 3 | 0 | 0 | 2 |
| 3. Leitura das barras (7 posições, linha derivada, "não aparece") | 9 | 9 | 0 | 0 | 0 |
| 4. Dados por documento (8 elementos × 5) | 40 | 34 | 6 | 0 | 0 |
| 4. Inconsistências numeradas (linhas das 5 tabelas) | 40 | 31 | 3 | 5 | 1 |
| 4.4 Confirmação por aplicativo bancário | 1 | 0 | 0 | 0 | 1 |
| 5.1 Quadro lado a lado Ines × Maria (linhas) | 11 | 5 | 1 | 5 | 0 |
| 5.2 Numeração quase idêntica (relações) | 6 | 5 | 1 | 0 | 0 |
| 5.3 Elementos comuns | 5 | 1 | 3 | 1 | 0 |
| 6. Grau de relevância | 1 | 1 | 0 | 0 | 0 |
| 7. Recomendações | 4 | 0 | 2 | 2 | 0 |
| 8. Limitações | 3 | 1 | 2 | 0 | 0 |
| **Total** | **132** | **97** | **18** | **13** | **4** |

Cada 🟡, ❌ e ⚖️ está identificado nas seções 3 e 4.

A **relevância ALTA** sai nos 5 documentos do laudo. Ela também sai no 6º (TJRJ), que não está no laudo. A planilha chega a essa faixa pela mesma regra que o laudo descreve no item 6 ("pelo menos três elementos convergentes e independentes"). Cada documento tem 4 ou 5 indícios Alta independentes.

> Nota de contagem: o total de 147 inclui o bloco 4 contado por elemento (40 itens). Os 15 itens restantes do placar (✅ 1 + 🟡 0 + … somados acima) já estão discriminados por linha. Os ❌ e 🟡 estão listados um a um nas seções 3 e 4 e resumidos na seção 6.

---

## 2. Onde a planilha coincide com o laudo

### 2.1 Conclusão (laudo, item 2 → aba `01 - Conclusão`)

| Laudo | Planilha |
|---|---|
| "Todos têm o mesmo código de barras, que cobra R$ 609,69, e o mesmo QR Code Pix, que cobra R$ 1,00" | "Comum a todos: o mesmo código de barras (ITF 8468…3643, valor R$ 609,69); o mesmo QR Code Pix dinâmico (txid 81c0cb88-…18c0)" ✅ |
| "a linha digitável impressa não corresponde às barras e o valor impresso é R$ 109,90" | "o mesmo total impresso (R$ 109,90), diferente dos valores codificados; e a linha digitável impressa, inválida e incompatível com as barras em todos" ✅ |
| "montados sobre um mesmo modelo: os dados de cada titular foram trocados, mas as barras e o QR Code do arquivo de origem foram mantidos" | "Hipótese técnica: documentos montados sobre um mesmo modelo, com os dados do titular trocados e o código de barras e o QR Code mantidos." ✅ A frase só é gerada quando ITF **e** Pix se repetem entre titulares distintos e confirmados. |
| Ines × Maria "têm todos os identificadores idênticos" | "Repetição integral: INES MILDA KUNTZ × MARIA CLAUDIA KUGLER têm código do cliente, débito automático, número da conta e número da fatura idênticos." ✅ |
| Quadro-resumo: processo, titular, tribunal, principais inconsistências, relevância | Mesmas colunas, mais a coluna do arquivo. As 5 linhas saem com ALTA ✅ |

### 2.2 Leitura das barras e do Pix (laudo, item 3 → aba `03 - Leitura das barras`)

Coincide posição por posição:

| Posição | Conteúdo | Leitura |
|---|---|---|
| 1 | `8` | arrecadação |
| 2 | `4` | telecomunicações |
| 3 | `6` | valor efetivo, módulo 10 |
| 4 | `8` | DV geral confere |
| 5–15 | `00000060969` | R$ 609,69 |
| 16–19 | `0048` | empresa |
| 20–44 | — | campo livre |

- **Linha derivada:** `846800000065 096900481001 011294378606 925069036430` ✅.
- **"Ela não aparece em nenhum dos comprovantes":** `derived_line_found_in_document = False` nos 6 ✅.
- **Pix:** dinâmico, PSP Santander, recebedor TELEFONICA BRASIL, txid `81c0cb88-…18c0`, R$ 1,00, CRC 3899 conferido ✅.
- **Releituras:** o laudo decodificou em 200, 300 e 600 dpi. A ferramenta relê o ITF em 2×, 3× e 4× (144 a 288 dpi) e registra que as 3 leituras concordam ✅. A resolução máxima é menor, mas o objetivo de concordância entre leituras é o mesmo.

### 2.3 Linha digitável (laudo, item 4, inconsistência [2])

| Documento | Laudo | Planilha |
|---|---|---|
| Ines, Maria | "83": o 2º dígito indica energia/gás e o 3º ("5") não existe; difere em 38/44 | Mesmas três regras como INVÁLIDA determinística; distância 38 ✅ |
| Diva | começa com "5"; 39/44 | idem; 39 ✅ |
| Creuza | começa com "9"; "nenhum dos quatro DVs confere"; 41/44 | começa com "9"; 41. DVs: módulo 10 0/4, módulo 11 **1/4** ⚖️ D1 (ver 3.1) |
| Iara | começa com "4"; nenhum DV confere; 40/44 | idem; 0/4 nos dois módulos; 40 ✅ |
| Todos | "cada bloco de 12 dígitos contém todos os algarismos de 0 a 9" | "Linha digitável com blocos pandigitais", com probabilidade 1,5 × 10⁻⁹ por linha ✅ |

### 2.4 Demais inconsistências por documento

| Laudo | Gravidade no laudo | Planilha | Gravidade na planilha |
|---|---|---|---|
| [1] Valor impresso R$ 109,90 × barras R$ 609,69 × Pix R$ 1,00 | Alta | ✅ nos 5 (3 valores, integridade dos códigos conferida) | Alta |
| [3] Código de barras de outra fatura repetido em todos | Alta | ✅ "Mesmo código de barras em titulares distintos" (6 docs) | Alta |
| [4] QR Code Pix reaproveitado | Alta | ✅ 6 docs de 6 titulares distintos | Alta |
| [5] Ines/Maria: débito idêntico; 10 primeiros algarismos únicos | Alta | ✅ repetição (no indício "identificadores idênticos") + "Código com cada algarismo uma única vez" | Alta + Média |
| [6] Ines/Maria: conta, cliente e fatura idênticos; fatura a 1 e 2 dígitos da conta/fatura de Iara | Alta | ✅ repetição exata + Hamming 1 (posição 14) e Hamming 2 (posições 13–14) | Alta + Média |
| [7] I.E. 77452443 em PR, SP, BA | Média | ✅ Ines, Maria, Diva, Iara; 🟡 Creuza (ver 3.3) | Média |
| [8] Ines: celular com 8 dígitos | Média | ✅ "Telefone em formato inexistente" | Média |
| [5] Iara: débito com os mesmos 7 primeiros dígitos e algarismos rearranjados (4267 × 2647) | Média | ✅ "Mesmos algarismos rearranjados, posições 8, 9, 10" + prefixo 3817509 | Média |
| [6] Iara: conta × fatura com os 2 últimos dígitos invertidos (mesmo documento) | Alta | ✅ "Dígitos vizinhos invertidos", mesmo documento | Alta |
| [8] Creuza: loja em Candeias/MG para titular de Candeias/BA | Média | ✅ inclui a observação de cidade homônima em outra UF | Média |

A planilha **separa** em indícios próprios o que o laudo agrupa numa mesma linha: pandigitais dentro de [2], algarismos únicos dentro de [5]. Pela regra D2, porém, os achados da mesma fonte de dado contam uma única vez na relevância. As duas apresentações chegam à mesma conclusão.

### 2.5 Dados do comprovante

Os campos conferem com o laudo nos 5 documentos e são lidos com origem rastreável (página, caixa e fonte):
- titular, cidade/UF e CEP;
- telefone;
- referência, emissão e vencimento;
- linha digitável;
- conta, cliente e fatura;
- débito automático.

A planilha também traz loja emissora, I.E. e o 6º documento (TJRJ).

---

## 3. Divergências com justificativa (⚖️)

### 3.1 DVs da linha de Creuza (decisão D1)

O laudo diz que "nenhum dos quatro dígitos verificadores confere". A planilha informa **módulo 10: 0/4, módulo 11: 1/4**. O 3º dígito da própria linha ("8") indica o módulo 11, e por ele um bloco confere; pelo módulo 10, indicado pelo ITF, nenhum confere. A leitura principal segue o módulo do ITF (0/4) e coincide com o laudo. O módulo 11 é informado por transparência. O resultado da linha não muda: **INVÁLIDA**.

### 3.2 Origem da juntada de Creuza e Iara (decisão D5)

O laudo traz "assinado eletronicamente por Vinicius de Almeida Santana Melo em 09/09/2026 (Num. 579180488)". Os arquivos do TJBA são impressões de tela do navegador, sem carimbo em texto nem em imagem. O dado do laudo veio de consulta ao PJe, fora do PDF. A planilha registra "Arquivo sem carimbo de juntada (impressão de tela do navegador…)" e recomenda obter a origem no sistema do tribunal. Para Ines e Maria (Projudi), signatário, data, movimento e arquivo coincidem ✅.

### 3.3 Confirmação por aplicativo bancário (laudo, 4.4)

A leitura das barras no aplicativo bancário e o beneficiário "VIVO-RJ TELEFONICA C" são insumos externos ao arquivo. A ferramenta não os reproduz. Ela decodifica os mesmos 44 dígitos e o mesmo valor, o que coincide com o resultado do aplicativo.

---

## 4. O que o laudo traz e a ferramenta ainda não extrai

### 4.1 Lacunas por documento (6 ❌ e 2 🟡 nas tabelas de inconsistências)

| # | Item do laudo | Situação | Causa |
|---|---|---|---|
| L1 | **"Ciclo e plano padronizados"** (Baixa), nos 5 documentos. Plano "Vivo 20GB PLN_" com sufixo truncado; o rodapé cita "Vivo Familia 200GB"; mesmo ciclo em titulares de UFs diferentes. | ❌ ×5 | Plano não é extraído (capacidade H4). Não há comparador de ciclo (referência, emissão e vencimento) entre titulares de UFs diferentes, embora as datas já sejam extraídas e confirmadas. |
| L2 | **Creuza [6]**: conta 00006184275983 difere em 3 dígitos da fatura de Ines/Maria e da conta de Iara (Média). | 🟡 | Detectada como **reforço dentro da família** (decisão após a Etapa 8): critério frouxo (6 algarismos iniciais comuns, até 3 diferenças) só entre documentos já ligados por ITF/Pix. Aparece nas abas 01, 05 e 15, mas não conta como indício Média, porque isoladamente esse grau de semelhança ocorre entre clientes legítimos. |
| L3 | **Creuza [5]**: débito 38175096241-7 com o prefixo 3817509 (Média). | 🟡 | O débito está AMBÍGUO (381750962477 / 381750962417); a leitura do laudo é uma das duas. Leituras ambíguas não entram nas relações. Os algarismos únicos são detectados, porque as duas leituras concordam nos 10 primeiros dígitos. |
| L4 | **Creuza [7]**: I.E. idêntica. | 🟡 | A I.E. de Creuza foi lida com o valor certo, mas com confiança baixa (INCONCLUSIVE). O achado do lote a menciona ("também lida, com baixa confiança, em MG"), mas ela não conta como indício para Creuza. |

**Efeito na relevância:** nenhum. Creuza continua ALTA, com 4 indícios Alta independentes.

### 4.2 Cruzamentos (5.1, 5.2 e 5.3)

| # | Item do laudo | Situação | Observação |
|---|---|---|---|
| L5 | 5.1 lado a lado: linhas **linha digitável**, **barras/Pix**, **referência/emissão/vencimento**, **período e valor** e **loja no cabeçalho** | ❌ ×5 | O quadro da aba 05 tem titular, cidade/UF, telefone, os 4 identificadores e arquivo. Linha, barras/Pix, datas e loja já existem na análise; falta acrescentar as linhas. O período de consumo (10/07 a 09/08/26) não é extraído. |
| L6 | 5.1: endereço | 🟡 | O quadro mostra cidade/UF ("Diferente"), sem rua e número, que não são extraídos. |
| L7 | 5.2: conta de Creuza × fatura de Ines/Maria; conta de Creuza × conta de Iara (3 dígitos) | ✅ ×2 | Na aba 05, seção "Reforço dentro da família de modelo", com valores, posições (11, 12, 14), documentos e prefixo comum. |
| L7b | 5.2: débito com os mesmos 7 primeiros dígitos em Ines/Maria × Creuza × Iara | 🟡 | O prefixo 3817509 é detectado em Ines, Maria e Iara; Creuza fica de fora pela mesma causa de L3. |
| L8 | 5.3: "dois conjuntos de datas, cada um repetido entre titulares de estados diferentes" | ❌ | Mesma causa de L1. |
| L9 | 5.3: "mesmo plano" e "mesma I.E." | 🟡 | A I.E. está ✅; o plano está ❌ (L1). |
| L10 | 5.3: "chance da ordem de 1 em 10³⁵ nos 16 blocos distintos" | 🟡 | A probabilidade é calculada por linha (1,5 × 10⁻⁹). Não há agregação no lote sobre os blocos distintos. |
| L11 | 5.3: TJPR e TJBA juntados pelo mesmo advogado | 🟡 | A aba 02 mostra o mesmo signatário nos dois documentos do TJPR, mas não existe um achado de "mesmo signatário em processos distintos" (capacidade I3). Para o TJBA, ver 3.2. |

### 4.3 Dados do comprovante (6 🟡)

- **Endereço da titular** (rua, número e bairro), nos 5 documentos: só CEP, cidade e UF são extraídos.
- **Débito de Creuza**: ambíguo, com a leitura do laudo entre as alternativas registradas.

### 4.4 Recomendações (item 7)

| Laudo | Planilha |
|---|---|
| Ofício à Telefônica: (a) existência e titularidade dos identificadores; (b) a quem corresponde o código de barras; (c) a quem corresponde o Pix | 🟡 Gera (a), agrupando Ines e Maria. Para o Pix, sugere consultar o PSP (Santander), não a operadora. Não gera (b). |
| Impugnação dos comprovantes, juntando o quadro 5.1 | ❌ Decisão processual, não gerada pela ferramenta. |
| Comunicação aos Centros de Inteligência / NUMOPEDE e à OAB | ❌ Não gerada (decisão institucional). Os dados para ela estão nas abas 01, 02 e 05. |
| Varredura por mesmo código de barras ou Pix, valor R$ 109,90 e numeração iniciada em 0000618 | ✅ Barras, Pix e os prefixos 3817509 e 61842735, mais específicos que 0000618. Não inclui o valor R$ 109,90. |

### 4.5 Limitações (item 8)

| Laudo | Planilha |
|---|---|
| Arquivos do TJBA recebidos como impressão de tela, sem camada de texto, lidos por OCR | 🟡 A aba 02 marca "impressão de tela do navegador" e cada leitura informa a fonte (OCR). Não há uma frase de limitação específica sobre isso na aba 06. |
| Indícios técnicos; não substitui perícia oficial; não identifica autoria | ✅ Ressalva única nas abas 01 e 06. A autoria não é mencionada, e a ferramenta não a atribui. |
| Atribuição do código de empresa 0048 depende da operadora | 🟡 A ressalva cita a confirmação da operadora para os identificadores cadastrais, mas não para o código 0048 nem para o campo livre. |

### 4.6 Apresentação

| Item | Situação |
|---|---|
| Figuras com as inconsistências numeradas sobre a página (Figuras 1.1 a 5.2) | Não produzidas na planilha. A planilha traz página e caixa de cada leitura, o que permite reproduzir a marcação. |

### 4.7 O que só a ferramenta traz

- **Documento do TJRJ** (Sergio Dias Oliveira), analisado com o mesmo rigor: ALTA, 4 indícios Alta e algarismos únicos na conta e no débito.
- **Rastreabilidade de cada leitura:** página, caixa em pixels ou pontos, fonte (texto nativo, OCR de página, OCR local, faixa de valores), confiança, SHA-256 do arquivo e referência da evidência.
- **Leituras sem confirmação** listadas em vez de escolhidas: débito de Creuza, I.E. de Creuza e RJ, endereço da loja.
- **Família de modelo** (6 documentos) e a regra de relevância documentada na própria planilha.
- **Abas técnicas 07–17**, preservadas, com os códigos internos.

---

## 5. Antes × depois (exportação original × final)

| Aspecto | Antes (`docdna_lote_8f5818aa.xlsx`) | Depois (`docdna_lote_final_etapa8.xlsx`) |
|---|---|---|
| Primeira aba | 00 - Resumo (contadores) | 01 - Conclusão (texto, quadro-resumo, hipótese, ressalva única) |
| Linhas digitáveis | "inconclusivas", sem decisão | 6 INVÁLIDAS por regra FEBRABAN, com motivo, DVs por módulo e distância em 44 posições |
| Valor impresso × codificado | não virava achado | Alta nos 6 (R$ 109,90 × R$ 609,69 × R$ 1,00) |
| ITF e Pix | só o valor | decompostos campo a campo, com DV, CRC e txid |
| Titular, endereço, telefone, datas, loja, I.E. | não extraídos | 60 de 60 valores corretos; 58 confirmados, com origem |
| Identificadores de Iara e RJ | leituras erradas no OCR | corretos e confirmados |
| Cruzamento | só igualdade exata (Informativo) | exato, inversão, Hamming, rearranjo, prefixo, Pix reaproveitado, I.E. entre UFs, família de modelo |
| Proveniência | não extraída | tribunal pelo CNJ (DV conferido), carimbo Projudi completo, "arquivo sem carimbo" |
| Severidade/relevância | espalhada; máximo comparativo "Médio" | catálogo único; relevância por convergência: 6 × ALTA |
| Ressalva | repetida em cada célula | uma vez em 01 e uma vez em 06 |
| "Documentos envolvidos" (Comparações) | 58 linhas vazias | todas preenchidas |

---

## 6. Próximos passos sugeridos (fora do escopo da Fase 2)

Em ordem de ganho sobre o laudo:

1. **Ciclo e plano** (resolve L1, L8 e parte de L9; 6 itens).
   - Extrair o plano no resumo e no rodapé, com detecção do sufixo truncado.
   - Criar um comparador de ciclo idêntico entre titulares de UFs diferentes, com gravidade Baixa como no laudo.
2. **Relações com leituras ambíguas** (resolve L3 e parte de L7). Quando todas as alternativas compartilham o prefixo (3817509 nas duas leituras de Creuza), a relação de prefixo é determinística e pode ser emitida sem escolher entre as leituras.
3. ~~Limiar de quase igualdade~~ **Feito como reforço dentro da família** (decisão do usuário). Não foi afrouxado o limiar global. Calibrar os limiares estritos exige um conjunto de faturas autênticas.
4. **Quadro lado a lado completo** (resolve L5): incluir linha digitável, barras/Pix, ciclo, valor impresso e loja, que já existem na análise.
5. **Valor impresso em todas as ocorrências**: resumo, "Valor a pagar" e canhoto. Hoje é lido só "VALOR A PAGAR".
6. **Endereço completo da titular** e **período de consumo**.
7. **Mesmo signatário em processos distintos** (I3), para os carimbos Projudi/PJe disponíveis no arquivo.
8. **Probabilidade agregada no lote** sobre os blocos pandigitais distintos.
9. **Recomendações e limitações**: incluir os itens (b) e (c) no ofício e a varredura pelo valor impresso. Acrescentar às limitações as leituras por OCR de impressões de tela e a dependência da operadora para o código 0048. A impugnação e a comunicação ao NUMOPEDE/OAB são **decisão sua**, como modelos opcionais.
10. **Figuras anotadas**: página renderizada com as caixas numeradas. O repositório já tem `forensic_visual_evidence.py` e `forensic_pdf_report.py` como ponto de partida.

**Fora do alcance da ferramenta:**
- carimbo PJe de arquivos impressos pelo navegador;
- beneficiário retornado pelo aplicativo bancário;
- atribuição do código de empresa 0048.

Todos dependem de fonte externa ao PDF e estão registrados como limitação.
