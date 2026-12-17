USE footballdatamining;
SET GLOBAL local_infile = 1;

-- appearances.csv -> bronze_tm_appearances
CREATE TABLE IF NOT EXISTS bronze_tm_appearances (
  `appearance_id` TEXT,
  `game_id` TEXT,
  `player_id` TEXT,
  `player_club_id` TEXT,
  `player_current_club_id` TEXT,
  `date` TEXT,
  `player_name` TEXT,
  `competition_id` TEXT,
  `yellow_cards` TEXT,
  `red_cards` TEXT,
  `goals` TEXT,
  `assists` TEXT,
  `minutes_played` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/appearances.csv'
INTO TABLE bronze_tm_appearances
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_appearances;

-- club_games.csv -> bronze_tm_club_games
CREATE TABLE IF NOT EXISTS bronze_tm_club_games (
  `game_id` TEXT,
  `club_id` TEXT,
  `own_goals` TEXT,
  `own_position` TEXT,
  `own_manager_name` TEXT,
  `opponent_id` TEXT,
  `opponent_goals` TEXT,
  `opponent_position` TEXT,
  `opponent_manager_name` TEXT,
  `hosting` TEXT,
  `is_win` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/club_games.csv'
INTO TABLE bronze_tm_club_games
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_club_games;

-- clubs.csv -> bronze_tm_clubs
CREATE TABLE IF NOT EXISTS bronze_tm_clubs (
  `club_id` TEXT,
  `club_code` TEXT,
  `name` TEXT,
  `domestic_competition_id` TEXT,
  `total_market_value` TEXT,
  `squad_size` TEXT,
  `average_age` TEXT,
  `foreigners_number` TEXT,
  `foreigners_percentage` TEXT,
  `national_team_players` TEXT,
  `stadium_name` TEXT,
  `stadium_seats` TEXT,
  `net_transfer_record` TEXT,
  `coach_name` TEXT,
  `last_season` TEXT,
  `filename` TEXT,
  `url` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/clubs.csv'
INTO TABLE bronze_tm_clubs
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_clubs;

-- competitions.csv -> bronze_tm_competitions
CREATE TABLE IF NOT EXISTS bronze_tm_competitions (
  `competition_id` TEXT,
  `competition_code` TEXT,
  `name` TEXT,
  `sub_type` TEXT,
  `type` TEXT,
  `country_id` TEXT,
  `country_name` TEXT,
  `domestic_league_code` TEXT,
  `confederation` TEXT,
  `total_clubs` TEXT,
  `url` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/competitions.csv'
INTO TABLE bronze_tm_competitions
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_competitions;

-- countries.csv -> bronze_tm_countries
CREATE TABLE IF NOT EXISTS bronze_tm_countries (
  `country_id` TEXT,
  `country_name` TEXT,
  `country_code` TEXT,
  `confederation` TEXT,
  `total_clubs` TEXT,
  `total_players` TEXT,
  `average_age` TEXT,
  `url` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/countries.csv'
INTO TABLE bronze_tm_countries
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_countries;

-- game_events.csv -> bronze_tm_game_events
CREATE TABLE IF NOT EXISTS bronze_tm_game_events (
  `game_event_id` TEXT,
  `date` TEXT,
  `game_id` TEXT,
  `minute` TEXT,
  `type` TEXT,
  `club_id` TEXT,
  `club_name` TEXT,
  `player_id` TEXT,
  `description` TEXT,
  `player_in_id` TEXT,
  `player_assist_id` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/game_events.csv'
INTO TABLE bronze_tm_game_events
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_game_events;

-- game_lineups.csv -> bronze_tm_game_lineups
CREATE TABLE IF NOT EXISTS bronze_tm_game_lineups (
  `game_lineups_id` TEXT,
  `date` TEXT,
  `game_id` TEXT,
  `player_id` TEXT,
  `club_id` TEXT,
  `player_name` TEXT,
  `type` TEXT,
  `position` TEXT,
  `number` TEXT,
  `team_captain` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/game_lineups.csv'
INTO TABLE bronze_tm_game_lineups
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_game_lineups;

-- games.csv -> bronze_tm_games
CREATE TABLE IF NOT EXISTS bronze_tm_games (
  `game_id` TEXT,
  `competition_id` TEXT,
  `season` TEXT,
  `round` TEXT,
  `date` TEXT,
  `home_club_id` TEXT,
  `away_club_id` TEXT,
  `home_club_goals` TEXT,
  `away_club_goals` TEXT,
  `home_club_position` TEXT,
  `away_club_position` TEXT,
  `home_club_manager_name` TEXT,
  `away_club_manager_name` TEXT,
  `stadium` TEXT,
  `attendance` TEXT,
  `referee` TEXT,
  `url` TEXT,
  `home_club_formation` TEXT,
  `away_club_formation` TEXT,
  `home_club_name` TEXT,
  `away_club_name` TEXT,
  `aggregate` TEXT,
  `competition_type` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/games.csv'
INTO TABLE bronze_tm_games
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_games;

-- national_teams.csv -> bronze_tm_national_teams
CREATE TABLE IF NOT EXISTS bronze_tm_national_teams (
  `national_team_id` TEXT,
  `name` TEXT,
  `team_code` TEXT,
  `country_id` TEXT,
  `country_name` TEXT,
  `country_code` TEXT,
  `confederation` TEXT,
  `team_image_url` TEXT,
  `squad_size` TEXT,
  `average_age` TEXT,
  `foreigners_number` TEXT,
  `foreigners_percentage` TEXT,
  `total_market_value` TEXT,
  `coach_name` TEXT,
  `fifa_ranking` TEXT,
  `last_season` TEXT,
  `url` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/national_teams.csv'
INTO TABLE bronze_tm_national_teams
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_national_teams;

-- player_valuations.csv -> bronze_tm_player_valuations
CREATE TABLE IF NOT EXISTS bronze_tm_player_valuations (
  `player_id` TEXT,
  `date` TEXT,
  `market_value_in_eur` TEXT,
  `current_club_name` TEXT,
  `current_club_id` TEXT,
  `player_club_domestic_competition_id` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/TransfermarktCSV/player_valuations.csv'
INTO TABLE bronze_tm_player_valuations
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
SELECT COUNT(*) AS total_rows FROM bronze_tm_player_valuations;
