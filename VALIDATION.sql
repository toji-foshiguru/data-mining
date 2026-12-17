
USE FootballDataMining;

CREATE TABLE silver_injuries_clean AS
SELECT
    injury_id,
    anon_player_id,
    season,
    injury,
    STR_TO_DATE(NULLIF(TRIM(start_date), ''), '%Y-%m-%d') AS start_date,
    STR_TO_DATE(NULLIF(TRIM(end_date), ''), '%Y-%m-%d') AS end_date,
    CAST(NULLIF(TRIM(duration_days), '') AS SIGNED) AS duration_days,
    CAST(NULLIF(TRIM(games_missed), '') AS SIGNED) AS games_missed,
    league,
    CAST(NULLIF(TRIM(pre120), '') AS UNSIGNED) AS pre120,
    CAST(NULLIF(TRIM(post120), '') AS UNSIGNED) AS post120,
    CAST(NULLIF(TRIM(prehighest), '') AS UNSIGNED) AS prehighest,
    CAST(NULLIF(TRIM(posthighest), '') AS UNSIGNED) AS posthighest,
    CAST(NULLIF(TRIM(`current`), '') AS UNSIGNED) AS `current`
FROM silver_injuries;

DESCRIBE silver_injuries_clean;

SELECT
    COUNT(*) AS injury_rows,
    COUNT(p.anon_player_id) AS matched_injury_rows,
    SUM(p.anon_player_id IS NULL) AS unmatched_injury_rows
FROM silver_injuries_clean i
LEFT JOIN silver_injury_players_clean p
    ON i.anon_player_id = p.anon_player_id;
    
    SELECT
    COUNT(*) AS total_player_rows,
    COUNT(DISTINCT anon_player_id) AS unique_player_ids
FROM silver_injury_players_clean;

SELECT
    COUNT(*) AS total_injuries,
    SUM(start_date IS NULL) AS missing_start_dates,
    SUM(end_date IS NULL) AS missing_end_dates,
    SUM(duration_days IS NULL) AS missing_durations,
    SUM(games_missed IS NULL) AS missing_games_missed,
    SUM(duration_days < 0) AS negative_durations,
    SUM(games_missed < 0) AS negative_games_missed,
    SUM(start_date > end_date) AS invalid_date_ranges
FROM silver_injuries_clean;

SELECT
    COUNT(*) AS total_injuries,
    SUM(start_date IS NULL) AS missing_start_dates,
    SUM(end_date IS NULL) AS missing_end_dates,
    SUM(duration_days IS NULL) AS missing_durations,
    SUM(games_missed IS NULL) AS missing_games_missed,
    SUM(duration_days < 0) AS negative_durations,
    SUM(games_missed < 0) AS negative_games_missed,
    SUM(start_date > end_date) AS invalid_date_ranges
FROM silver_injuries_clean;