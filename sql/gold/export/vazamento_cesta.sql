-- vazamento_cesta.json (v5): metrics.basket_gap_pairs, os elegíveis com rank até vaz_exportar_top e os que estão entre
-- as campanhas (ordem_campanha até a maior das campanhas; G56: com no máximo 1 par por B, a ordem das campanhas pula
-- pares). ordem_campanha nula = par que repete um B. Ordem: 'todos' primeiro, depois os segmentos do config; rank.
SELECT p.subcategory_a AS subcategoria_a, p.subcategory_b AS subcategoria_b,
       p.department_a AS departamento_a, p.department_b AS departamento_b,
       p.customers_a AS clientes_a, p.customers_without_b AS clientes_sem_b,
       ROUND(p.adoption_b_given_a, 4) AS adocao_b_dado_a, ROUND(p.adoption_b_overall, 4) AS adocao_b_geral,
       ROUND(p.lift_customers, 4) AS lift_clientes,
       ROUND(p.typical_spend_b, 2)::DOUBLE AS gasto_b_tipico, ROUND(p.potential_value, 2)::DOUBLE AS valor_potencial,
       p.rank, p.campaign_rank AS ordem_campanha, p.segment AS segmento
FROM basket_gap_pairs p
LEFT JOIN config_segment s ON s.segment = p.segment
WHERE p.eligible AND (p.rank <= getvariable('vaz_exportar_top')
                    OR p.campaign_rank <= (SELECT max(campaigns) FROM config_gap_campaign))
ORDER BY p.segment <> 'todos', s.bit, p.rank
