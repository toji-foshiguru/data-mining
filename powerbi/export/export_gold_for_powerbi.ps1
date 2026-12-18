<#
.SYNOPSIS
  Ball Knowledge: exports the gold layer of the footballdatamining MySQL
  database into one zip file that the Power BI report loads.

.DESCRIPTION
  Run this on the computer that holds the MySQL database. It asks for the
  MySQL password, runs one SELECT per gold table/view, writes each result
  as a tab-separated file (UTF-8, LF line endings, with a header row) and
  packs them into:

      powerbi\data\gold_export.zip

  Nothing in the database is changed: every statement is a SELECT.

.EXAMPLE
  From the repository folder, in PowerShell:

      powershell -ExecutionPolicy Bypass -File .\powerbi\export\export_gold_for_powerbi.ps1

  Different user / port / mysql.exe location:

      powershell -ExecutionPolicy Bypass -File .\powerbi\export\export_gold_for_powerbi.ps1 -User myuser -Port 3307
      powershell -ExecutionPolicy Bypass -File .\powerbi\export\export_gold_for_powerbi.ps1 -MySqlExe "D:\MySQL\bin\mysql.exe"
#>
param(
    [string]$Database = 'footballdatamining',
    [string]$User = 'root',
    [string]$Server = 'localhost',
    [int]$Port = 3306,
    [string]$MySqlExe = '',
    [string]$OutputZip = ''
)

$ErrorActionPreference = 'Stop'

# Copies mysql's output to the file byte for byte, dropping carriage returns
# (byte 13). mysql on Windows ends lines with CR LF, and values imported from
# Windows CSV files can end in a stray CR; both would split rows in Power BI.
# Byte 13 never occurs inside a multi-byte UTF-8 character, so text is safe.
Add-Type -TypeDefinition @'
public static class BkStreamTools {
    public static void CopyWithoutCR(System.IO.Stream input, System.IO.Stream output) {
        byte[] buf = new byte[1 << 16];
        byte[] outBuf = new byte[1 << 16];
        int n;
        while ((n = input.Read(buf, 0, buf.Length)) > 0) {
            int m = 0;
            for (int i = 0; i < n; i++) { if (buf[i] != 13) { outBuf[m++] = buf[i]; } }
            output.Write(outBuf, 0, m);
        }
    }
}
'@

