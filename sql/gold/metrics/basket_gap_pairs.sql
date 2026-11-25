-- basket_gap_pairs (A1, G51, G52): bloco "Quem compra A e não leva B". Par dirigido A→B × segment ('todos' e os 4
-- segmentos atuais), nas 26 semanas até vaz_janela_fim. Todas as contas estão em _gap_pair (uma definição só); aqui
-- só a foto atual. rank só existe nos elegíveis. typical_spend_b e potential_value em DECIMAL (G50).
SELECT segment, department_a, subcategory_a, department_b, subcategory_b,
       customers_a, customers_a_with_b, customers_without_b, adoption_b_given_a,
       customers_with_purchase_window, customers_b, adoption_b_overall, lift_customers,
       typical_spend_b, potential_value, condition_ok, excluded_b, season_share_b, seasonal_b, eligible, rank::INTEGER AS rank,
       campaign_rank::INTEGER AS campaign_rank
FROM _gap_pair
WHERE photo = getvariable('vaz_janela_fim')
