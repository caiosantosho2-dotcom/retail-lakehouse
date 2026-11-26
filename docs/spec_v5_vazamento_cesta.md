# Spec — v5: bloco "Quem compra A e não leva B" (vazamento de cesta)

Vale para os dois repositórios. Parte A (lakehouse): a conta nasce na
gold, com exportação e contrato. Parte B (painel): o painel só mostra.
Regras de sempre: uma definição por métrica; nenhuma conta no navegador
além de somar o que soma; igualdade com o que já existe (o contrato 5.1
não muda); nada de push sem o Caio pedir. Ordem: Parte A inteira e
commitada, depois Parte B.

## Por que este bloco
Pergunta: em quais pares de subcategorias há mais clientes comprando só
metade (compram A com frequência e nunca levam B), e quanto isso vale?
Decisor: CRM e trade marketing. Restrição: número de campanhas (3, 5
ou 10). Ação: ofertar B para quem compra A e não leva B.

## Parte A — Lakehouse

### A0. Parâmetros (config, em gold.vazamento)
- janela: as 26 semanas que terminam na semana 101 (foto fixa, como o
  CRM);
- min_cestas_a: 3 (cliente "compra A" = pelo menos 3 cestas com A na
  janela);
- min_clientes_a: 100 (pares com menos compradores de A ficam fora);
- min_lift_clientes: 1,5 (ver A1);
- campanhas: [3, 5, 10];
- foto_historica: 85, com as 16 semanas seguintes (86 a 101) para o
  teste.
- grupos_condicao: grupos de subcategorias de condição (pet, bebê, tabaco
  e outras em que não comprar indica não ter a condição, e não comprar em
  outro lugar). Lista aprovada pelo Caio (G55).
- bootstrap: 1.000 repetições e semente fixa (intervalo do teste
  histórico).

### A1. gold/metrics/basket_gap_pairs
Pares candidatos: os pares que já existem na gold (a mesma tabela e o
mesmo corte de 200 cestas da rede de cestas), lidos nos dois sentidos
(A→B e B→A são linhas diferentes). Nenhuma definição nova de "par".

Grão: par dirigido (A→B) × segmento (todos + os 4 segmentos), na janela.

| Coluna | Significado |
|---|---|
| sub_a, sub_b, dept_a, dept_b | subcategorias e departamentos |
| clientes_a | clientes com pelo menos min_cestas_a cestas com A |
| clientes_a_com_b | desses, os que compraram B pelo menos uma vez |
| clientes_sem_b | clientes_a − clientes_a_com_b |
| adocao_b_dado_a | clientes_a_com_b / clientes_a |
| adocao_b_geral | clientes ativos na janela que compraram B / clientes ativos |
| lift_clientes | adocao_b_dado_a / adocao_b_geral |
| gasto_b_tipico | mediana do faturamento em B, na janela, entre os clientes_a_com_b |
| valor_potencial | clientes_sem_b × gasto_b_tipico (teto, não promessa) |
| elegivel | clientes_a ≥ min_clientes_a, lift_clientes ≥ min_lift_clientes e regra de condição |
| rank | ordem por valor_potencial desc entre os elegíveis do segmento; empate por sub_a, sub_b |

- "Segmento" = o segmento atual do cliente, a mesma definição do resto
  da gold. As linhas por segmento ficam na gold (transparência), mas o
  painel usa só "todos" (ver B2).
- Regra de condição (G55): se B pertence a um grupo de condição, o par só
  é elegível quando A pertence ao mesmo grupo (DOG TREATS → DOG FOODS
  entra; COLD CEREAL → DOG FOODS não entra). Vale também na janela 60–85
  do teste histórico.
- Somas em DECIMAL (G50). Mediana com regra explícita (média dos dois
  do meio se o número for par).

### A2. gold/metrics/basket_gap_customers (não exportado)
Grão: cliente × par elegível (segmento "todos"): household_key, sub_a,
sub_b. É a lista que o CRM usaria. Fica só na gold e não vai para o
painel.

