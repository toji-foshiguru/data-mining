-- MySQL 8.0+ adaptation of 03_gold.sql for the supplied Silver schemas.
-- Continuation build: skips existing tables and keeps the two Gold objects already created.

-- Source index statements are omitted because the indexes already exist.

-- gold_dim_player already exists; preserving it.
CREATE TABLE IF NOT EXISTS gold_dim_club AS SELECT * FROM silver_tm_clubs;
CREATE TABLE IF NOT EXISTS gold_dim_competition AS SELECT * FROM silver_tm_competitions;
CREATE TABLE IF NOT EXISTS gold_dim_country AS SELECT * FROM silver_tm_countries;
CREATE TABLE IF NOT EXISTS gold_dim_national_team AS SELECT * FROM silver_tm_national_teams;

CREATE TABLE IF NOT EXISTS gold_fact_player_match AS
SELECT a.appearance_id, a.player_id, a.game_id, a.appearance_date AS date,
       a.player_club_id, a.competition_id, a.goals, a.assists,
       a.minutes_played, a.yellow_cards, a.red_cards, g.season, g.attendance,
       g.home_club_id, g.away_club_id,
       CASE WHEN a.player_club_id=g.home_club_id THEN g.home_club_goals
            WHEN a.player_club_id=g.away_club_id THEN g.away_club_goals END AS team_goals,
       CASE WHEN a.player_club_id=g.home_club_id THEN g.away_club_goals
            WHEN a.player_club_id=g.away_club_id THEN g.home_club_goals END AS opponent_goals
FROM silver_tm_appearances a
LEFT JOIN silver_tm_games g ON a.game_id=g.game_id
WHERE a.appearance_date IS NOT NULL AND a.minutes_played BETWEEN 0 AND 150;

CREATE TABLE IF NOT EXISTS gold_player_year_performance AS
SELECT player_id, YEAR(date) AS year, COUNT(*) AS appearances,
       SUM(minutes_played) AS minutes, SUM(goals) AS goals, SUM(assists) AS assists,
       SUM(yellow_cards) AS yellow_cards, SUM(red_cards) AS red_cards,
       COUNT(DISTINCT player_club_id) AS clubs_played,
       COUNT(DISTINCT competition_id) AS competitions_played,
       SUM(CASE WHEN team_goals>opponent_goals THEN 1
                WHEN team_goals IS NOT NULL AND opponent_goals IS NOT NULL THEN 0 END) AS wins,
       90.0*SUM(goals)/NULLIF(SUM(minutes_played),0) AS goals_per90,
       90.0*SUM(assists)/NULLIF(SUM(minutes_played),0) AS assists_per90
FROM gold_fact_player_match
GROUP BY player_id, YEAR(date);
CREATE UNIQUE INDEX ix_perf ON gold_player_year_performance(player_id,year);

CREATE TABLE IF NOT EXISTS annual_values AS
SELECT player_id, YEAR(valuation_date) AS year, valuation_date,
       market_value_in_eur AS market_value
FROM (
    SELECT v.*, ROW_NUMBER() OVER (
      PARTITION BY player_id,YEAR(valuation_date)
      ORDER BY valuation_date DESC
    ) AS rn
    FROM silver_tm_player_valuations v
    WHERE valuation_date IS NOT NULL AND market_value_in_eur>0
      AND valuation_date<'2026-01-01'
) ranked WHERE rn=1;
CREATE UNIQUE INDEX ix_annual ON annual_values(player_id,year);

CREATE TABLE IF NOT EXISTS annual_transfers AS
SELECT player_id,YEAR(transfer_date) AS year,COUNT(*) AS transfer_count,
       SUM(CASE WHEN transfer_fee_eur>=0 THEN transfer_fee_eur END) AS reported_transfer_fees
FROM silver_tm_transfers
WHERE transfer_date<'2026-01-01'
GROUP BY player_id,YEAR(transfer_date);
CREATE UNIQUE INDEX ix_transfer ON annual_transfers(player_id,year);

CREATE TABLE IF NOT EXISTS annual_events AS
SELECT player_id,YEAR(event_date) AS year,COUNT(*) AS recorded_events
FROM silver_tm_game_events
WHERE event_date IS NOT NULL AND player_id IS NOT NULL
GROUP BY player_id,YEAR(event_date);
CREATE UNIQUE INDEX ix_events ON annual_events(player_id,year);

