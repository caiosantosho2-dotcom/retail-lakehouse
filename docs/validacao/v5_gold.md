Parte A pronta para revisão, ainda sem commit. A rodada completa do pipeline terminou com código 0, os 210 testes passam e a conferência deu OK (42 de 43 arquivos antigos iguais ao gabarito congelado, 20 de 20 gabaritos e todas as checagens da A4).

Com as regras de condição, exclusão, sazonalidade e diversidade, o teste com dados antigos passa a mostrar um sinal claro. Com 5 campanhas, **23,1% dos sinalizados compraram B, contra 13,7% de clientes parecidos**: uma diferença de 9,4 pp, com intervalo de 95% de 6,1 a 12,9 pp. Sem as regras, o resultado anterior (7,3% contra 5,8%) tinha o zero dentro do intervalo. A causa não era o feriado, e sim os pares de condição: quem não tem cachorro nem bebê não passa a comprar ração nem fralda.

# Validação — v5, Parte A: gold do bloco "Quem compra A e não leva B" (25/11/2026)

> Escopo: Parte A de `docs/spec_v5_vazamento_cesta.md`, com as decisões do Caio na aprovação do plano e nas duas revisões (G51 a G56). A escolha de etapas do pipeline (G57) foi para um commit separado, antes deste (`a13034a`). Ainda sem commit da v5 e sem push; a Parte B não foi iniciada.

## Os 10 pares das campanhas, segmento "todos"
Janela de 26 semanas até a semana 101, com 2.421 clientes com compra na janela. A ordem das campanhas é a do valor potencial, com no máximo 1 par por B (G56). Por isso a campanha 8 é o par de rank 23: os pares de rank 6, 7, 9 e 11 a 22 repetem um B que já tinha entrado.

| Campanha | Rank | Se compra (A) | Não leva (B) | Compradores de A | Sem B | Levam B: compradores de A | Levam B: todos | Lift | Gasto típico em B | Valor potencial (teto) |
|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | VEGETABLES - SHELF STABLE (GROCERY) | DELI MEATS (DELI) | 930 | 290 | 68,8% | 45,8% | 1,50 | US$ 19,96 | US$ 5.788,40 |
| 2 | 2 | VEGETABLES - SHELF STABLE (GROCERY) | MEAT - MISC (MEAT-PCKGD) | 930 | 398 | 57,2% | 37,8% | 1,51 | US$ 13,98 | US$ 5.564,04 |
| 3 | 3 | BEEF (MEAT) | PORK (MEAT) | 1.109 | 302 | 72,8% | 45,8% | 1,59 | US$ 17,21 | US$ 5.197,42 |
| 4 | 4 | VEGETABLES - SHELF STABLE (GROCERY) | FROZEN MEAT (MEAT-PCKGD) | 930 | 399 | 57,1% | 37,3% | 1,53 | US$ 12,67 | US$ 5.055,33 |
| 5 | 5 | VEGETABLES - SHELF STABLE (GROCERY) | LAUNDRY DETERGENTS (GROCERY) | 930 | 367 | 60,5% | 39,6% | 1,53 | US$ 13,52 | US$ 4.961,84 |
| 6 | 8 | SOUP (GROCERY) | SEAFOOD - FROZEN (SEAFOOD-PCKGD) | 988 | 440 | 55,5% | 36,6% | 1,52 | US$ 10,99 | US$ 4.835,60 |
| 7 | 10 | TROPICAL FRUIT (PRODUCE) | CHEESES (DELI) | 937 | 386 | 58,8% | 38,5% | 1,53 | US$ 12,01 | US$ 4.635,86 |
| 8 | 23 | CRACKERS/MISC BKD FD (GROCERY) | MAGAZINE (DRUG GM) | 928 | 560 | 39,7% | 26,1% | 1,52 | US$ 7,49 | US$ 4.191,60 |
| 9 | 24 | BEERS/ALES (GROCERY) | DOMESTIC WINE (GROCERY) | 403 | 239 | 40,7% | 17,1% | 2,39 | US$ 17,33 | US$ 4.140,68 |
| 10 | 28 | BEEF (MEAT) | CHICKEN (MEAT) | 1.109 | 266 | 76,0% | 50,6% | 1,50 | US$ 15,21 | US$ 4.045,86 |

