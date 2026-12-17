USE footballdatamining;
SET GLOBAL local_infile = 1;

CREATE TABLE bronze_fifa_players_complete LIKE fifa_players;

LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/fifa_players.csv'
INTO TABLE bronze_fifa_players_complete
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES;

SELECT COUNT(*) AS total_rows
FROM bronze_fifa_players_complete;

LOAD DATA LOCAL INFILE 'C:/Users/moaed/Downloads/fifa_players.csv'
INTO TABLE bronze_fifa_players_complete
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' ENCLOSED BY '"'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES;

SELECT COUNT(*) AS total_rows
FROM bronze_fifa_players_complete;