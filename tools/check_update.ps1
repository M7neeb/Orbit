# Installs the previous ORBIT release, lets it find the release that was just published and updates
# it from inside the app, the way a user would with "Jetzt aktualisieren". Checks that the new
# version runs afterwards and that settings and data survived the update.
param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [Parameter(Mandatory = $true)][string]$Expected
)
$ErrorActionPreference = 'Stop'
$api = 'http://127.0.0.1:8765/api'

function Wait-Until([scriptblock]$Check, [int]$Seconds, [string]$What) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        if (& $Check) { return }
        Start-Sleep -Seconds 2
    }
    throw "Timed out: $What"
}

function Get-Update {
    try { Invoke-RestMethod -Uri "$api/update" -TimeoutSec 10 } catch { $null }
}

$dir = Join-Path $env:RUNNER_TEMP 'ORBIT-Update'
Write-Host "Installing the previous release into $dir"
Start-Process -FilePath $Setup -ArgumentList '/S', "/D=$dir" -Wait
$exe = Get-ChildItem $dir -Filter '*.exe' | Where-Object { $_.Name -notlike 'uninstall*' } | Select-Object -First 1
Start-Process -FilePath $exe.FullName | Out-Null
Wait-Until { Get-Update } 180 'the old version answering'
$before = (Get-Update).current
Write-Host "Running $before"
Invoke-RestMethod -Method Post -Uri "$api/settings/update" -ContentType 'application/json' -Body '{"auto_update": false}' | Out-Null

Wait-Until { $u = Get-Update; $u -and $u.available -and $u.version -eq $Expected } 180 "the app finding $Expected"
Write-Host "Found $Expected. Notes:`n$((Get-Update).notes)"
Invoke-RestMethod -Method Post -Uri "$api/update/install" | Out-Null

Wait-Until { $u = Get-Update; $u -and $u.current -eq $Expected } 600 "ORBIT running $Expected after the update"
$after = Get-Update
if ($after.auto_update -ne $false) { throw 'The settings did not survive the update.' }
if (-not (Test-Path (Join-Path $dir 'Chats_und_Gedaechtnis\Datenbank\orbit.db'))) { throw 'The database is gone after the update.' }
Write-Host "Updated from $before to $($after.current) inside the app; settings and data kept."

Get-Process | Where-Object { $_.Path -like "$dir*" } | Stop-Process -Force
