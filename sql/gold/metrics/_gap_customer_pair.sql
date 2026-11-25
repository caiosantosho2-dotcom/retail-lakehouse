-- (tabela auxiliar, não gravada) Bloco de vazamento (G51): cliente que "compra A" × par dirigido usado, por foto.
-- Compra A = pelo menos vaz_min_cestas_a cestas com A nas 26 semanas até a foto. has_b = comprou B pelo menos uma vez
-- na mesma janela; revenue_b = o faturamento dele em B na janela (DECIMAL; nulo sem B).
SELECT d.photo, d.pair_id, a.household_key, b.household_key IS NOT NULL AS has_b, b.revenue AS revenue_b
FROM _gap_directed d
JOIN _gap_customer_sub a
  ON a.photo = d.photo AND a.department = d.department_a AND a.subcategory = d.subcategory_a
LEFT JOIN _gap_customer_sub b
  ON b.photo = d.photo AND b.household_key = a.household_key AND b.department = d.department_b
 AND b.subcategory = d.subcategory_b AND b.baskets > 0
WHERE d.used AND a.baskets >= getvariable('vaz_min_cestas_a')