CREATE TABLE IF NOT EXISTS annual_lineups AS
SELECT player_id,YEAR(lineup_date) AS year,COUNT(*) AS lineup_records,
       SUM(CASE WHEN LOWER(type)='starting_lineup' THEN 1 ELSE 0 END) AS starting_lineup_records
FROM silver_tm_game_lineups
WHERE lineup_date IS NOT NULL AND player_id IS NOT NULL
GROUP BY player_id,YEAR(lineup_date);
CREATE UNIQUE INDEX ix_lineups ON annual_lineups(player_id,year);

CREATE TABLE IF NOT EXISTS annual_context AS
SELECT player_id,year,player_club_id AS last_played_club_id,
       competition_id AS last_played_competition_id
FROM (
    SELECT player_id,YEAR(date) AS year,player_club_id,competition_id,
           ROW_NUMBER() OVER (PARTITION BY player_id,YEAR(date)
             ORDER BY date DESC,game_id DESC,appearance_id DESC) AS rn
    FROM gold_fact_player_match
) ranked WHERE rn=1;
CREATE UNIQUE INDEX ix_context ON annual_context(player_id,year);

CREATE TABLE IF NOT EXISTS annual_position AS
SELECT player_id,year,position AS last_recorded_position
FROM (
    SELECT player_id,YEAR(lineup_date) AS year,position,
           ROW_NUMBER() OVER (PARTITION BY player_id,YEAR(lineup_date)
             ORDER BY lineup_date DESC,game_id DESC,game_lineups_id DESC) AS rn
    FROM silver_tm_game_lineups
    WHERE lineup_date IS NOT NULL AND position IS NOT NULL
) ranked WHERE rn=1;
CREATE UNIQUE INDEX ix_position ON annual_position(player_id,year);

