-- vazamento_campanhas.json (v5): metrics.basket_gap_capacity. Ordem: 'todos' primeiro e depois os segmentos na ordem
-- do config; campanhas. As colunas hist_* só existem no segmento 'todos' (G53); a ajustada é a que o painel compara,
-- e o intervalo (pontos percentuais) diz se a diferença pode ser zero.
SELECT c.campaigns AS campanhas, c.segment AS segmento,
       list_transform(coalesce(c.pairs, []), lambda x: struct_pack(
           subcategoria_a := x.subcategory_a, subcategoria_b := x.subcategory_b,
           departamento_a := x.department_a, departamento_b := x.department_b)) AS pares,
       c.unique_customers AS clientes_unicos,
       ROUND(c.potential_value_total, 2)::DOUBLE AS valor_potencial_total,
       ROUND(c.hist_adoption_flagged, 4) AS hist_adocao_sinalizados,
       ROUND(c.hist_adoption_others_raw, 4) AS hist_adocao_demais_bruta,
       ROUND(c.hist_adoption_others_adjusted, 4) AS hist_adocao_demais_ajustada,
       ROUND(c.hist_difference_pp, 2) AS hist_diferenca_pp,
       ROUND(c.hist_ci95_low, 2) AS hist_ic95_inf, ROUND(c.hist_ci95_high, 2) AS hist_ic95_sup
FROM basket_gap_capacity c
LEFT JOIN config_segment s ON s.segment = c.segment
ORDER BY c.segment <> 'todos', s.bit, c.campaigns