### A3. gold/metrics/basket_gap_capacity
Grão: campanhas (3, 5, 10) × segmento. Pega os N primeiros pares por
rank.

| Coluna | Significado |
|---|---|
| campanhas | N |
| pares | lista dos N pares (sub_a → sub_b) |
| clientes_unicos | clientes distintos em pelo menos um dos N pares (sem contar duas vezes) |
| valor_potencial_total | soma do valor_potencial dos N pares |
| hist_adocao_sinalizados | teste: na foto 85 (26 semanas até a 85, mesma regra), dos clientes sem B nos N pares, a fração que comprou B nas semanas 86 a 101 |
| hist_adocao_demais_bruta | a mesma fração entre os clientes ativos na foto 85 que não compram A nem B |
| hist_adocao_demais_ajustada | a fração dos "demais" padronizada pela atividade dos sinalizados (regra abaixo) |
| hist_diferenca_pp | hist_adocao_sinalizados − hist_adocao_demais_ajustada, em pontos percentuais |
| hist_ic95_inf, hist_ic95_sup | intervalo de 95% da diferença, por bootstrap por cliente |

O teste no histórico usa só dados até a semana 85 para escolher os pares
e os clientes (nada posterior à foto). Se os sinalizados não adotarem
mais que os demais, isso aparece no painel, sem esconder.

- Unidade do teste: cliente × par, somando os N pares. Sinalizado = cliente
  com pelo menos min_cestas_a cestas de A e sem B na janela 60–85; demais =
  cliente com compra na janela 60–85, sem nenhuma cesta de A e sem B.
  Adotou = comprou B nas semanas 86 a 101.
- Pares do teste: a mesma regra da rede (as maiores subcategorias e o corte
  de 200 cestas) refeita na janela 60–85. A mesma regra na janela até a 101
  tem de reproduzir exatamente os pares da rede; se não, o pipeline para.
- Ajuste por atividade (padronização direta): os sinalizados são clientes
  mais ativos, o que infla a comparação bruta. Os clientes com compra na
  janela 60–85 são divididos em quartis do número de cestas na janela; a
  adoção dos "demais" é calculada em cada quartil e ponderada pela
  distribuição dos sinalizados nos mesmos quartis. O painel compara com a
  ajustada; as duas ficam na gold e no JSON.
- Intervalo de confiança: bootstrap por cliente (reamostra clientes com
  compra na janela 60–85, não linhas cliente × par, porque o mesmo cliente
  aparece em vários pares), 1.000 repetições, semente fixa no config;
  percentis 2,5 e 97,5 da diferença. A gold continua idêntica entre
  rodadas.
- hist_* só no segmento "todos": o segmento atual usa dados posteriores à
  foto 85. Nos 4 segmentos, as colunas hist_* ficam nulas. Os clientes
  "Sem segmento" da foto 85 entram no "todos".

### A4. Conferência (por outro caminho)
- clientes_a = clientes_a_com_b + clientes_sem_b em toda linha;
- as contagens dos 4 segmentos somam o "todos" (cada cliente tem um
  segmento só);
- refazer por SQL próprio o par CHEESES → DELI MEATS no segmento "todos"
  (clientes_a, clientes_sem_b e gasto_b_tipico);
- clientes_unicos ≤ soma de clientes_sem_b dos N pares;
- nenhum par elegível com lift_clientes < 1,5;
- nenhum par elegível com B de um grupo de condição e A fora do grupo.

### A5. Exportação e contrato 5.2 (só acréscimo)
- vazamento_cesta.json: de basket_gap_pairs, só os elegíveis com rank ≤
  20, por segmento, com colunas em português (subcategoria_a,
  subcategoria_b, departamento_a, departamento_b, clientes_a,
  clientes_sem_b, adocao_b_dado_a, adocao_b_geral, lift_clientes,
  gasto_b_tipico, valor_potencial, rank, segmento).
