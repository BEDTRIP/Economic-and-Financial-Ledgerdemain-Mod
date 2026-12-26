<#
.SYNOPSIS
Orchestrates the Ledgerdemain R11/R12 targeted scenario suite (S00_warmup + S01..S11)
in the Hyper-V sandbox VM (vic3-sandbox).

.DESCRIPTION
Runs S00_warmup (if not -SkipWarmup) to create the warm base save scen_base_1838.v3,
then executes each requested scenario via Invoke-SandboxRun.ps1 -RunScriptsDir and
verifies it with tools/ld_verify_scenario.py. Continues past individual FAIL verdicts
and produces suite_summary.json / suite_summary.md at the end.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\Invoke-ScenarioSuite.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File tools\Invoke-ScenarioSuite.ps1 -Only S01,S04,S11
#>
param(
    [string[]]$Only = @(),
    [switch]$SkipWarmup,
    [string]$OutDir = "",
    [string]$BaseSave = "scen_base_1838.v3",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$ModDir = Split-Path -Parent $PSScriptRoot
$Vic3Root = Split-Path -Parent $ModDir
$SandboxScript = Join-Path $Vic3Root "vic3_tools\bridge\vm\Invoke-SandboxRun.ps1"
$HooksDir = $PSScriptRoot
$RunScriptsDir = Join-Path $PSScriptRoot "scenarios"
$Verifier = Join-Path $PSScriptRoot "ld_verify_scenario.py"

$HostDocs = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Paradox Interactive\Victoria 3"
$SaveGamesDir = Join-Path $HostDocs "save games"

if (-not $OutDir) {
    $ts = Get-Date -Format "yyyyMMdd_HHmmss"
    $OutDir = Join-Path $Vic3Root "_tmp_analysis\scenarios_$ts"
}

# Scenario catalogue matching scenarios_spec_v42.md
$Catalogue = @(
    @{ Id = "S01"; Script = "s01.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "CB Charter x Monetary Standard (17+3)" }
    @{ Id = "S02"; Script = "s02.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "Sole bank bankruptcy" }
    @{ Id = "S03"; Script = "s03.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "Loss of external exchange anchor" }
    @{ Id = "S04"; Script = "s04.txt"; Autosaves = 3; RunMinutes = 10; Tag = "SWI"; Title = "War with foreign CB owner" }
    @{ Id = "S05"; Script = "s05.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "FX reserves drop on suspension" }
    @{ Id = "S06"; Script = "s06.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "Close second exchange" }
    @{ Id = "S07"; Script = "s07.txt"; Autosaves = 4; RunMinutes = 12; Tag = "SWI"; Title = "Civil war / revolution (FORK-17)" }
    @{ Id = "S08"; Script = "s08.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "Annexation / gone holder (FORK-20)" }
    @{ Id = "S09"; Script = "s09.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "Country formation / tag change" }
    @{ Id = "S10"; Script = "s10.txt"; Autosaves = 3; RunMinutes = 10; Tag = "SWI"; Title = "Exchange crash + company distress" }
    @{ Id = "S11"; Script = "s11.txt"; Autosaves = 2; RunMinutes = 8;  Tag = "SWI"; Title = "7 economic systems + land laws" }
)

# Normalize -Only whether passed as -Only S01,S04 or -Only @("S01","S04")
$RequestedIds = @()
if ($Only.Count -gt 0) {
    foreach ($item in $Only) {
        foreach ($tok in ($item -split ",")) {
            $t = $tok.Trim().ToUpper()
            if ($t) { $RequestedIds += $t }
        }
    }
    $Selected = @($Catalogue | Where-Object { $RequestedIds -contains $_.Id })
} else {
    $Selected = $Catalogue
}

if ($Selected.Count -eq 0) {
    throw "No matching scenarios selected."
}

function Say($msg) {
    Write-Host "[$(Get-Date -Format HH:mm:ss)] suite: $msg"
}

Say "OutDir: $OutDir"
Say "BaseSave: $BaseSave"
Say "Scenarios ($($Selected.Count)): $(($Selected | ForEach-Object { $_.Id }) -join ', ')"
Say "DryRun: $DryRun"

# Validate prerequisite files exist even in DryRun
if (-not (Test-Path -LiteralPath $SandboxScript)) { throw "Invoke-SandboxRun.ps1 not found: $SandboxScript" }
if (-not (Test-Path -LiteralPath $Verifier)) { throw "ld_verify_scenario.py not found: $Verifier" }
foreach ($sc in $Selected) {
    $sf = Join-Path $RunScriptsDir $sc.Script
    if (-not (Test-Path -LiteralPath $sf)) { throw "Scenario script missing: $sf" }
}

if (-not $DryRun) {
    New-Item -ItemType Directory -Force $OutDir | Out-Null
}

# --- Step 0: S00_warmup ---
if (-not $SkipWarmup) {
    $warmupDir = Join-Path $OutDir "S00_warmup"
    $warmupParams = @{
        NewGame    = $true
        Tag        = "SWI"
        AiTag      = "all"
        Autosaves  = 4
        RunMinutes = 12
    }
    $warmupJson = Join-Path $warmupDir "params.json"
    if ($DryRun) {
        Say "[DRY-RUN] S00_warmup: NewGame Tag=SWI Autosaves=4 RunMinutes=12 -> copy latest .v3 to $(Join-Path $SaveGamesDir $BaseSave)"
    } else {
        New-Item -ItemType Directory -Force $warmupDir | Out-Null
        ($warmupParams | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $warmupJson -Encoding UTF8
        Say "Running S00_warmup -> $BaseSave"
        & powershell -ExecutionPolicy Bypass -File $SandboxScript `
            -HooksDir $HooksDir `
            -OutDir $warmupDir `
            -ParamsJson $warmupJson `
            -FetchSaves
        if ($LASTEXITCODE -ne 0) {
            throw "S00_warmup failed with exit code $LASTEXITCODE"
        }
        $latestSave = Get-ChildItem -LiteralPath (Join-Path $warmupDir "saves") -Filter "autosave*.v3" -File |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $latestSave) {
            throw "S00_warmup produced no autosave*.v3"
        }
        New-Item -ItemType Directory -Force $SaveGamesDir | Out-Null
        Copy-Item -LiteralPath $latestSave.FullName -Destination (Join-Path $SaveGamesDir $BaseSave) -Force
        Say "Warmup base save saved: $(Join-Path $SaveGamesDir $BaseSave) (from $($latestSave.Name))"
    }
} else {
    Say "Skipping S00_warmup (-SkipWarmup)"
}

# --- Steps S01..S11 ---
$anyFail = $false
foreach ($sc in $Selected) {
    $scDir = Join-Path $OutDir $sc.Id
    $paramsObj = @{
        Tag        = $sc.Tag
        AiTag      = "all"
        Autosaves  = $sc.Autosaves
        RunMinutes = $sc.RunMinutes
        Commands   = "run $($sc.Script)"
    }
    $paramsJson = Join-Path $scDir "params.json"
    $verdictJson = Join-Path $scDir "verdict.json"

    if ($DryRun) {
        Say "[DRY-RUN] $($sc.Id) ($($sc.Title)): StartSave=$BaseSave Commands='run $($sc.Script)' Autosaves=$($sc.Autosaves) RunMinutes=$($sc.RunMinutes)"
        continue
    }

    New-Item -ItemType Directory -Force $scDir | Out-Null
    ($paramsObj | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $paramsJson -Encoding UTF8
    Say "Running $($sc.Id): $($sc.Title)"
    & powershell -ExecutionPolicy Bypass -File $SandboxScript `
        -HooksDir $HooksDir `
        -RunScriptsDir $RunScriptsDir `
        -StartSave $BaseSave `
        -OutDir $scDir `
        -ParamsJson $paramsJson `
        -FetchSaves
    $runCode = $LASTEXITCODE
    if ($runCode -ne 0) {
        Say "WARNING: $($sc.Id) sandbox run exited $runCode (continuing to verify)"
        $anyFail = $true
    }

    & python $Verifier --scenario $sc.Id --run-dir $scDir --out $verdictJson
    $vCode = $LASTEXITCODE
    if ($vCode -ne 0) {
        Say "$($sc.Id) verdict: FAIL (exit $vCode)"
        $anyFail = $true
    } else {
        Say "$($sc.Id) verdict: PASS"
    }
}

if ($DryRun) {
    Say "[DRY-RUN] Would aggregate verdicts into $OutDir\suite_summary.json and suite_summary.md"
    exit 0
}

& python $Verifier --aggregate $OutDir
$aggCode = $LASTEXITCODE
Say "Aggregate complete: $OutDir\suite_summary.md (exit $aggCode)"
if ($anyFail -or $aggCode -ne 0) { exit 1 }
exit 0
