-- (tabela auxiliar, não gravada) Bloco de vazamento (G51): os pares candidatos lidos nos dois sentidos (A→B e B→A são
-- linhas diferentes), por foto. source = 'rede' (os pares de _network_pair: 26 s, todos os clientes, sem amostra pequena;
-- só na foto atual) ou 'regra' (_gap_candidate, em toda foto). used = os pares que a conta usa: na foto atual os da rede
-- (nenhuma definição nova de par), nas fotos históricas os da regra refeita na foto. pair_id identifica o par na foto.
WITH undirected AS (
    SELECT getvariable('vaz_janela_fim') AS photo, 'rede' AS source,
           na.department AS department_a, na.subcategory AS subcategory_a,
           nb.department AS department_b, nb.subcategory AS subcategory_b
    FROM _network_pair p
    JOIN network_node na ON na.node = p.node_a
    JOIN network_node nb ON nb.node = p.node_b
    WHERE p.period = getvariable('periodo_segmento') AND p.subset = 'todos' AND NOT p.small_sample
    UNION ALL
    SELECT photo, 'regra', department_a, subcategory_a, department_b, subcategory_b
    FROM _gap_candidate
),
both_ways AS (
    SELECT photo, source, department_a, subcategory_a, department_b, subcategory_b FROM undirected
    UNION ALL
    SELECT photo, source, department_b, subcategory_b, department_a, subcategory_a FROM undirected
)
SELECT photo::INTEGER AS photo, source,
       (row_number() OVER (PARTITION BY photo, source
                           ORDER BY department_a, subcategory_a, department_b, subcategory_b))::INTEGER AS pair_id,
       department_a, subcategory_a, department_b, subcategory_b,
       source = CASE WHEN photo = getvariable('vaz_janela_fim') THEN 'rede' ELSE 'regra' END AS used
FROM both_ways