- **Os pares ficaram mais "de cesta":** carnes, frios, queijo, peixe e detergente, sem ração, fralda, cigarro nem peru.
- **BEERS/ALES → DOMESTIC WINE passa pela regra de condição** (os dois são do grupo álcool) e tem o maior lift da lista (2,39).
- **O valor potencial por par caiu:** o maior passou de US$ 23,7 mil (fralda) para US$ 5,8 mil. Os B novos são mais baratos e já muito comprados.
- **Para a Parte B:** VEGETABLES - SHELF STABLE é o A de 4 das 5 primeiras campanhas, então elas falam com clientes parecidos. Com 5 campanhas são 911 clientes distintos, para uma soma de 1.756 cliente × par. A diversidade é só no B (decisão G56).

## Pares removidos por regra (segmento "todos", foto atual)
Dos 4.750 pares dirigidos, 1.453 passam nos cortes de 100 compradores de A e lift de 1,5. As regras novas tiram 122 deles, e ficam **1.331 elegíveis**. Os 2 pares com B = CIGARETTES falham na condição e na exclusão ao mesmo tempo e contam só na exclusão; assim cada par aparece numa linha só.

| Regra | Pares removidos | B atingidos (pares) | Maiores exemplos (A → B, clientes sem B, valor potencial) |
|---|---:|---|---|
| Condição (G55): B de grupo, A fora dele | 39 | DOG FOODS (27), CAT FOOD (8), BEERS/ALES (2), DIAPERS & DISPOSABLES (2) | COLD CEREAL → DIAPERS & DISPOSABLES (687; US$ 23.680,89); CANNED JUICES → DIAPERS & DISPOSABLES (519; US$ 17.422,83); VEGETABLES - SHELF STABLE → DOG FOODS (605; US$ 11.482,90) |
| Exclusão (G55): B na lista | 3 | CIGARETTES (2), COLD AND FLU (1) | BAKED SWEET GOODS → CIGARETTES (417; US$ 7.927,17); BEERS/ALES → CIGARETTES (253; US$ 3.936,68); CANDY - PACKAGED → COLD AND FLU (338; US$ 2.660,06) |
| Sazonalidade (G56, acima de 20%) | 80 | BAKING NEEDS (33; 23,1%), SMOKED MEATS (24; 28,6%), TURKEY (16; 41,9%), GREETING CARDS/WRAP/PARTY SPLY (7; 20,4%) | BEEF → TURKEY (713; US$ 8.826,94); CRACKERS/MISC BKD FD → TURKEY (581; US$ 8.128,19); EGGS → TURKEY (648; US$ 8.100,00) |

A diversidade não tira ninguém dos elegíveis. Ela só pula, na ordem das campanhas, o par que repete um B: com 10 campanhas, foram pulados os pares de rank 6, 7, 9, 11 a 22 e 25 a 27.

## Pares entre departamentos
774 dos 1.331 elegíveis (58%) ligam departamentos diferentes, e 6 das 10 campanhas também. Exemplos:
- **VEGETABLES - SHELF STABLE (GROCERY) → DELI MEATS (DELI):** 290 clientes sem B; 68,8% dos compradores de A levam frios, contra 45,8% de todos.
- **SOUP (GROCERY) → SEAFOOD - FROZEN (SEAFOOD-PCKGD):** 440 sem B; 55,5% contra 36,6%.
- **TROPICAL FRUIT (PRODUCE) → CHEESES (DELI):** 386 sem B; 58,8% contra 38,5%.
- **CRACKERS/MISC BKD FD (GROCERY) → MAGAZINE (DRUG GM):** 560 sem B; 39,7% contra 26,1%.

Na prática, a oferta de B pode ficar no corredor de A, onde o cliente já passa.

## Capacidade e teste histórico (A3), segmento "todos"

| Campanhas | Clientes únicos | Valor potencial total (teto) | Sinalizados (cliente × par) | Adotaram B: sinalizados | Demais: bruta | Demais: ajustada | Diferença (pp) | IC 95% (pp) |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 3 | 749 | US$ 16.549,86 | 1.217 | 25,3% | 11,1% | 12,5% | +12,8 | 8,6 a 16,8 |
| 5 | 911 | US$ 26.567,03 | 1.938 | 23,1% | 10,6% | 13,7% | +9,4 | 6,1 a 12,9 |
| 10 | 1.476 | US$ 48.416,63 | 3.687 | 20,7% | 9,6% | 10,9% | +9,7 | 7,8 a 11,7 |

