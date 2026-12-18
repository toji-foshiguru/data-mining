<#
.SYNOPSIS
  Ball Knowledge: prepares this computer to open the Power BI report, then opens it.

.DESCRIPTION
  Run it from the downloaded repository (double-click "Open Ball Knowledge.cmd" next to this file).
  It checks and fixes everything the report needs:
    1. Windows and Power BI Desktop (offers to install it from the Microsoft Store if it is missing,
       and warns if it is too old to open this project).
    2. The data: unzips data\gold_export.zip into data\gold_export\.
    3. The DataFolder setting of the report: points it at that folder on this computer.
    4. Internet access to the image server (player photos and club crests).
  Then it opens "Ball Knowledge.pbip" in Power BI Desktop.

  Safe to run again at any time. -CheckOnly runs the checks without opening Power BI or asking questions.
#>
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$MinVersion = [version]'2.161.0.0'   # the project was saved with Power BI Desktop 2.161 (December 2026)

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "   OK  $text" -ForegroundColor Green }
function Warn($text) { Write-Host "   !!  $text" -ForegroundColor Yellow }
function Fail($text) { Write-Host "   XX  $text" -ForegroundColor Red; Write-Host ''; if (-not $CheckOnly) { Read-Host 'Press Enter to close' }; exit 1 }

Write-Host 'Ball Knowledge: setup and launch' -ForegroundColor White

# ------------------------------------------------------------------ 1. Files of the project
Step 'Project files'
$pbip = Join-Path $here 'Ball Knowledge.pbip'
$expressions = Join-Path $here 'Ball Knowledge.SemanticModel\definition\expressions.tmdl'
$zip = Join-Path $here 'data\gold_export.zip'
foreach ($f in $pbip, $expressions, $zip, (Join-Path $here 'Ball Knowledge.Report\definition\report.json')) {
    if (-not (Test-Path -LiteralPath $f)) {
        Fail "Missing: $f`n       Download the whole repository again (GitHub: Code > Download ZIP, then unzip all of it)."
    }
}
Ok "found in $here"

# ------------------------------------------------------------------ 2. Windows + Power BI Desktop
Step 'Power BI Desktop'
if ($env:OS -ne 'Windows_NT') { Fail 'Power BI Desktop only runs on Windows.' }

function Find-PowerBI {
    $store = Get-AppxPackage -Name Microsoft.MicrosoftPowerBIDesktop -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($store) { return [pscustomobject]@{ Kind = 'Microsoft Store'; Version = [version]$store.Version
                                            Exe = Join-Path $store.InstallLocation 'bin\PBIDesktop.exe' } }
    foreach ($exe in "$env:ProgramFiles\Microsoft Power BI Desktop\bin\PBIDesktop.exe",
                     "${env:ProgramFiles(x86)}\Microsoft Power BI Desktop\bin\PBIDesktop.exe") {
        if ($exe -and (Test-Path -LiteralPath $exe)) {
            return [pscustomobject]@{ Kind = 'installer'; Exe = $exe
                                      Version = [version](Get-Item -LiteralPath $exe).VersionInfo.FileVersion.Split(' ')[0] } }
    }
    return $null
}

$pbi = Find-PowerBI
if (-not $pbi) {
    Warn 'Power BI Desktop is not installed.'
    $answer = Read-Host '   Install it now from the Microsoft Store? (Y/n)'
    if ($answer -notmatch '^(n|no)$') {
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Write-Host '   Installing (this takes a few minutes)...'
            winget install --id 9NTXR16HNW1T --source msstore --accept-package-agreements --accept-source-agreements
            $pbi = Find-PowerBI
        }
        if (-not $pbi) {
            Start-Process 'ms-windows-store://pdp/?ProductId=9NTXR16HNW1T'
            Fail 'The Microsoft Store page of Power BI Desktop is open: click Get / Install, then run this again.'
        }
    } else {
        Fail 'Install Power BI Desktop (free, Microsoft Store), then run this again.'
    }
}
if ($pbi.Version -lt $MinVersion) {
    Warn "Power BI Desktop $($pbi.Version) is older than $MinVersion, which this project needs."
    if ($pbi.Kind -eq 'Microsoft Store') {
        Warn 'Update it: Microsoft Store > Library > Get updates. Then run this again.'
        Start-Process 'ms-windows-store://downloadsandupdates'
    } else {
        Warn 'Update it: download the latest Power BI Desktop from https://www.microsoft.com/power-platform/products/power-bi/desktop'
    }
    $answer = Read-Host '   Try to open the report anyway? (y/N)'
    if ($answer -notmatch '^(y|yes)$') { exit 1 }
} else {
    Ok "version $($pbi.Version) ($($pbi.Kind))"
}
if ((Get-Process PBIDesktop -ErrorAction SilentlyContinue) -and -not $CheckOnly) {
    Warn 'Power BI Desktop is already running. If Ball Knowledge is open in it, close it first (save your changes),'
    Read-Host '       then press Enter to continue'
}