- vazamento_campanhas.json: de basket_gap_capacity.
- Contratos novos em contracts/; manifest com versao_contrato 5.2.
  Nenhum arquivo existente muda.
- reconcile: os arquivos existentes continuam iguais ao gabarito
  congelado; os novos são conferidos pela A4.

### A6. Testes, decisões e fim da Parte A
- Testes: frequência mínima (cliente com 2 cestas de A não conta);
  lift_clientes num caso pequeno feito à mão; mediana com número par e
  ímpar de clientes; clientes_unicos sem dupla contagem; o teste
  histórico sem dado posterior à foto; contrato 5.2.
- Documento de decisões: G51 (definição do vazamento: frequência mínima,
  pares da rede, lift no nível do cliente), G52 (valor_potencial é teto:
  não é causal, a base não tem custo nem margem, conversão
  desconhecida), G53 (teste histórico na foto 85).
- python -m src.pipeline com código 0. Commit:
  "feat: gold para o bloco de vazamento de cesta (v5)". Rodar o pipeline
  de novo para o manifest sair com o commit limpo.
- Relatório em docs/validacao/v5_gold.md: os 10 primeiros pares do
  "todos", os números da A3 e o resultado do teste histórico.

## Parte B — Painel (C:\retail-bi-dashboard, branch v5-vazamento-cesta)

### B1. Dados
Copiar os contratos 5.2 do lakehouse e rodar
scripts/importar_lakehouse.py. O importador aceita 5.2 e recusa outra
versão.

### B2. Bloco "Quem compra A e não leva B"
(aba Cestas & Marcas, primeiro card, com destaque de card principal)
- Subtítulo: "Clientes que compram A com frequência e nunca levam B".
- Etiqueta: "últimas 26 semanas da base" (o bloco não segue o período)
  e "todos os clientes" (o bloco não segue o filtro de segmento).
- Controle segmentado "Campanhas": 3, 5 e 10, com 5 como padrão.
- 2 números: clientes únicos e "Até US$ X" (valor potencial), um em
  cada linha, cada valor inteiro numa linha só (sem quebra no meio).
  (Correção de 26/11/2026, decisão do Caio: "Pares escolhidos" saiu, porque
  é só o número de campanhas, já mostrado no controle.)
- A tabela dos pares fica ao lado dos números no desktop e abaixo deles no
  celular, com o valor de cada par: é ela que mostra quais pares têm o
  potencial dos números.