# ---------------------------------------------------------------------------
# What gets exported. Each entry: file name -> SELECT statement.
# Optional entries may fail (for example a table that does not exist) without
# stopping the export.
# ---------------------------------------------------------------------------
$exports = @(
    @{ Name = 'dim_player'; Optional = $false; Sql = @'
SELECT player_id, name, first_name, last_name, position, sub_position, foot,
       height_in_cm, date_of_birth, country_of_citizenship, country_of_birth,
       current_club_id, current_club_name, current_club_domestic_competition_id,
       last_season, market_value_in_eur, highest_market_value_in_eur,
       contract_expiration_date, international_caps, international_goals, image_url
FROM gold_dim_player
'@ },
    @{ Name = 'dim_club'; Optional = $false; Sql = @'
SELECT club_id, club_code, name, domestic_competition_id, total_market_value,
       squad_size, average_age, foreigners_number, foreigners_percentage,
       national_team_players, stadium_name, stadium_seats, net_transfer_record,
       coach_name, last_season
FROM gold_dim_club
'@ },
    @{ Name = 'dim_competition'; Optional = $false; Sql = @'
SELECT competition_id, competition_code, name, sub_type, type, country_id,
       country_name, domestic_league_code, confederation, total_clubs
FROM gold_dim_competition
'@ },
    @{ Name = 'fact_player_match'; Optional = $false; Sql = @'
SELECT player_id, game_id, `date`, player_club_id, competition_id, season,
       goals, assists, minutes_played, yellow_cards, red_cards,
       team_goals, opponent_goals
FROM gold_fact_player_match
'@ },
    @{ Name = 'fact_club_season'; Optional = $false; Sql = @'
SELECT club_id, club_name, competition_id, season, games_played, wins, draws,
       losses, goals_scored, goals_conceded, points
FROM gold_club_season_performance
'@ },
    @{ Name = 'fact_transfer'; Optional = $false; Sql = @'
SELECT player_id, transfer_date, from_club_id, to_club_id, transfer_fee,
       market_value_in_eur
FROM gold_fact_transfer
'@ },
    @{ Name = 'fact_valuation'; Optional = $false; Sql = @'
SELECT player_id, `date`, market_value_in_eur, current_club_id,
       player_club_domestic_competition_id
FROM gold_fact_valuation
'@ },
    @{ Name = 'fact_injury'; Optional = $false; Sql = @'
SELECT injury_id, anon_player_id, start_date, prediction_date AS end_date,
       injury, injury_category, league, duration_days, games_missed,
       pre120, outcome_value AS post120, prehighest, outcome_change_pct,
       position, height, citizenship, foot
FROM gold_ml_injury
'@ },
    # FIFA 19 player attributes (Market page). Power BI links them to Transfermarkt players by birth date and name.
    @{ Name = 'ml_fifa'; Optional = $true; Sql = @'
SELECT name, full_name, birth_date, height_cm, weight_kgs, positions, nationality, preferred_foot,
       weak_foot_1_5, skill_moves_1_5, crossing, finishing, heading_accuracy, short_passing, volleys, dribbling,
       curve, freekick_accuracy, long_passing, ball_control, acceleration, sprint_speed, agility, reactions,
       balance, shot_power, jumping, stamina, strength, long_shots, aggression, interceptions, positioning,
       vision, penalties, composure, marking, standing_tackle, sliding_tackle, outcome_rating
FROM gold_ml_fifa
'@ },
    @{ Name = 'fifa_tm_player_summary'; Optional = $true; Sql = @'
SELECT * FROM gold_fifa_tm_player_summary
'@ },
    # Club names for transfers to/from clubs outside gold_dim_club.
    @{ Name = 'silver_transfers'; Optional = $true; Sql = @'
SELECT * FROM silver_tm_transfers WHERE transfer_date IS NOT NULL
'@ },
    # Documentation of the database itself (small).
    @{ Name = 'meta_tables'; Optional = $true; Sql = @'
SELECT TABLE_NAME, TABLE_TYPE, TABLE_ROWS
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME
'@ },
    @{ Name = 'meta_columns'; Optional = $true; Sql = @'
SELECT TABLE_NAME, ORDINAL_POSITION, COLUMN_NAME, DATA_TYPE
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME, ORDINAL_POSITION
'@ },
    @{ Name = 'meta_view_definitions'; Optional = $true; Sql = @'
SELECT TABLE_NAME, VIEW_DEFINITION
FROM information_schema.VIEWS
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME
'@ }
)

# ---------------------------------------------------------------------------
# 1. Find mysql.exe
# ---------------------------------------------------------------------------
function Find-MySqlClient {
    $onPath = Get-Command mysql.exe -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }

    $roots = @("$env:ProgramFiles\MySQL", "${env:ProgramFiles(x86)}\MySQL",
               "$env:ProgramFiles\MariaDB*", 'C:\xampp\mysql\bin', 'C:\wamp64\bin\mysql')
    $found = foreach ($r in $roots) {
        if (Test-Path $r) {
            Get-ChildItem -Path $r -Recurse -Filter mysql.exe -ErrorAction SilentlyContinue
        }
    }
    # Prefer the server's own client over the one bundled with Workbench.
    $best = $found | Sort-Object @{ Expression = { $_.FullName -notmatch 'Server' } }, FullName |
            Select-Object -First 1
    if ($best) { return $best.FullName }
    return $null
}

if (-not $MySqlExe) { $MySqlExe = Find-MySqlClient }
if (-not $MySqlExe -or -not (Test-Path $MySqlExe)) {
    Write-Host 'Could not find mysql.exe.' -ForegroundColor Red
    Write-Host 'Run again with its location, for example:'
    Write-Host '  -MySqlExe "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe"'
    exit 1
}
Write-Host "Using MySQL client: $MySqlExe"

# ---------------------------------------------------------------------------
# 2. Paths
# ---------------------------------------------------------------------------
$repoPowerBi = Split-Path -Parent $PSScriptRoot           # ...\powerbi
if (-not $OutputZip) { $OutputZip = Join-Path $repoPowerBi 'data\gold_export.zip' }
$outDir = Split-Path -Parent $OutputZip
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }

$stage = Join-Path $env:TEMP ('ball_knowledge_export_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
$cfg = Join-Path $env:TEMP ('bk_mysql_' + [guid]::NewGuid().ToString('N') + '.cnf')

# ---------------------------------------------------------------------------
# 3. Credentials go into a temporary option file (deleted at the end), so the
#    password never appears on a command line.
# ---------------------------------------------------------------------------
if ($env:BK_MYSQL_PASSWORD) {
    # Optional, for unattended runs: set BK_MYSQL_PASSWORD before starting.
    $plain = $env:BK_MYSQL_PASSWORD
} else {
    $secure = Read-Host "MySQL password for user '$User'" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Format-OptionValue([string]$v) {
    '"' + ($v -replace '\\', '\\' -replace '"', '\"') + '"'
}
$cfgText = "[client]`r`n" +
           "user=$(Format-OptionValue $User)`r`n" +
           "password=$(Format-OptionValue $plain)`r`n" +
           "host=$(Format-OptionValue $Server)`r`n" +
           "port=$Port`r`n" +
           "default-character-set=utf8mb4`r`n"
[IO.File]::WriteAllText($cfg, $cfgText, (New-Object Text.UTF8Encoding($false)))
$plain = $null

# ---------------------------------------------------------------------------
# 4. Run one query, streaming mysql's output bytes straight to a file.
#    --batch: tab-separated with a header row, NULL written as NULL,
#             tabs/newlines inside values escaped as \t and \n.
#    --quick: stream rows instead of buffering 1.8M rows in memory.
# ---------------------------------------------------------------------------
function Invoke-MySqlToFile([string]$Sql, [string]$OutFile) {
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $MySqlExe
    $psi.Arguments = "--defaults-extra-file=`"$cfg`" --batch --quick --database=$Database"
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true

    $p = [Diagnostics.Process]::Start($psi)
    $errTask = $p.StandardError.ReadToEndAsync()
    $p.StandardInput.WriteLine($Sql.Trim() + ';')
    $p.StandardInput.Close()
    $fs = [IO.File]::Create($OutFile)
    try { [BkStreamTools]::CopyWithoutCR($p.StandardOutput.BaseStream, $fs) } finally { $fs.Dispose() }
    $p.WaitForExit()
    return [pscustomobject]@{ ExitCode = $p.ExitCode; Error = $errTask.Result.Trim() }
}

function Measure-Lines([string]$Path) {
    $count = 0
    $reader = New-Object IO.StreamReader($Path)
    try { while ($null -ne $reader.ReadLine()) { $count++ } } finally { $reader.Dispose() }
    return $count
}

# ---------------------------------------------------------------------------
# 5. Export
# ---------------------------------------------------------------------------
$results = @()
$failedRequired = $false
try {
    # Connection check first, so a wrong password fails fast and clearly.
    $probe = Join-Path $stage 'connection_check.txt'
    $r = Invoke-MySqlToFile 'SELECT VERSION() AS mysql_version, DATABASE() AS db, NOW() AS exported_at' $probe
    if ($r.ExitCode -ne 0) {
        Write-Host "Could not connect to MySQL: $($r.Error)" -ForegroundColor Red
        exit 1
    }
    Write-Host ("Connected. " + ((Get-Content $probe)[1] -replace "`t", ' | '))

    foreach ($e in $exports) {
        $file = Join-Path $stage ($e.Name + '.tsv')
        Write-Host ("Exporting {0,-24}" -f $e.Name) -NoNewline
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $r = Invoke-MySqlToFile $e.Sql $file
        $sw.Stop()
        if ($r.ExitCode -ne 0) {
            Remove-Item $file -ErrorAction SilentlyContinue
            $status = if ($e.Optional) { 'skipped' } else { 'FAILED' }
            if (-not $e.Optional) { $failedRequired = $true }
            Write-Host " $status : $($r.Error)" -ForegroundColor $(if ($e.Optional) { 'Yellow' } else { 'Red' })
            $results += [pscustomobject]@{ File = $e.Name; Status = $status; Rows = ''; MB = ''; Seconds = [int]$sw.Elapsed.TotalSeconds }
            continue
        }
        $rows = [Math]::Max((Measure-Lines $file) - 1, 0)
        $mb = [Math]::Round((Get-Item $file).Length / 1MB, 1)
        Write-Host (" {0,10:N0} rows  {1,7} MB  {2,4}s" -f $rows, $mb, [int]$sw.Elapsed.TotalSeconds) -ForegroundColor Green
        $results += [pscustomobject]@{ File = $e.Name; Status = 'ok'; Rows = $rows; MB = $mb; Seconds = [int]$sw.Elapsed.TotalSeconds }
    }

    # Manifest, so the receiving side can check that nothing was cut short.
    $manifest = Join-Path $stage 'export_manifest.tsv'
    $lines = @("file`tstatus`trows`tmb") + ($results | ForEach-Object { "$($_.File)`t$($_.Status)`t$($_.Rows)`t$($_.MB)" })
    [IO.File]::WriteAllLines($manifest, $lines, (New-Object Text.UTF8Encoding($false)))

    if ($failedRequired) {
        Write-Host ''
        Write-Host 'At least one required table failed (see above). No zip was written.' -ForegroundColor Red
        Write-Host 'Copy the red lines and send them over.'
        exit 1
    }

    # Zip
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path $OutputZip) { Remove-Item $OutputZip }
    Write-Host ''
    Write-Host 'Compressing...'
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $OutputZip, [IO.Compression.CompressionLevel]::Optimal, $false)
    $zipMb = [Math]::Round((Get-Item $OutputZip).Length / 1MB, 1)

    Write-Host ''
    $results | Format-Table -AutoSize | Out-String | Write-Host
    Write-Host "Done: $OutputZip ($zipMb MB)" -ForegroundColor Green
    if ($zipMb -ge 95) {
        Write-Host 'Warning: GitHub refuses files over 100 MB. Send the zip another way (e.g. OneDrive/Google Drive link).' -ForegroundColor Yellow
    } else {
        Write-Host 'Next: commit and push powerbi/data/gold_export.zip to GitHub.'
    }
}
finally {
    Remove-Item $cfg -ErrorAction SilentlyContinue
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
}
