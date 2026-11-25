-- (checagem, não gravada) Bloco de vazamento: o build para se esta consulta devolver alguma linha (cada linha é um
-- problema). 1) A janela do vazamento tem de terminar na última semana completa, a da rede de 26 s (os pares vêm de
-- lá). 2) Na foto atual, a regra refeita (_gap_candidate) tem de dar exatamente os pares de _network_pair (G53).
WITH r AS (
    SELECT source, department_a, subcategory_a, department_b, subcategory_b
    FROM _gap_directed WHERE photo = getvariable('vaz_janela_fim')
),
only_network AS (
    SELECT department_a, subcategory_a, department_b, subcategory_b FROM r WHERE source = 'rede'
    EXCEPT
    SELECT department_a, subcategory_a, department_b, subcategory_b FROM r WHERE source = 'regra'
),
only_rule AS (
    SELECT department_a, subcategory_a, department_b, subcategory_b FROM r WHERE source = 'regra'
    EXCEPT
    SELECT department_a, subcategory_a, department_b, subcategory_b FROM r WHERE source = 'rede'
)
SELECT 'gold.vazamento.janela_fim (' || getvariable('vaz_janela_fim') || ') diferente da última semana completa ('
       || w.week_end_current || ')' AS problem
FROM analysis_window w WHERE w.week_end_current <> getvariable('vaz_janela_fim')
UNION ALL
SELECT 'gold.vazamento.janela_semanas diferente da janela de 26 s da rede' FROM dim_period
WHERE period = getvariable('periodo_segmento') AND week_end - week_start + 1 <> getvariable('vaz_janela_semanas')
UNION ALL
SELECT 'par da rede que a regra refeita não dá: ' || department_a || ' ' || subcategory_a || ' -> ' || department_b || ' '
       || subcategory_b FROM only_network
UNION ALL
SELECT 'par da regra refeita que não está na rede: ' || department_a || ' ' || subcategory_a || ' -> ' || department_b
       || ' ' || subcategory_b FROM only_rule
UNION ALL
SELECT 'nenhum par da rede na foto atual' WHERE NOT EXISTS (SELECT 1 FROM r WHERE source = 'rede')
