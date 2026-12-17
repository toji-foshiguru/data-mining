USE footballdatamining;

CREATE TABLE bronze_tm_players_full (
  `player_id` TEXT,
  `first_name` TEXT,
  `last_name` TEXT,
  `name` TEXT,
  `last_season` TEXT,
  `current_club_id` TEXT,
  `player_code` TEXT,
  `country_of_birth` TEXT,
  `city_of_birth` TEXT,
  `country_of_citizenship` TEXT,
  `date_of_birth` TEXT,
  `sub_position` TEXT,
  `position` TEXT,
  `foot` TEXT,
  `height_in_cm` TEXT,
  `contract_expiration_date` TEXT,
  `agent_name` TEXT,
  `image_url` TEXT,
  `international_caps` TEXT,
  `international_goals` TEXT,
  `current_national_team_id` TEXT,
  `url` TEXT,
  `current_club_domestic_competition_id` TEXT,
  `current_club_name` TEXT,
  `market_value_in_eur` TEXT,
  `highest_market_value_in_eur` TEXT
);
LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/tm_players.csv.csv'
INTO TABLE bronze_tm_players_full
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;

SELECT COUNT(*) AS total_rows
FROM bronze_tm_players_full;