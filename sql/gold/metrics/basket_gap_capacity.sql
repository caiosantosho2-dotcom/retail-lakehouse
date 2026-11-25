-- basket_gap_capacity (A3, G53, G56): se o CRM só consegue N campanhas, os N primeiros pares por campaign_rank (a ordem
-- do rank com no máximo vaz_max_pares_por_b pares por B). Grão: campaigns ×
-- segment ('todos' e os 4 segmentos atuais; o painel usa só 'todos', G54). Se houver menos que N elegíveis, entram os
-- que existem (pairs_n).
-- Foto atual: pairs (os N pares, na ordem de campaign_rank), unique_customers (clientes distintos sem B em pelo menos um dos N
-- pares, sem contar duas vezes) e potential_value_total (soma em DECIMAL dos potential_value dos N pares).
-- Teste histórico (só no segmento 'todos'; nulo nos 4 segmentos, G53), das linhas de _gap_hist_unit (cliente × par,
-- somando os N pares da foto histórica): hist_adoption_flagged = fração dos sinalizados que adotou B;
-- hist_adoption_others_raw = a fração bruta dos demais; hist_adoption_others_adjusted = a fração dos demais em cada
-- quartil de atividade, ponderada pela distribuição dos sinalizados nos quartis (padronização direta). Se algum quartil
-- com sinalizados não tiver nenhum "demais", a ajustada fica nula (não há com o que comparar ali).
-- hist_difference_pp = sinalizados − demais ajustada, em pontos percentuais. hist_ci95_low e hist_ci95_high (intervalo
-- de 95% por bootstrap por cliente) entram no build, em Python (intervalo_vazamento), e ficam nulos aqui.
WITH top AS (
    SELECT c.campaigns, p.photo, p.segment, p.pair_id, p.campaign_rank, p.department_a, p.subcategory_a,
           p.department_b, p.subcategory_b, p.potential_value
    FROM config_gap_campaign c
    JOIN _gap_pair p ON p.campaign_rank <= c.campaigns
    WHERE p.photo = getvariable('vaz_janela_fim') OR (p.photo = getvariable('vaz_foto_historica') AND p.segment = 'todos')
),
current_pairs AS (
    SELECT campaigns, segment, count(*) AS pairs_n,
           list(struct_pack(department_a := department_a, subcategory_a := subcategory_a,
                            department_b := department_b, subcategory_b := subcategory_b) ORDER BY campaign_rank) AS pairs,
           sum(potential_value) AS potential_value_total
    FROM top WHERE photo = getvariable('vaz_janela_fim')
    GROUP BY ALL
),
current_customers AS (
    SELECT t.campaigns, t.segment, count(DISTINCT cp.household_key) AS unique_customers
    FROM top t
    JOIN _gap_customer_pair cp ON cp.photo = t.photo AND cp.pair_id = t.pair_id AND NOT cp.has_b
    JOIN _gap_customer c ON c.photo = t.photo AND c.segment = t.segment AND c.household_key = cp.household_key
    WHERE t.photo = getvariable('vaz_janela_fim')
    GROUP BY ALL
),
hist_pairs AS (
    SELECT campaigns,
           list(struct_pack(department_a := department_a, subcategory_a := subcategory_a,
                            department_b := department_b, subcategory_b := subcategory_b) ORDER BY campaign_rank) AS hist_pairs
    FROM top WHERE photo = getvariable('vaz_foto_historica')
    GROUP BY ALL
),
totals AS (
    SELECT campaigns,
           count(*) FILTER (WHERE flagged) AS hist_flagged,
           count(*) FILTER (WHERE NOT flagged) AS hist_others,
           adoption_rate(count(*) FILTER (WHERE flagged AND adopted), count(*) FILTER (WHERE flagged)) AS flagged_rate,
           adoption_rate(count(*) FILTER (WHERE NOT flagged AND adopted), count(*) FILTER (WHERE NOT flagged)) AS others_rate
    FROM _gap_hist_unit GROUP BY ALL
),
stratum AS (
    SELECT campaigns, activity_quartile,
           count(*) FILTER (WHERE flagged) AS flagged,
           adoption_rate(count(*) FILTER (WHERE NOT flagged AND adopted), count(*) FILTER (WHERE NOT flagged)) AS others_rate
    FROM _gap_hist_unit GROUP BY ALL
),
adjusted AS (
    SELECT campaigns,
           CASE WHEN count(*) FILTER (WHERE flagged > 0 AND others_rate IS NULL) = 0 THEN
               standardized_rate(sum((flagged * coalesce(others_rate, 0))::DECIMAL(38, 12))::DOUBLE, sum(flagged)) END AS rate
    FROM stratum GROUP BY campaigns
),
grid_rows AS (
    SELECT c.campaigns, s.segment
    FROM config_gap_campaign c
    CROSS JOIN (SELECT DISTINCT segment FROM _gap_customer WHERE photo = getvariable('vaz_janela_fim')) s
)
SELECT r.campaigns, r.segment, coalesce(p.pairs_n, 0) AS pairs_n, p.pairs,
       coalesce(u.unique_customers, 0) AS unique_customers, p.potential_value_total,
       h.hist_pairs, t.hist_flagged, t.hist_others,
       t.flagged_rate AS hist_adoption_flagged, t.others_rate AS hist_adoption_others_raw, a.rate AS hist_adoption_others_adjusted,
       difference_pp(t.flagged_rate, a.rate) AS hist_difference_pp,
       NULL::DOUBLE AS hist_ci95_low, NULL::DOUBLE AS hist_ci95_high, NULL::INTEGER AS hist_bootstrap_valid
FROM grid_rows r
LEFT JOIN current_pairs p ON p.campaigns = r.campaigns AND p.segment = r.segment
LEFT JOIN current_customers u ON u.campaigns = r.campaigns AND u.segment = r.segment
LEFT JOIN hist_pairs h ON h.campaigns = r.campaigns AND r.segment = 'todos'
LEFT JOIN totals t ON t.campaigns = r.campaigns AND r.segment = 'todos'
LEFT JOIN adjusted a ON a.campaigns = r.campaigns AND r.segment = 'todos'
