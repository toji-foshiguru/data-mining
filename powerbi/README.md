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

## Open the report on a new computer

1. Install Power BI Desktop (free, Microsoft Store).
2. Unzip `data/gold_export.zip` into `data/gold_export/`.
3. Open `Ball Knowledge.pbip`.
4. If the project folder is not at `E:\Documents\GitHub\data-mining\powerbi`, go to
   Home > Transform data > Edit parameters and set **DataFolder** to your `data\gold_export` folder.
5. Home > Refresh (about one minute).

In Power BI Desktop, hold Ctrl and click a navigation tab to change page.

For presenting, File > Save as > `.pbix` gives one self-contained file with the data inside:
it opens on any computer with Power BI Desktop, without the data folder or a refresh.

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
(1.9M rows), Club Season, Transfers, Valuations and Injuries. Every fact links to the
Season dimension, so one Season slicer filters every page. Transfers have two
relationships to Club: buying club (active) and selling club (inactive, used with
`USERELATIONSHIP` in DAX). Measures live in the `_Measures` table, in one display
folder per report page.