- **Como foi feito:** na foto 85, pares e clientes saem das semanas 60–85 com as mesmas regras, incluindo a sazonalidade medida nas semanas 34–85. A adoção é medida nas semanas 86–101.
- **Intervalo:** bootstrap por cliente, 1.000 repetições, semente 42; as 1.000 repetições foram válidas nas 3 capacidades.
- **"Demais":** clientes ativos sem A e sem B (3.147 cliente × par com 5 campanhas), comparados quartil a quartil de atividade.
- **Pares da foto 85 com 5 campanhas:** BEEF → PORK, EGGS → COFFEE, EGGS → SEAFOOD - FROZEN, COLD CEREAL → MEAT - MISC e EGGS → LAUNDRY DETERGENTS.
- **Nos 4 segmentos** as colunas `hist_*` são nulas (G53). O bloco do painel usa só "todos" (G54).

## Antes e depois: teste histórico em quatro etapas cumulativas
São os mesmos SQL e o mesmo bootstrap do build, com as regras ligadas uma a uma. "Ajustada" é a adoção dos demais padronizada pela atividade.

| Etapa | Elegíveis (hoje / foto 85) | N | Sinalizados | Demais ajustada | Diferença (pp) | IC 95% (pp) | Zero no intervalo? |
|---|---|---:|---:|---:|---:|---|---|
| 1. Sem as regras novas | 1.453 / 1.637 | 3 | 6,6% | 5,7% | +0,9 | −1,0 a 2,8 | **sim** |
| | | 5 | 7,3% | 5,8% | +1,5 | −0,1 a 3,2 | **sim** |
| | | 10 | 8,0% | 6,1% | +1,9 | 0,2 a 3,4 | não, por pouco |
| 2. + condição e exclusão | 1.411 / 1.588 | 3 | 25,3% | 12,5% | +12,8 | 8,6 a 16,8 | não |
| | | 5 | 23,2% | 14,9% | +8,3 | 4,6 a 11,9 | não |
| | | 10 | 23,5% | 17,2% | +6,3 | 3,6 a 9,3 | não |
| 3. + sazonalidade | 1.331 / 1.547 | 3, 5, 10 | igual à etapa 2 | | | | |
| 4. + diversidade (final) | 1.331 / 1.547 | 3 | 25,3% | 12,5% | +12,8 | 8,6 a 16,8 | não |
| | | 5 | 23,1% | 13,7% | +9,4 | 6,1 a 12,9 | não |
| | | 10 | 20,7% | 10,9% | +9,7 | 7,8 a 11,7 | não |

**O que cada regra fez:**
- **Etapa 1 = o resultado anterior** (7,3% contra 5,8% com 5 campanhas), agora com intervalo: com 3 e 5 campanhas o zero está dentro, e com 10 fica fora por 0,2 pp. A diferença era pequena demais para afirmar que o sinal era real.
- **A condição e a exclusão são o que muda o resultado.** Os pares da foto 85 eram de fralda, ração e cigarro. Os sinalizados não compraram B depois porque não têm a condição (5,7% a 8,0% de adoção). Sem esses pares, os escolhidos são de cesta (porco, café, peixe, detergente), e a adoção dos sinalizados sobe para 23–25%.
- **A sazonalidade não muda nada no teste:** nenhum par escolhido na foto 85 tinha B sazonal. TURKEY só dominava a lista de hoje, porque a janela 76–101 pega o feriado. O resultado anterior, portanto, **não era efeito do feriado**. A regra mudou a lista de hoje, que é a que vai para o CRM.
- **A diversidade** troca pares de COFFEE e SEAFOOD - FROZEN repetidos na foto 85. Com 10 campanhas, os sinalizados caem para 20,7%, mas a ajustada cai mais, e a diferença fica em +9,7 pp com o intervalo mais estreito.

