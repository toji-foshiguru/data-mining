# Ball Knowledge: Power BI dashboard

Power BI project (PBIP) built on the gold layer of the `footballdatamining` database.

## What is here

| Path | Contents |
|---|---|
| `Ball Knowledge.pbip` | Open this in Power BI Desktop. |
| `Ball Knowledge.SemanticModel/` | Data model: tables, relationships and DAX measures (TMDL text files). |
| `Ball Knowledge.Report/` | Report pages, visuals, theme and page backgrounds. |
| `data/gold_export.zip` | The gold-layer data the report loads (tab-separated files). |
| `export/export_gold_for_powerbi.ps1` | Exports the gold layer from MySQL into `data/gold_export.zip`. |
| `tools/build_report.py` | Regenerates the report pages and backgrounds from one layout definition. |
| `Open Ball Knowledge.cmd`, `Start-BallKnowledge.ps1` | One-click setup and launch on any Windows computer (see below). |

## Open the report on a new computer (for example the presentation laptop)

1. Download the whole repository: `git clone https://github.com/toji-foshiguru/data-mining.git`,
   or on GitHub **Code > Download ZIP** and unzip all of it.
2. In the `powerbi` folder, double-click **`Open Ball Knowledge.cmd`**. It:
   - checks that Power BI Desktop is installed and recent enough (version 2.161 or later), and offers to install it
     from the Microsoft Store if it is missing;
   - unzips `data/gold_export.zip` into `data/gold_export/`;
   - points the report's **DataFolder** setting at that folder on this computer;
   - checks the internet connection used for player photos and club crests;
   - opens `Ball Knowledge.pbip`.
3. The first time on that computer, click **Home > Refresh** in Power BI Desktop and wait about a minute.

Safe to run again at any time (for example after moving the folder). To only run the checks:
`powershell -ExecutionPolicy Bypass -File powerbi\Start-BallKnowledge.ps1 -CheckOnly`

Using the report: hold Ctrl and click the navigation tabs in the header to change page (a plain click works in
reading view and presentation mode). For presenting, collapse the Filters, Visualizations and Data panes with their
`>>` arrows. File > Save as > `.pbix` gives one self-contained file with the data inside, which opens without the
data folder or a refresh.

## Pages

| Page | What it shows |
|---|---|
| Overview | Goals, assists, players and clubs; top scorers and assisters; goals by season, competition and position. |
| Clubs | Win rate (with W-D-L), total wins, average goals per match and total players value; top 10 clubs by points (pick a league to see its top 10); most valuable squads; win rate and goals per match by season; squad profile (size, age, foreign players, internationals; stadium and coach for one club). Only clubs from `gold_dim_club` are shown. |
| Players | Pick **Player 1** and **Player 2** (dropdowns with search) to compare them: profile with photo and club crest, appearances, goals, assists and market value, a head-to-head table (the leader in each stat is tinted), goals + assists per season and market value history. The Season, Position, Nationality and Club slicers narrow both player lists and the stats. |
| Transfers | Total fees, number of transfers, average fee and net spend (pick a club or league); most expensive transfers; biggest zero-fee moves (free transfers, loans and loan returns, by market value); biggest spenders (spent vs received); spending per season; the record signing in the selection. The League and Club slicers select the buying club. |
| Market | Opens on season 2025/26. Average and highest player value, average age and height, total market value; top 10 most valuable players, top 10 in a league (own league picker), nationalities by total value, average value by age; player spotlight (own player picker) with age, height, nationality, FIFA 19 ratings (pace, shooting, passing, dribbling, defending, physical) and the player's full market value history. |

FIFA ratings come from the FIFA 19 game (season 2018/19, table `gold_ml_fifa`). Power BI links each FIFA player to a
Transfermarkt player with the same birth date and at least one shared name part (accents and case ignored), and keeps
only one-to-one matches. Pace, shooting, passing, dribbling, defending and physical are calculated from the detailed
attributes with EA's weighting. Players who were not in FIFA 19 show "-".

Player photos and club crests load from Transfermarkt's image server, so they need an internet
connection. Without one the report still works; only the pictures stay empty.

How the player comparison works: Player 1 is picked from `DimPlayer`. Player 2 is picked from
`Compare Player`, a copy of the player list with no relationships, so the two pickers do not filter
each other. Every "Player 2" measure runs the matching "Player 1" measure with the Player 1 pick
removed and the Player 2 pick applied (`REMOVEFILTERS` + `TREATAS`).

## Refresh the data from the database

On the computer that has the MySQL database, from the repository folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\powerbi\export\export_gold_for_powerbi.ps1
```

It asks for the MySQL password, runs read-only SELECTs on the gold tables and views,
and writes `powerbi/data/gold_export.zip`. Then unzip it as above and Refresh.

The copy currently in `data/` was produced by running the project's own gold SQL
(`gold.sql`, `golden_view.sql`) on the raw Transfermarkt, injury and FIFA CSVs.

## Data model

Star schema: dimensions Season, Competition, League, Club and Player; facts Appearances
(1.9M rows), Club Season, Transfers, Valuations and Injuries; FIFA ratings extend the Player dimension. Every fact links to the
Season dimension, so one Season slicer filters every page. Transfers have two
relationships to Club: buying club (active) and selling club (inactive, used with
`USERELATIONSHIP` in DAX, for example in `Fees Received`). Measures live in the `_Measures`
table, in one display folder per report page.
