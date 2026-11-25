-- (tabela auxiliar, não gravada) Bloco de vazamento, sazonalidade (G56): por foto e subcategoria, a fração do
-- faturamento das semanas season_start a week_end (as 52 semanas que terminam na foto; nada posterior a ela) que cai nas
-- vaz_sazonal_top semanas de maior venda. Uniforme daria cerca de 4 em 52 (7,7%). is_seasonal = fração acima de
-- vaz_sazonal_limite (limite nulo = regra desligada). Uma subcategoria sazonal não entra como B (_gap_pair).
WITH w AS (
    SELECT f.photo, i.department, i.commodity_desc AS subcategory, i.week_no, sum(i.revenue) AS revenue
    FROM config_gap_photo f
    JOIN _item i ON i.week_no BETWEEN f.season_start AND f.week_end
    GROUP BY f.photo, i.department, i.commodity_desc, i.week_no
),
r AS (
    SELECT *, row_number() OVER (PARTITION BY photo, department, subcategory ORDER BY revenue DESC, week_no) AS position
    FROM w
),
s AS (
    SELECT photo, department, subcategory,
           share(sum(revenue) FILTER (WHERE position <= getvariable('vaz_sazonal_top')), sum(revenue))::DOUBLE AS season_share
    FROM r GROUP BY photo, department, subcategory
)
SELECT photo, department, subcategory, season_share,
       coalesce(season_share > getvariable('vaz_sazonal_limite'), false) AS is_seasonal
FROM s