# ------------------------------------------------------------------ 3. Data
Step 'Data'
$dataDir = Join-Path $here 'data\gold_export'
$marker = Join-Path $dataDir 'export_manifest.tsv'
$needUnzip = -not (Test-Path -LiteralPath $marker)
if (-not $needUnzip) { $needUnzip = (Get-Item -LiteralPath $zip).LastWriteTime -gt (Get-Item -LiteralPath $marker).LastWriteTime.AddMinutes(1) }
if ($needUnzip) {
    Write-Host '   Unzipping data\gold_export.zip (about 180 MB unzipped)...'
    Expand-Archive -LiteralPath $zip -DestinationPath $dataDir -Force
    (Get-Item -LiteralPath $marker).LastWriteTime = Get-Date
}
$expected = 'dim_player.tsv', 'dim_club.tsv', 'dim_competition.tsv', 'fact_player_match.tsv', 'fact_club_season.tsv',
            'fact_transfer.tsv', 'fact_valuation.tsv', 'fact_injury.tsv'
$missing = $expected | Where-Object { -not (Test-Path -LiteralPath (Join-Path $dataDir $_)) }
if ($missing) { Fail "Data files missing after unzipping: $($missing -join ', '). Download data\gold_export.zip again." }
if (-not (Test-Path -LiteralPath (Join-Path $dataDir 'ml_fifa.tsv'))) { Warn 'ml_fifa.tsv is missing: the FIFA ratings on the Market page will show "-".' }
Ok $dataDir

# ------------------------------------------------------------------ 4. Point the report at the data
Step 'Report data folder'
$text = [IO.File]::ReadAllText($expressions)
$pattern = '(expression DataFolder = ")([^"]*)(")'
$current = [regex]::Match($text, $pattern).Groups[2].Value
if ($current -eq $dataDir) {
    Ok 'already set'
} else {
    $text = [regex]::Replace($text, $pattern, { param($m) $m.Groups[1].Value + $dataDir + $m.Groups[3].Value })
    [IO.File]::WriteAllText($expressions, $text, (New-Object Text.UTF8Encoding($false)))
    Ok "set to $dataDir"
}

# ------------------------------------------------------------------ 5. Internet (pictures)
Step 'Internet (player photos and club crests)'
try {
    Invoke-WebRequest -Uri 'https://tmssl.akamaized.net/images/wappen/head/985.png' -Method Head -UseBasicParsing -TimeoutSec 10 | Out-Null
    Ok 'image server reachable'
} catch {
    Warn 'No connection to the image server: the report works, but photos and crests stay empty.'
}

# ------------------------------------------------------------------ 6. Open
if ($CheckOnly) { Write-Host ''; Write-Host 'All checks passed (CheckOnly: Power BI was not opened).' -ForegroundColor Green; exit 0 }
Step 'Opening Ball Knowledge'
Start-Process -FilePath $pbi.Exe -ArgumentList "`"$pbip`""
Write-Host @'

   In Power BI Desktop:
     1. The first time on this computer, click  Home > Refresh  and wait about a minute
        (a yellow bar "Some of the tables have incomplete or no data" means the refresh is still needed).
     2. Hold Ctrl and click the OVERVIEW / CLUBS / PLAYERS / TRANSFERS / MARKET tabs to change page.
        (A plain click works in reading view and in presentation mode.)
     3. For presenting: collapse the Filters, Visualizations and Data panes with their >> arrows.
        File > Save as > .pbix also gives one self-contained file with the data inside (no refresh needed).

'@ -ForegroundColor White
Read-Host 'Press Enter to close this window'
