# Puts the freshly built setup over the ORBIT people have today, the way somebody does who downloads it.
# Checks that the new version runs, that facts and settings are still there, and that a copy from before exists.
param(
    [Parameter(Mandatory = $true)][string]$Old,
    [Parameter(Mandatory = $true)][string]$New,
    [Parameter(Mandatory = $true)][string]$Expected
)
$ErrorActionPreference = 'Stop'
$api = 'http://127.0.0.1:8765/api'

function Wait-Until([scriptblock]$Check, [int]$Seconds, [string]$What) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        if (& $Check) { return }
        Start-Sleep -Seconds 1
    }
    throw "Timed out: $What"
}

function Get-Health {
    try { Invoke-RestMethod -Uri "$api/health" -TimeoutSec 10 } catch { $null }
}

function Send-Json([string]$Path, $Body) {
    Invoke-RestMethod -Method Post -Uri "$api/$Path" -ContentType 'application/json' -Body ($Body | ConvertTo-Json) -TimeoutSec 60 | Out-Null
}

function Start-Orbit {
    $exe = Get-ChildItem $dir -Filter '*.exe' | Where-Object { $_.Name -notlike 'uninstall*' } | Select-Object -First 1
    $app = Start-Process -FilePath $exe.FullName -PassThru
    Wait-Until { Get-Health } 180 'ORBIT answering'
    $app
}

function Stop-Orbit($App) {
    Stop-Process -Id $App.Id -Force
    Wait-Until { -not (Get-Health) } 30 'ORBIT ending'
}

$dir = Join-Path $env:RUNNER_TEMP 'ORBIT-Upgrade'
Start-Process -FilePath $Old -ArgumentList '/S', "/D=$dir" -Wait
$app = Start-Orbit
$before = (Get-Health).version
Send-Json 'memory' @{ text = 'Likes green tea' }
Send-Json 'settings/update' @{ auto_update = $false; update_check = $false }
Stop-Orbit $app

Start-Process -FilePath $New -ArgumentList '/S', "/D=$dir" -Wait
$app = Start-Orbit
$health = Get-Health
if ($health.version -ne $Expected) { throw "ORBIT $($health.version) runs, not $Expected." }
$facts = @((Invoke-RestMethod -Uri "$api/memory" -TimeoutSec 60).memories | ForEach-Object { $_.text })
if ($facts -notcontains 'Likes green tea') { throw 'What ORBIT knew is gone.' }
$update = Invoke-RestMethod -Uri "$api/update" -TimeoutSec 60
if ($update.auto_update -ne $false -or $update.update_check -ne $false) { throw 'The settings did not survive.' }
$copies = (Invoke-RestMethod -Uri "$api/backup" -TimeoutSec 60).before_updates
if (-not $copies -or -not (Get-ChildItem $copies -Recurse -Filter 'orbit.db')) {
    $health.problems | ForEach-Object { Write-Host "$($_.code): $($_.text)" }
    Get-Content (Join-Path $dir 'Protokolle\orbit.log') -Tail 20
    Get-ChildItem (Join-Path $dir 'Backups_und_Versionen') -Recurse -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    throw "There is no copy from before the update in '$copies'."
}
Stop-Orbit $app
Write-Host "From $before to $($health.version): facts and settings kept, copy in $copies."