- Tabela com as 10 primeiras linhas pela ordem das campanhas (`ordem_campanha` de 1 a 10, segmento "todos"; G56: no máximo
  1 par por B), não pelo rank. Assim as N campanhas escolhidas são sempre as N primeiras linhas, e os 3 números fecham com
  elas (com 10 campanhas, a 8ª, a 9ª e a 10ª são os ranks 23, 24 e 28). Colunas:
  "Se compra", "Não leva", "Clientes sem B", "Levam B" (ex.: "62% dos
  compradores de A vs. 30% de todos") e "Valor potencial" (ex.: "até
  US$ 12,4 mil"). As N linhas escolhidas ficam destacadas.
- Teste histórico em comparação compacta (correção de 26/11/2026, decisão
  do Caio; substitui a frase "No teste com dados antigos, ...", que era
  frase gerada a partir de números e usava jargão):
  - rótulo: "Passaram a comprar B depois";
  - duas linhas: "Clientes da lista" X% e "Clientes parecidos" Y%, com X em
    destaque (barra curta e número em peso 700). X é
    hist_adocao_sinalizados; Y é a adoção ajustada
    (hist_adocao_demais_ajustada);
  - se o intervalo de 95% inclui o zero, a etiqueta curta "diferença não
    confirmada"; se não inclui, nenhuma etiqueta;
  - o método (quando foi o teste, atividade parecida, intervalo em pontos
    percentuais) fica só no ⓘ.
- Cada card da aba desenha isolado: um erro num card mostra uma mensagem
  curta no próprio card e o erro no console, e não apaga os outros.
- ⓘ: por que o bloco é sempre de todos os clientes (nos Fiéis, quase
  todos já compram de tudo, e nenhum par chega a ser 1,5 vez mais comum
  entre quem compra A; em Esporádicos e Em pausa, nenhum par chega a 100
  compradores de A); pares de condição (ração, fralda, cigarro) só entram
  quando A é do mesmo grupo; frequência mínima de 3 cestas; o par precisa ser pelo menos 1,5
  vez mais comum entre quem compra A; o valor é um teto (não é causal, a
  base não tem custo nem margem); como foi feito o teste histórico; e
  "o CRM recebe a lista de clientes, o painel mostra o resumo".
- Sem lista de clientes na tela.
- Filtros: não segue o segmento (sempre "todos"); não muda com o período; o departamento
  destaca os pares em que A ou B são do departamento; clicar numa linha
  seleciona a subcategoria A (como já acontece na rede).

### B3. Ajustes visuais que ficaram da v4.3
- Nenhuma palavra quebrada no meio (tabela "Pares característicos",
  lista de departamentos): quebrar só entre palavras e dar largura
  mínima às colunas de texto.
- "Top 10 subcategorias": sem espaços grandes entre as barras (altura
  do gráfico proporcional ao número de barras).
- Nenhum rótulo de eixo cortado à esquerda (ex.: "...ZN MEAT/MEAT
  DINNERS").

### B4. Testes e documentação
- Testes automáticos existentes, sem capturas; números da tela = JSON
  (campanhas 5, segmento "todos"); gestos no bloco novo; console limpo;
  1440x900 e 390x844.
- README (o que tem em cada aba), docs/mudancas/resumo_v5.md e
  docs/validacao/v5_painel.md.
- Commit: "feat: bloco de vazamento de cesta (v5)". Se os testes
  passarem, merge na main e git log. Sem push.

### B5. O bloco nasce sem maneirismos de IA (vale para B2 e B3)
O bloco é conferido contra esta lista antes do commit, e o resultado
(regra, ok ou o que foi feito) vai numa tabela em
docs/validacao/v5_painel.md.

Texto
1. Título sem o formato "X: Y". Subtítulo de até ~10 palavras. Um ⓘ só,
   com o método.
2. Sem caixa-alta espaçada nos rótulos.
3. Sem "·" em cadeia; "×" só como multiplicador numérico; sem símbolos
   decorativos (⇄, ⚠, ◐, →). Ícones, quando precisar, em SVG.
4. Não repetir o estado dos filtros; etiqueta só se muda a leitura.
5. Sem jargão na tela: "lift", "rank", "teto", "foto", "semana 85" e
   "elegível" ficam no ⓘ e na Metodologia. O "até" já diz que o valor
   é um teto.
6. Tabela, não frases geradas por linha. Sem "O modelo ganha".

Números
7. O formatador único do site: US$ com "mil"/"mi" e 1 casa; percentuais
   abaixo de 10% com 1 casa (7,3% vs. 5,8%, porque 7% vs. 6% esconde a
   diferença) e a partir de 10% sem decimal; multiplicador com 1 casa.
   Centavos não aparecem no bloco.

Componentes
8. "Campanhas" em controle segmentado (pílula só nos filtros).
9. Sem botão "Tabela": o bloco já é uma tabela, com cabeçalhos
   acessíveis.
10. Sem listar zeros; legendas, se houver, com bolinha.
11. Nomes de subcategoria inteiros: quebra só entre palavras, nome
    completo no tooltip, nunca "…".

Cor e leitura
12. Todo texto com pelo menos 4,5:1; nada de cinza-claro.
13. Destaque das N linhas escolhidas com a cor primária em fundo suave
    (contraste conferido); verde e vermelho só para variação.
