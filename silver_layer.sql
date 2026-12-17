
USE FootballDataMining;

-- 1. Verify Silver table row counts
SELECT COUNT(*) AS player_rows
FROM silver_injury_players;

SELECT COUNT(*) AS injury_rows
FROM silver_injuries;

-- 2. Check for duplicate full injury records
SELECT
    COUNT(*) AS total_rows,
    COUNT(DISTINCT CONCAT_WS('|',
        injury_id, anon_player_id, season, injury,
        start_date, end_date, duration_days, games_missed,
        league, pre120, post120, prehighest, posthighest, current
    )) AS unique_rows
FROM silver_injuries;

-- 3. Validate populated injury dates
SELECT
    SUM(
        start_date IS NOT NULL
        AND TRIM(start_date) <> ''
        AND STR_TO_DATE(start_date, '%Y-%m-%d') IS NULL
    ) AS invalid_start_dates,
    SUM(
        end_date IS NOT NULL
        AND TRIM(end_date) <> ''
        AND STR_TO_DATE(end_date, '%Y-%m-%d') IS NULL
    ) AS invalid_end_dates
FROM silver_injuries;

-- 4. Validate numeric injury fields
SELECT
    SUM(
        duration_days IS NOT NULL
        AND TRIM(duration_days) <> ''
        AND TRIM(duration_days) NOT REGEXP '^[0-9]+$'
    ) AS invalid_durations,
    SUM(
        games_missed IS NOT NULL
        AND TRIM(games_missed) <> ''
        AND TRIM(games_missed) NOT REGEXP '^[0-9]+$'
    ) AS invalid_games_missed
FROM silver_injuries;

-- 5. Count missing player attributes
SELECT
    SUM(COALESCE(position, '') = '') AS missing_positions,
    SUM(COALESCE(citizenship, '') = '') AS missing_citizenships,
    SUM(COALESCE(foot, '') = '') AS missing_foot_values
FROM silver_injury_players;

-- 6. Count missing injury end dates
SELECT COUNT(*) AS missing_end_dates
FROM silver_injuries
WHERE end_date IS NULL OR TRIM(end_date) = '';
