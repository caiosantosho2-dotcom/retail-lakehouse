-- (tabela auxiliar, não gravada) Bloco de vazamento: cliente com compra na janela (pelo menos uma cesta nas 26 semanas
-- até a foto; não é o is_active de 8 semanas, G54) × segmento da linha. Todo cliente tem a linha 'todos'; só na foto
-- atual ele também entra no seu segmento (o segmento atual, G7). Nas fotos históricas não: o segmento atual usa dados
-- posteriores à foto (G53). "Sem segmento" fica só em 'todos'.
-- activity_quartile: quartil do número de cestas na janela, entre todos os clientes com compra na janela da foto
-- (cortes em quantile_cont 0,25, 0,5 e 0,75; quem empata com um corte fica no quartil de baixo). Serve ao ajuste do
-- teste histórico (padronização direta, G53).
WITH c AS (
    SELECT f.photo, b.household_key, count(*) AS baskets
    FROM config_gap_photo f
    JOIN basket b ON b.week_no BETWEEN f.week_start AND f.week_end
    JOIN customer_group g ON g.household_key = b.household_key
    GROUP BY f.photo, b.household_key
),
q AS (SELECT photo, quantile_cont(baskets, [0.25, 0.5, 0.75]) AS cuts FROM c GROUP BY photo),
x AS (
    SELECT c.photo::INTEGER AS photo, c.household_key, c.baskets, g.segment AS customer_segment,
           (1 + (c.baskets > q.cuts[1])::INTEGER + (c.baskets > q.cuts[2])::INTEGER + (c.baskets > q.cuts[3])::INTEGER)::INTEGER
               AS activity_quartile
    FROM c JOIN q ON q.photo = c.photo JOIN customer_group g ON g.household_key = c.household_key
)
SELECT photo, 'todos' AS segment, household_key, baskets, activity_quartile FROM x
UNION ALL
SELECT photo, customer_segment, household_key, baskets, activity_quartile FROM x
WHERE photo = getvariable('vaz_janela_fim') AND customer_segment IN (SELECT segment FROM config_segment)
