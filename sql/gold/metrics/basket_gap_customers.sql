-- basket_gap_customers (A2): a lista que o CRM usaria. Cliente × par elegível no segmento 'todos', na foto atual: os
-- clientes que compram A (pelo menos vaz_min_cestas_a cestas) e não compraram B na janela. Não é exportada para o painel.
SELECT cp.household_key, p.department_a, p.subcategory_a, p.department_b, p.subcategory_b, p.rank::INTEGER AS rank
FROM _gap_pair p
JOIN _gap_customer_pair cp ON cp.photo = p.photo AND cp.pair_id = p.pair_id AND NOT cp.has_b
WHERE p.photo = getvariable('vaz_janela_fim') AND p.segment = 'todos' AND p.eligible
