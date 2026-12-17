
USE FootballDataMining;

-- Bronze table for player information
CREATE TABLE IF NOT EXISTS bronze_injury_players (
    anon_player_id VARCHAR(100),
    position VARCHAR(100),
    height VARCHAR(50),
    citizenship VARCHAR(100),
    foot VARCHAR(50)
);

-- Bronze table for injury records
CREATE TABLE IF NOT EXISTS bronze_injuries (
    injury_id VARCHAR(100),
    anon_player_id VARCHAR(100),
    season VARCHAR(50),
    injury VARCHAR(255),
    start_date VARCHAR(50),
    end_date VARCHAR(50),
    duration_days VARCHAR(50),
    games_missed VARCHAR(50),
    league VARCHAR(100),
    pre120 VARCHAR(50),
    post120 VARCHAR(50),
    prehighest VARCHAR(50),
    posthighest VARCHAR(50),
    current VARCHAR(50)
);

-- Verify imported data
SELECT COUNT(*) AS player_records
FROM bronze_injury_players;

SELECT COUNT(*) AS injury_records
FROM bronze_injuries;

-- Preview the imported data
SELECT * FROM bronze_injury_players LIMIT 10;
SELECT * FROM bronze_injuries LIMIT 10;
