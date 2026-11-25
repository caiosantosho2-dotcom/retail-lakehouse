-- (tabela auxiliar, não gravada) Bloco de vazamento (G51, G53): a regra dos pares da rede de cestas refeita em cada foto
-- de config_gap_photo, com as 26 semanas até a foto. Nós = as rede_nos maiores subcategorias pelo faturamento na janela
-- (a regra de network_node); par = dois nós na mesma cesta em par_cestas cestas ou mais, todos os clientes (a regra de
-- _network_pair sem amostra pequena). Na foto atual o build confere que esta regra dá exatamente os pares de
-- _network_pair (_gap_check); se não der, o pipeline para. Assim a foto histórica usa a mesma regra sem nada posterior.
WITH node AS (
    SELECT photo, department, subcategory, node
    FROM (
        SELECT f.photo, i.department, i.commodity_desc AS subcategory,
               row_number() OVER (PARTITION BY f.photo ORDER BY sum(i.revenue) DESC, i.department, i.commodity_desc) - 1 AS node
        FROM config_gap_photo f
        JOIN _item i ON i.week_no BETWEEN f.week_start AND f.week_end
        GROUP BY f.photo, i.department, i.commodity_desc
    )
    WHERE node < getvariable('rede_nos')
),
cs AS (
    SELECT DISTINCT f.photo, i.basket_id, n.node
    FROM config_gap_photo f
    JOIN _item i ON i.week_no BETWEEN f.week_start AND f.week_end
    JOIN node n ON n.photo = f.photo AND n.department = i.department AND n.subcategory = i.commodity_desc
    JOIN customer_group g ON g.household_key = i.household_key
),
pairs AS (
    SELECT a.photo, a.node AS node_a, b.node AS node_b, count(*) AS baskets_pair
    FROM cs a JOIN cs b ON b.photo = a.photo AND b.basket_id = a.basket_id AND b.node > a.node
    GROUP BY ALL
    HAVING count(*) >= getvariable('par_cestas')
)
SELECT p.photo, na.department AS department_a, na.subcategory AS subcategory_a,
       nb.department AS department_b, nb.subcategory AS subcategory_b, p.baskets_pair
FROM pairs p
JOIN node na ON na.photo = p.photo AND na.node = p.node_a
JOIN node nb ON nb.photo = p.photo AND nb.node = p.node_b
