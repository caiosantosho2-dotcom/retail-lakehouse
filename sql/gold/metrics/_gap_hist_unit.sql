-- (tabela auxiliar, não gravada) Bloco de vazamento, teste histórico (G53): uma linha por campanhas × cliente × par,
-- na foto histórica e no segmento 'todos', com os N primeiros pares da foto (campaign_rank: mesmas regras de
-- elegibilidade, condição, exclusão, sazonalidade e diversidade, com as 26 semanas até a foto).
-- flagged = sinalizado: compra A (pelo menos vaz_min_cestas_a cestas) e não tem B na janela. NOT flagged = demais:
-- cliente com compra na janela, sem nenhuma cesta de A e sem B. adopted = comprou B nas semanas do teste.
-- activity_quartile = o quartil de cestas do cliente na janela (_gap_customer). basket_gap_capacity calcula as taxas a
-- partir daqui, e o intervalo de confiança do build reamostra os clientes destas mesmas linhas.
WITH top AS (
    SELECT c.campaigns, p.photo, p.pair_id, p.department_a, p.subcategory_a, p.department_b, p.subcategory_b
    FROM config_gap_campaign c
    JOIN _gap_pair p ON p.campaign_rank <= c.campaigns
    WHERE p.photo = getvariable('vaz_foto_historica') AND p.segment = 'todos'
)
SELECT t.campaigns, t.pair_id, cp.household_key, c.activity_quartile, true AS flagged, coalesce(s.bought_after, false) AS adopted
FROM top t
JOIN _gap_customer_pair cp ON cp.photo = t.photo AND cp.pair_id = t.pair_id AND NOT cp.has_b
JOIN _gap_customer c ON c.photo = t.photo AND c.segment = 'todos' AND c.household_key = cp.household_key
LEFT JOIN _gap_customer_sub s ON s.photo = t.photo AND s.household_key = cp.household_key
                             AND s.department = t.department_b AND s.subcategory = t.subcategory_b
UNION ALL
SELECT t.campaigns, t.pair_id, c.household_key, c.activity_quartile, false, coalesce(sb.bought_after, false)
FROM top t
JOIN _gap_customer c ON c.photo = t.photo AND c.segment = 'todos'
LEFT JOIN _gap_customer_sub sa ON sa.photo = t.photo AND sa.household_key = c.household_key
                              AND sa.department = t.department_a AND sa.subcategory = t.subcategory_a AND sa.baskets > 0
LEFT JOIN _gap_customer_sub sb ON sb.photo = t.photo AND sb.household_key = c.household_key
                              AND sb.department = t.department_b AND sb.subcategory = t.subcategory_b
WHERE sa.household_key IS NULL AND coalesce(sb.baskets, 0) = 0
