-- (tabela auxiliar, não gravada) Bloco de vazamento (G51, G52): par dirigido A→B × segmento, por foto. Todas as contas
-- do bloco estão aqui, numa definição só: basket_gap_pairs é a foto atual e o teste histórico usa a foto histórica.
-- Grade completa: todo par usado × todo segmento da foto (sem comprador de A, as contagens são zero e o par não é
-- elegível). Segmentos: 'todos' e, só na foto atual, os 4 do config (_gap_customer).
-- customers_a = clientes que compram A; customers_a_with_b = desses, os que compraram B; adoption_b_given_a = a razão
-- dos dois; adoption_b_overall = clientes com compra na janela que compraram B, sobre os clientes com compra na janela;
-- lift_customers = a razão das duas adoções. typical_spend_b = mediana do faturamento em B entre os customers_a_with_b
-- (regra explícita, em DECIMAL); potential_value = customers_without_b × typical_spend_b (teto, G52).
-- condition_ok (G55): se B pertence a um grupo de condição (config_gap_condition: ração, fralda, cigarro...), o par só
-- passa quando A pertence ao mesmo grupo; sem grupo, sempre passa. Não comprar B ali indica não ter a condição.
-- excluded_b (G55): B está em config_gap_exclude (tabaco, fórmula infantil, dados de saúde): nunca é B, nem no grupo.
-- seasonal_b (G56): B é sazonal na foto (_gap_seasonal: fração das 4 semanas de maior venda acima do limite).
-- eligible = customers_a >= vaz_min_clientes_a, lift_customers >= vaz_min_lift_clientes, condition_ok, NOT excluded_b e
-- NOT seasonal_b. rank = ordem por potential_value decrescente entre os elegíveis do segmento, empate por subcategory_a,
-- subcategory_b (e departamentos). campaign_rank (G56, diversidade) = a ordem das campanhas: os elegíveis pela ordem do
-- rank, com no máximo vaz_max_pares_por_b pares por B (o par que repete um B além disso fica sem campaign_rank e o
-- seguinte toma o lugar). As N campanhas são campaign_rank <= N.
WITH segments AS (
    SELECT photo, segment, count(*) AS customers_with_purchase_window FROM _gap_customer GROUP BY ALL
),
grid AS (
    SELECT d.photo, s.segment, s.customers_with_purchase_window, d.pair_id,
           d.department_a, d.subcategory_a, d.department_b, d.subcategory_b
    FROM _gap_directed d JOIN segments s ON s.photo = d.photo
    WHERE d.used
),
b_buyers AS (
    SELECT c.photo, c.segment, s.department, s.subcategory, count(*) AS customers_b
    FROM _gap_customer c
    JOIN _gap_customer_sub s ON s.photo = c.photo AND s.household_key = c.household_key AND s.baskets > 0
    GROUP BY ALL
),
cp AS (
    SELECT c.segment, p.photo, p.pair_id, p.household_key, p.has_b, p.revenue_b
    FROM _gap_customer_pair p
    JOIN _gap_customer c ON c.photo = p.photo AND c.household_key = p.household_key
),
counts AS (
    SELECT photo, segment, pair_id, count(*) AS customers_a, count(*) FILTER (WHERE has_b) AS customers_a_with_b
    FROM cp GROUP BY ALL
),
spend AS (
    SELECT photo, segment, pair_id, median_middle(min(revenue_b), max(revenue_b)) AS typical_spend_b
    FROM (
        SELECT photo, segment, pair_id, revenue_b,
               row_number() OVER (PARTITION BY photo, segment, pair_id ORDER BY revenue_b, household_key) AS position,
               count(*) OVER (PARTITION BY photo, segment, pair_id) AS n
        FROM cp WHERE has_b
    )
    WHERE is_median_position(position, n)
    GROUP BY ALL
),
base AS (
    SELECT g.photo, g.segment, g.pair_id, g.department_a, g.subcategory_a, g.department_b, g.subcategory_b,
           coalesce(k.customers_a, 0) AS customers_a,
           coalesce(k.customers_a_with_b, 0) AS customers_a_with_b,
           coalesce(k.customers_a, 0) - coalesce(k.customers_a_with_b, 0) AS customers_without_b,
           adoption_rate(coalesce(k.customers_a_with_b, 0), k.customers_a) AS adoption_b_given_a,
           g.customers_with_purchase_window,
           coalesce(b.customers_b, 0) AS customers_b,
           adoption_rate(coalesce(b.customers_b, 0), g.customers_with_purchase_window) AS adoption_b_overall,
           s.typical_spend_b
    FROM grid g
    LEFT JOIN counts k ON k.photo = g.photo AND k.segment = g.segment AND k.pair_id = g.pair_id
    LEFT JOIN b_buyers b ON b.photo = g.photo AND b.segment = g.segment
                        AND b.department = g.department_b AND b.subcategory = g.subcategory_b
    LEFT JOIN spend s ON s.photo = g.photo AND s.segment = g.segment AND s.pair_id = g.pair_id
),
measured AS (
    SELECT b.*, lift_customers(b.adoption_b_given_a, b.adoption_b_overall) AS lift_customers,
           potential_value(b.customers_without_b, b.typical_spend_b) AS potential_value,
           NOT EXISTS (SELECT 1 FROM config_gap_condition cb WHERE cb.subcategory = b.subcategory_b)
           OR EXISTS (SELECT 1 FROM config_gap_condition cb JOIN config_gap_condition ca USING (condition_group)
                      WHERE cb.subcategory = b.subcategory_b AND ca.subcategory = b.subcategory_a) AS condition_ok,
           b.subcategory_b IN (SELECT subcategory FROM config_gap_exclude) AS excluded_b,
           s.season_share AS season_share_b, coalesce(s.is_seasonal, false) AS seasonal_b
    FROM base b
    LEFT JOIN _gap_seasonal s ON s.photo = b.photo AND s.department = b.department_b AND s.subcategory = b.subcategory_b
),
flagged AS (
    SELECT *, coalesce(customers_a >= getvariable('vaz_min_clientes_a')
                       AND lift_customers >= getvariable('vaz_min_lift_clientes') AND condition_ok
                       AND NOT excluded_b AND NOT seasonal_b, false) AS eligible
    FROM measured
),
ranked AS (
    SELECT *,
           CASE WHEN eligible THEN row_number() OVER (
               PARTITION BY photo, segment, eligible
               ORDER BY potential_value DESC, subcategory_a, subcategory_b, department_a, department_b) END AS rank
    FROM flagged
),
diverse AS (
    SELECT *,
           eligible AND (getvariable('vaz_max_pares_por_b') IS NULL
                         OR row_number() OVER (PARTITION BY photo, segment, eligible, department_b, subcategory_b ORDER BY rank)
                            <= getvariable('vaz_max_pares_por_b')) AS campaign_ok
    FROM ranked
)
SELECT * EXCLUDE (campaign_ok),
       CASE WHEN campaign_ok THEN row_number() OVER (PARTITION BY photo, segment, campaign_ok ORDER BY rank) END AS campaign_rank
FROM diverse