CREATE TABLE IF NOT EXISTS gold_ml_market_value AS
SELECT v.player_id,v.year,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d') AS prediction_date,
       v.valuation_date,v.market_value,
       DATEDIFF(STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d'),v.valuation_date) AS valuation_age_days,
       TIMESTAMPDIFF(YEAR,p.date_of_birth,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d')) AS age,
       a.appearances,a.minutes,a.goals,a.assists,a.yellow_cards,a.red_cards,
       a.clubs_played,a.competitions_played,a.wins,a.goals_per90,a.assists_per90,
       1.0*a.wins/NULLIF(a.appearances,0) AS win_share_observed,
       ctx.last_played_club_id,ctx.last_played_competition_id,
       pos.last_recorded_position,t.transfer_count,t.reported_transfer_fees,
       e.recorded_events,l.lineup_records,l.starting_lineup_records,
       prev.market_value AS previous_year_value,
       n.valuation_date AS outcome_date,n.market_value AS outcome_value,
       100.0*(n.market_value-v.market_value)/v.market_value AS outcome_change_pct,
       CASE WHEN n.market_value<v.market_value THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN n.market_value<0.9*v.market_value THEN 'decline'
            WHEN n.market_value>1.1*v.market_value THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN v.year<=2021 THEN 'train' WHEN v.year=2022 THEN 'validation' ELSE 'test' END AS split
FROM annual_values v
JOIN annual_values n ON n.player_id=v.player_id AND n.year=v.year+1
LEFT JOIN annual_values prev ON prev.player_id=v.player_id AND prev.year=v.year-1
LEFT JOIN gold_player_year_performance a ON a.player_id=v.player_id AND a.year=v.year
LEFT JOIN gold_dim_player p ON p.player_id=v.player_id
LEFT JOIN annual_transfers t ON t.player_id=v.player_id AND t.year=v.year
LEFT JOIN annual_events e ON e.player_id=v.player_id AND e.year=v.year
LEFT JOIN annual_lineups l ON l.player_id=v.player_id AND l.year=v.year
LEFT JOIN annual_context ctx ON ctx.player_id=v.player_id AND ctx.year=v.year
LEFT JOIN annual_position pos ON pos.player_id=v.player_id AND pos.year=v.year
WHERE v.year BETWEEN 2000 AND 2024;

-- Injury change percentage is derived from pre120/post120 because the supplied
-- silver_injuries_clean table has no change_percentage, current_age, or club ID.
CREATE TABLE IF NOT EXISTS gold_ml_injury AS
SELECT i.injury_id,i.anon_player_id,i.start_date,i.end_date AS prediction_date,
       i.injury,i.league,i.duration_days,i.games_missed,
       NULL AS age_at_injury,i.pre120,i.prehighest,p.position,p.height,p.citizenship,p.foot,
       CASE WHEN LOWER(i.injury) LIKE '%muscle%' OR LOWER(i.injury) LIKE '%hamstring%' THEN 'muscle'
            WHEN LOWER(i.injury) LIKE '%knee%' OR LOWER(i.injury) LIKE '%ligament%' OR LOWER(i.injury) LIKE '%ankle%' THEN 'joint_ligament'
            WHEN LOWER(i.injury) LIKE '%illness%' OR LOWER(i.injury) LIKE '%infection%' THEN 'illness'
            ELSE 'other' END AS injury_category,
       i.post120 AS outcome_value,
       100.0*(i.post120-i.pre120)/NULLIF(i.pre120,0) AS outcome_change_pct,
       CASE WHEN i.post120<i.pre120 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN i.post120<0.9*i.pre120 THEN 'decline'
            WHEN i.post120>1.1*i.pre120 THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN MOD(CRC32(i.anon_player_id),10)<7 THEN 'train'
            WHEN MOD(CRC32(i.anon_player_id),10)<9 THEN 'validation' ELSE 'test' END AS split
FROM silver_injuries_clean i
LEFT JOIN silver_injury_players p ON p.anon_player_id=i.anon_player_id
WHERE i.pre120>0 AND i.post120 IS NOT NULL AND i.duration_days>=0
  AND i.end_date>=i.start_date;

CREATE TABLE IF NOT EXISTS gold_ml_fifa AS
SELECT name,full_name,birth_date,age,height_cm,weight_kgs,positions,nationality,
       preferred_foot,weak_foot AS weak_foot_1_5,skill_moves AS skill_moves_1_5,
       crossing,finishing,heading_accuracy,short_passing,volleys,dribbling,curve,
       freekick_accuracy,long_passing,ball_control,acceleration,sprint_speed,agility,
       reactions,balance,shot_power,jumping,stamina,strength,long_shots,aggression,
       interceptions,positioning,vision,penalties,composure,marking,standing_tackle,
       sliding_tackle,overall_rating AS outcome_rating,
       CASE WHEN overall_rating>=80 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN overall_rating>=80 THEN 'high' WHEN overall_rating>=65 THEN 'medium' ELSE 'low' END AS target_multiclass,
       CASE WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<7 THEN 'train'
            WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<9 THEN 'validation'
            ELSE 'test' END AS split
FROM silver_fifa_players
WHERE overall_rating BETWEEN 0 AND 100;

CREATE OR REPLACE VIEW gold_fact_valuation AS
SELECT player_id,valuation_date AS date,market_value_in_eur,current_club_id,
       player_club_domestic_competition_id
FROM silver_tm_player_valuations
WHERE valuation_date IS NOT NULL AND market_value_in_eur>0;

CREATE OR REPLACE VIEW gold_fact_transfer AS
SELECT player_id,transfer_date,from_club_id,to_club_id,
       transfer_fee_eur AS transfer_fee,market_value_in_eur
FROM silver_tm_transfers WHERE transfer_date IS NOT NULL;

CREATE OR REPLACE VIEW gold_fact_event AS
SELECT game_event_id,game_id,player_id,club_id,event_date AS date,minute,type,
       description,player_in_id,player_assist_id
FROM silver_tm_game_events;

CREATE OR REPLACE VIEW gold_fact_lineup AS
SELECT game_lineups_id,game_id,player_id,club_id,lineup_date AS date,type,
       position,shirt_number AS number,team_captain
FROM silver_tm_game_lineups;

CREATE OR REPLACE VIEW gold_fact_club_game AS
SELECT game_id,club_id,opponent_id,own_goals,opponent_goals,hosting,is_win
FROM silver_tm_club_games;

-- gold_dim_date already exists; preserving it.








-- Continue after the annual tables that already completed. Do not rerun the earlier build script.
-- Position is left NULL in the market-value ML data because scanning all lineup history timed out.

CREATE TABLE IF NOT EXISTS gold_ml_market_value AS
SELECT v.player_id,v.year,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d') AS prediction_date,
       v.valuation_date,v.market_value,
       DATEDIFF(STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d'),v.valuation_date) AS valuation_age_days,
       TIMESTAMPDIFF(YEAR,p.date_of_birth,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d')) AS age,
       a.appearances,a.minutes,a.goals,a.assists,a.yellow_cards,a.red_cards,
       a.clubs_played,a.competitions_played,a.wins,a.goals_per90,a.assists_per90,
       1.0*a.wins/NULLIF(a.appearances,0) AS win_share_observed,
       ctx.last_played_club_id,ctx.last_played_competition_id,
       CAST(NULL AS CHAR(100)) AS last_recorded_position,t.transfer_count,t.reported_transfer_fees,
       e.recorded_events,l.lineup_records,l.starting_lineup_records,
       prev.market_value AS previous_year_value,
       n.valuation_date AS outcome_date,n.market_value AS outcome_value,
       100.0*(n.market_value-v.market_value)/v.market_value AS outcome_change_pct,
       CASE WHEN n.market_value<v.market_value THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN n.market_value<0.9*v.market_value THEN 'decline'
            WHEN n.market_value>1.1*v.market_value THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN v.year<=2021 THEN 'train' WHEN v.year=2022 THEN 'validation' ELSE 'test' END AS split
FROM annual_values v
JOIN annual_values n ON n.player_id=v.player_id AND n.year=v.year+1
LEFT JOIN annual_values prev ON prev.player_id=v.player_id AND prev.year=v.year-1
LEFT JOIN gold_player_year_performance a ON a.player_id=v.player_id AND a.year=v.year
LEFT JOIN gold_dim_player p ON p.player_id=v.player_id
LEFT JOIN annual_transfers t ON t.player_id=v.player_id AND t.year=v.year
LEFT JOIN annual_events e ON e.player_id=v.player_id AND e.year=v.year
LEFT JOIN annual_lineups l ON l.player_id=v.player_id AND l.year=v.year
LEFT JOIN annual_context ctx ON ctx.player_id=v.player_id AND ctx.year=v.year
WHERE v.year BETWEEN 2000 AND 2024;

-- Injury change percentage is derived from pre120/post120 because the supplied
-- silver_injuries_clean table has no change_percentage, current_age, or club ID.
CREATE TABLE IF NOT EXISTS gold_ml_injury AS
SELECT i.injury_id,i.anon_player_id,i.start_date,i.end_date AS prediction_date,
       i.injury,i.league,i.duration_days,i.games_missed,
       NULL AS age_at_injury,i.pre120,i.prehighest,p.position,p.height,p.citizenship,p.foot,
       CASE WHEN LOWER(i.injury) LIKE '%muscle%' OR LOWER(i.injury) LIKE '%hamstring%' THEN 'muscle'
            WHEN LOWER(i.injury) LIKE '%knee%' OR LOWER(i.injury) LIKE '%ligament%' OR LOWER(i.injury) LIKE '%ankle%' THEN 'joint_ligament'
            WHEN LOWER(i.injury) LIKE '%illness%' OR LOWER(i.injury) LIKE '%infection%' THEN 'illness'
            ELSE 'other' END AS injury_category,
       i.post120 AS outcome_value,
       100.0*(i.post120-i.pre120)/NULLIF(i.pre120,0) AS outcome_change_pct,
       CASE WHEN i.post120<i.pre120 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN i.post120<0.9*i.pre120 THEN 'decline'
            WHEN i.post120>1.1*i.pre120 THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN MOD(CRC32(i.anon_player_id),10)<7 THEN 'train'
            WHEN MOD(CRC32(i.anon_player_id),10)<9 THEN 'validation' ELSE 'test' END AS split
FROM silver_injuries_clean i
LEFT JOIN silver_injury_players p ON p.anon_player_id=i.anon_player_id
WHERE i.pre120>0 AND i.post120 IS NOT NULL AND i.duration_days>=0
  AND i.end_date>=i.start_date;

CREATE TABLE IF NOT EXISTS gold_ml_fifa AS
SELECT name,full_name,birth_date,age,height_cm,weight_kgs,positions,nationality,
       preferred_foot,weak_foot AS weak_foot_1_5,skill_moves AS skill_moves_1_5,
       crossing,finishing,heading_accuracy,short_passing,volleys,dribbling,curve,
       freekick_accuracy,long_passing,ball_control,acceleration,sprint_speed,agility,
       reactions,balance,shot_power,jumping,stamina,strength,long_shots,aggression,
       interceptions,positioning,vision,penalties,composure,marking,standing_tackle,
       sliding_tackle,overall_rating AS outcome_rating,
       CASE WHEN overall_rating>=80 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN overall_rating>=80 THEN 'high' WHEN overall_rating>=65 THEN 'medium' ELSE 'low' END AS target_multiclass,
       CASE WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<7 THEN 'train'
            WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<9 THEN 'validation'
            ELSE 'test' END AS split
FROM silver_fifa_players
WHERE overall_rating BETWEEN 0 AND 100;

CREATE OR REPLACE VIEW gold_fact_valuation AS
SELECT player_id,valuation_date AS date,market_value_in_eur,current_club_id,
       player_club_domestic_competition_id
FROM silver_tm_player_valuations
WHERE valuation_date IS NOT NULL AND market_value_in_eur>0;

CREATE OR REPLACE VIEW gold_fact_transfer AS
SELECT player_id,transfer_date,from_club_id,to_club_id,
       transfer_fee_eur AS transfer_fee,market_value_in_eur
FROM silver_tm_transfers WHERE transfer_date IS NOT NULL;

CREATE OR REPLACE VIEW gold_fact_event AS
SELECT game_event_id,game_id,player_id,club_id,event_date AS date,minute,type,
       description,player_in_id,player_assist_id
FROM silver_tm_game_events;

CREATE OR REPLACE VIEW gold_fact_lineup AS
SELECT game_lineups_id,game_id,player_id,club_id,lineup_date AS date,type,
       position,shirt_number AS number,team_captain
FROM silver_tm_game_lineups;

CREATE OR REPLACE VIEW gold_fact_club_game AS
SELECT game_id,club_id,opponent_id,own_goals,opponent_goals,hosting,is_win
FROM silver_tm_club_games;



-- Continue after the annual tables that already completed. Do not rerun the earlier build script.
-- Position is left NULL in the market-value ML data because scanning all lineup history timed out.

CREATE TABLE IF NOT EXISTS gold_ml_market_value AS
SELECT v.player_id,v.year,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d') AS prediction_date,
       v.valuation_date,v.market_value,
       DATEDIFF(STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d'),v.valuation_date) AS valuation_age_days,
       TIMESTAMPDIFF(YEAR,p.date_of_birth,STR_TO_DATE(CONCAT(v.year,'-12-31'),'%Y-%m-%d')) AS age,
       a.appearances,a.minutes,a.goals,a.assists,a.yellow_cards,a.red_cards,
       a.clubs_played,a.competitions_played,a.wins,a.goals_per90,a.assists_per90,
       1.0*a.wins/NULLIF(a.appearances,0) AS win_share_observed,
       ctx.last_played_club_id,ctx.last_played_competition_id,
       CAST(NULL AS CHAR(100)) AS last_recorded_position,t.transfer_count,t.reported_transfer_fees,
       e.recorded_events,l.lineup_records,l.starting_lineup_records,
       prev.market_value AS previous_year_value,
       n.valuation_date AS outcome_date,n.market_value AS outcome_value,
       100.0*(CAST(n.market_value AS DECIMAL(30,2))-CAST(v.market_value AS DECIMAL(30,2)))
         /v.market_value AS outcome_change_pct,
       CASE WHEN n.market_value<v.market_value THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN n.market_value<0.9*v.market_value THEN 'decline'
            WHEN n.market_value>1.1*v.market_value THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN v.year<=2021 THEN 'train' WHEN v.year=2022 THEN 'validation' ELSE 'test' END AS split
FROM annual_values v
JOIN annual_values n ON n.player_id=v.player_id AND n.year=v.year+1
LEFT JOIN annual_values prev ON prev.player_id=v.player_id AND prev.year=v.year-1
LEFT JOIN gold_player_year_performance a ON a.player_id=v.player_id AND a.year=v.year
LEFT JOIN gold_dim_player p ON p.player_id=v.player_id
LEFT JOIN annual_transfers t ON t.player_id=v.player_id AND t.year=v.year
LEFT JOIN annual_events e ON e.player_id=v.player_id AND e.year=v.year
LEFT JOIN annual_lineups l ON l.player_id=v.player_id AND l.year=v.year
LEFT JOIN annual_context ctx ON ctx.player_id=v.player_id AND ctx.year=v.year
WHERE v.year BETWEEN 2000 AND 2024;

-- Injury change percentage is derived from pre120/post120 because the supplied
-- silver_injuries_clean table has no change_percentage, current_age, or club ID.
CREATE TABLE IF NOT EXISTS gold_ml_injury AS
SELECT i.injury_id,i.anon_player_id,i.start_date,i.end_date AS prediction_date,
       i.injury,i.league,i.duration_days,i.games_missed,
       NULL AS age_at_injury,i.pre120,i.prehighest,p.position,p.height,p.citizenship,p.foot,
       CASE WHEN LOWER(i.injury) LIKE '%muscle%' OR LOWER(i.injury) LIKE '%hamstring%' THEN 'muscle'
            WHEN LOWER(i.injury) LIKE '%knee%' OR LOWER(i.injury) LIKE '%ligament%' OR LOWER(i.injury) LIKE '%ankle%' THEN 'joint_ligament'
            WHEN LOWER(i.injury) LIKE '%illness%' OR LOWER(i.injury) LIKE '%infection%' THEN 'illness'
            ELSE 'other' END AS injury_category,
       i.post120 AS outcome_value,
       100.0*(CAST(i.post120 AS DECIMAL(30,2))-CAST(i.pre120 AS DECIMAL(30,2)))
         /NULLIF(i.pre120,0) AS outcome_change_pct,
       CASE WHEN i.post120<i.pre120 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN i.post120<0.9*i.pre120 THEN 'decline'
            WHEN i.post120>1.1*i.pre120 THEN 'increase' ELSE 'stable' END AS target_multiclass,
       CASE WHEN MOD(CRC32(i.anon_player_id),10)<7 THEN 'train'
            WHEN MOD(CRC32(i.anon_player_id),10)<9 THEN 'validation' ELSE 'test' END AS split
FROM silver_injuries_clean i
LEFT JOIN silver_injury_players p ON p.anon_player_id=i.anon_player_id
WHERE i.pre120>0 AND i.post120 IS NOT NULL AND i.duration_days>=0
  AND i.end_date>=i.start_date;

CREATE TABLE IF NOT EXISTS gold_ml_fifa AS
SELECT name,full_name,birth_date,age,height_cm,weight_kgs,positions,nationality,
       preferred_foot,weak_foot AS weak_foot_1_5,skill_moves AS skill_moves_1_5,
       crossing,finishing,heading_accuracy,short_passing,volleys,dribbling,curve,
       freekick_accuracy,long_passing,ball_control,acceleration,sprint_speed,agility,
       reactions,balance,shot_power,jumping,stamina,strength,long_shots,aggression,
       interceptions,positioning,vision,penalties,composure,marking,standing_tackle,
       sliding_tackle,overall_rating AS outcome_rating,
       CASE WHEN overall_rating>=80 THEN 1 ELSE 0 END AS target_binary,
       CASE WHEN overall_rating>=80 THEN 'high' WHEN overall_rating>=65 THEN 'medium' ELSE 'low' END AS target_multiclass,
       CASE WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<7 THEN 'train'
            WHEN MOD(CRC32(CONCAT(LOWER(TRIM(COALESCE(full_name,name,''))),'|',COALESCE(birth_date,''))),10)<9 THEN 'validation'
            ELSE 'test' END AS split
FROM silver_fifa_players
WHERE overall_rating BETWEEN 0 AND 100;

CREATE OR REPLACE VIEW gold_fact_valuation AS
SELECT player_id,valuation_date AS date,market_value_in_eur,current_club_id,
       player_club_domestic_competition_id
FROM silver_tm_player_valuations
WHERE valuation_date IS NOT NULL AND market_value_in_eur>0;

CREATE OR REPLACE VIEW gold_fact_transfer AS
SELECT player_id,transfer_date,from_club_id,to_club_id,
       transfer_fee_eur AS transfer_fee,market_value_in_eur
FROM silver_tm_transfers WHERE transfer_date IS NOT NULL;

CREATE OR REPLACE VIEW gold_fact_event AS
SELECT game_event_id,game_id,player_id,club_id,event_date AS date,minute,type,
       description,player_in_id,player_assist_id
FROM silver_tm_game_events;

CREATE OR REPLACE VIEW gold_fact_lineup AS
SELECT game_lineups_id,game_id,player_id,club_id,lineup_date AS date,type,
       position,shirt_number AS number,team_captain
FROM silver_tm_game_lineups;

CREATE OR REPLACE VIEW gold_fact_club_game AS
SELECT game_id,club_id,opponent_id,own_goals,opponent_goals,hosting,is_win
FROM silver_tm_club_games;




SELECT 'gold_ml_market_value' AS table_name, COUNT(*) AS row_count FROM gold_ml_market_value
UNION ALL
SELECT 'gold_ml_injury', COUNT(*) FROM gold_ml_injury
UNION ALL
SELECT 'gold_ml_fifa', COUNT(*) FROM gold_ml_fifa;

SHOW FULL TABLES LIKE 'gold%';