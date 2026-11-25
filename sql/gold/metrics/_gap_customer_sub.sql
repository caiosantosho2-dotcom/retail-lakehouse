-- (tabela auxiliar, não gravada) Bloco de vazamento: cliente × subcategoria por foto. baskets e revenue = cestas com a
-- subcategoria e faturamento nela nas 26 semanas até a foto (revenue em DECIMAL, G50); bought_after = comprou a
-- subcategoria nas semanas do teste (after_start a after_end; nulas na foto atual, então sempre false). Uma linha
-- existe se o cliente comprou a subcategoria na janela ou depois dela.
SELECT f.photo, i.household_key, i.department, i.commodity_desc AS subcategory,
       count(DISTINCT i.basket_id) FILTER (WHERE i.week_no BETWEEN f.week_start AND f.week_end) AS baskets,
       coalesce(sum(i.revenue) FILTER (WHERE i.week_no BETWEEN f.week_start AND f.week_end), 0) AS revenue,
       count(*) FILTER (WHERE i.week_no BETWEEN f.after_start AND f.after_end) > 0 AS bought_after
FROM config_gap_photo f
JOIN _item i ON i.week_no BETWEEN f.week_start AND coalesce(f.after_end, f.week_end)
JOIN customer_group g ON g.household_key = i.household_key
GROUP BY f.photo, i.household_key, i.department, i.commodity_desc
