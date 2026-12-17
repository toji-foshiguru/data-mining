USE footballdatamining;

CREATE OR REPLACE VIEW gold_club_season_performance AS
SELECT
    cg.club_id,
    c.name AS club_name,
    g.competition_id,
    g.season,
    COUNT(*) AS games_played,
    SUM(CASE WHEN cg.own_goals > cg.opponent_goals THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN cg.own_goals = cg.opponent_goals THEN 1 ELSE 0 END) AS draws,
    SUM(CASE WHEN cg.own_goals < cg.opponent_goals THEN 1 ELSE 0 END) AS losses,
    SUM(cg.own_goals) AS goals_scored,
    SUM(cg.opponent_goals) AS goals_conceded,
    SUM(
        CASE
            WHEN cg.own_goals > cg.opponent_goals THEN 3
            WHEN cg.own_goals = cg.opponent_goals THEN 1
            ELSE 0
        END
    ) AS points
FROM silver_tm_club_games cg
JOIN silver_tm_games g
    ON g.game_id = cg.game_id
LEFT JOIN silver_tm_clubs c
    ON c.club_id = cg.club_id
GROUP BY
    cg.club_id,
    c.name,
    g.competition_id,
    g.season;
    
    SELECT *
FROM gold_club_season_performance
ORDER BY season DESC, points DESC
LIMIT 20;

SELECT *
FROM gold_club_season_performance
WHERE games_played <> wins + draws + losses
   OR points <> wins * 3 + draws;
   
   SHOW COLUMNS FROM gold_fifa_tm_player_summary;
   
   
   CREATE OR REPLACE VIEW gold_player_performance_rates AS
SELECT
    tm_player_id,
    transfermarkt_name,
    fifa_full_name,
    fifa_positions,
    overall_rating,
    potential,
    total_appearances,
    goals,
    assists,
    minutes_played,
    recorded_transfers,
    latest_tm_market_value_eur,
    CASE
        WHEN minutes_played > 0
        THEN ROUND(goals * 90.0 / minutes_played, 3)
        ELSE NULL
    END AS goals_per_90,
    CASE
        WHEN minutes_played > 0
        THEN ROUND(assists * 90.0 / minutes_played, 3)
        ELSE NULL
    END AS assists_per_90
FROM gold_fifa_tm_player_summary;

SELECT *
FROM gold_player_performance_rates
WHERE minutes_played >= 900
ORDER BY goals_per_90 DESC
LIMIT 20;


SELECT
    transfermarkt_name,
    fifa_positions,
    assists,
    minutes_played,
    assists_per_90
FROM gold_player_performance_rates
WHERE minutes_played >= 3000
ORDER BY assists_per_90 DESC
LIMIT 20;

SELECT
    transfermarkt_name,
    fifa_positions,
    goals,
    assists,
    minutes_played,
    ROUND((COALESCE(goals, 0) + COALESCE(assists, 0)) * 90.0
          / minutes_played, 3) AS goal_contributions_per_90
FROM gold_player_performance_rates
WHERE minutes_played >= 3000
ORDER BY goal_contributions_per_90 DESC
LIMIT 20;

SELECT
    CONCAT(potential_bucket * 10, '-', potential_bucket * 10 + 9) AS potential_band,
    COUNT(*) AS players,
    ROUND(AVG(goals_per_90), 3) AS avg_goals_per_90,
    ROUND(AVG(assists_per_90), 3) AS avg_assists_per_90,
    ROUND(AVG(COALESCE(goals_per_90, 0) + COALESCE(assists_per_90, 0)), 3)
        AS avg_contributions_per_90
FROM (
    SELECT
        FLOOR(potential / 10) AS potential_bucket,
        goals_per_90,
        assists_per_90
    FROM gold_player_performance_rates
    WHERE potential IS NOT NULL
      AND minutes_played >= 3000
) AS player_bands
GROUP BY potential_bucket
ORDER BY potential_bucket;


SELECT
    tm_player_id,
    transfermarkt_name,
    recorded_transfers,
    recorded_transfer_fees_eur,
    latest_tm_market_value_eur
FROM gold_fifa_tm_player_summary
WHERE recorded_transfers > 0
  AND recorded_transfer_fees_eur IS NOT NULL
ORDER BY recorded_transfer_fees_eur DESC
LIMIT 20;

SELECT
    tm_player_id,
    transfermarkt_name,
    recorded_transfers,
    recorded_transfer_fees_eur,
    ROUND(recorded_transfer_fees_eur / NULLIF(recorded_transfers, 0), 0)
        AS avg_fee_per_recorded_transfer
FROM gold_fifa_tm_player_summary
WHERE recorded_transfers > 0
  AND recorded_transfer_fees_eur IS NOT NULL
ORDER BY avg_fee_per_recorded_transfer DESC
LIMIT 20;