## Leitura honesta do teste
- **Tamanho do efeito:** com 5 campanhas, os sinalizados adotaram B 1,7 vez mais que clientes de atividade parecida (23,1% contra 13,7%). Para planejar, o cenário pessimista é o limite inferior: +6,1 pp.
- **Comparações múltiplas:** são 3 capacidades encaixadas (os 3 primeiros pares estão nos 5, e os 5 nos 10). Os três intervalos ficam longe do zero (o menor limite inferior é 6,1 pp), então uma correção não muda a conclusão.
- **Confusão que pode sobrar:** o ajuste é por quartil de cestas. Dentro do mesmo quartil, quem compra A com frequência ainda pode comprar mais de tudo que quem não compra A. Parte da diferença pode ser isso, e não "vazamento".
- **Não é causal:** ninguém recebeu oferta. O teste mostra que a regra aponta clientes que, sozinhos, passaram a comprar B mais que os parecidos. O efeito de uma campanha só se mede com grupo de controle (teste A/B ou holdout). Por isso o valor potencial continua sendo um teto (G52).
- **A regra foi validada, não os pares de hoje:** os pares da foto 85 e os de hoje têm em comum só BEEF → PORK, TROPICAL FRUIT → CHEESES e BEERS/ALES → DOMESTIC WINE (com 10 campanhas).

## Conferência por outro caminho (A4)
`python -m src.gold.reconcile`, na rodada completa (`pipeline_etapas` = as 5 etapas no manifest):

| Checagem | Resultado |
|---|---|
| A janela termina na última semana completa (101) | ✅ |
| `clientes_a = com B + sem B` em toda linha (23.750) | ✅ 0 diferenças |
| Os 4 segmentos somam o "todos" (5 contagens, todo par) | ✅ 0 diferenças |
| CHEESES → DELI MEATS refeito direto da silver: compradores de A, sem B e gasto típico | ✅ 391, 33 e US$ 33,295 nos dois caminhos (o par é elegível, rank 737) |
| Clientes únicos ≤ soma de clientes sem B; campanhas em `ordem_campanha` 1..N, na ordem do rank, sem repetir B (15 linhas) | ✅ |
| Colunas `hist_*` nulas fora do "todos" | ✅ |
| Nenhum par elegível com lift < 1,5 | ✅ 0 |
| Nenhum par elegível com B de condição e A fora do grupo (20 subcategorias em grupos) | ✅ 0 |
| Nenhum par elegível com B na lista de exclusão (8 subcategorias) | ✅ 0 |
| Fração sazonal refeita direto da silver = a da gold, em todo B; nenhum B elegível acima de 20% | ✅ |
| Intervalo coerente com a diferença e com 1.000 repetições válidas (N = 3, 5 e 10) | ✅ |
| Arquivos antigos × gabarito congelado | ✅ 42 de 43 iguais (a única diferença é a explicada na G35); gabaritos: 20 de 20 |

## Outras verificações
- **Grão:** chave única nas 3 tabelas novas. `basket_gap_pairs` tem 23.750 linhas, `basket_gap_customers` 180.725 e `basket_gap_capacity` 15.
- **Exportação:**
  - `vazamento_cesta.json`: 44 linhas, 14.764 bytes.
  - `vazamento_campanhas.json`: 15 linhas, 8.848 bytes.
  - A maior aba × período tem 740.227 bytes, abaixo do limite de 1,5 MB.
  - Manifest em 5.2, com `parametros_vazamento` e `pipeline_etapas`.
- **Testes:** 210 passando. Os novos cobrem:
  - os casos à mão da A6;
  - bruta e ajustada diferentes;
  - intervalo: mesma semente dá o mesmo intervalo, a reamostragem é por cliente e, com peso 1, a diferença é a da gold;
  - regra de condição nas duas fotos;
  - exclusão dentro do grupo;
  - sazonalidade feita à mão e sem dado posterior à foto;
  - diversidade;
  - contrato 5.2, e os contratos anteriores iguais aos do commit `a13034a`;
  - escolha de etapas do pipeline.
- **Rodada completa:** 462 s, com código 0.

## E daí?
- **Conclusão:** com as regras de CRM responsável, a lista aponta pares de cesta, e no teste com dados antigos os clientes sinalizados compraram B bem mais que clientes parecidos (+9,4 pp com 5 campanhas; intervalo de 6,1 a 12,9 pp).
- **Ação:** com 5 campanhas, o CRM alcançaria 911 clientes distintos, com um teto de US$ 26,6 mil. A lista sai de `basket_gap_customers`.
- **Próximo passo recomendado:** uma campanha com grupo de controle, para medir o efeito real da oferta.
- **Limitações:**
  - não é causal;
  - não há custo, margem nem conversão;
  - o ajuste por atividade é por quartil;
  - é uma foto histórica só;
  - os pares de hoje e os da foto 85 são, na maioria, diferentes.
