# Installs the freshly built ORBIT setup silently, starts it, stops it hard and uninstalls it again.
# Checks what a user relies on: ORBIT answers, nothing keeps running after the app ends, and the
# uninstaller leaves chats and other data alone.
param([Parameter(Mandatory = $true)][string]$Setup)
$ErrorActionPreference = 'Stop'

function Wait-Until([scriptblock]$Check, [int]$Seconds, [string]$What) {
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        if (& $Check) { return }
        Start-Sleep -Seconds 1
    }
    throw "Timed out: $What"
}

function Test-Orbit {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/health' -TimeoutSec 10 } catch { $null }
}

$dir = Join-Path $env:RUNNER_TEMP 'ORBIT-Test'
Write-Host "Installing $Setup into $dir"
Start-Process -FilePath $Setup -ArgumentList '/S', "/D=$dir" -Wait
$exe = Get-ChildItem $dir -Filter '*.exe' | Where-Object { $_.Name -notlike 'uninstall*' } | Select-Object -First 1
if (-not $exe) { throw 'The app was not installed.' }
foreach ($needed in 'python\python.exe', 'Anwendung\backend\main.py', 'Anwendung\frontend\index.html') {
    if (-not (Test-Path (Join-Path $dir $needed))) { throw "Missing after install: $needed" }
}

Write-Host "Starting $($exe.Name)"
$app = Start-Process -FilePath $exe.FullName -PassThru
Wait-Until { Test-Orbit } 180 'ORBIT answering on port 8765'
$health = Test-Orbit
Write-Host "ORBIT $($health.version) answers; Ollama: $($health.ollama)"
if (-not (Test-Path (Join-Path $dir 'Chats_und_Gedaechtnis\Datenbank\orbit.db'))) { throw 'No database was created.' }
if (-not (Test-Path (Join-Path $dir 'Anwendung\config\settings.json'))) { throw 'No settings were written.' }

Write-Host 'Killing the app: the backend has to end with it'
Stop-Process -Id $app.Id -Force
Wait-Until { -not (Test-Orbit) } 30 'the backend ending together with the app'
$left = Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$dir*" }
if ($left) { throw "Python processes still running: $($left.Id -join ', ')" }

Write-Host 'Uninstalling'
Start-Process -FilePath (Join-Path $dir 'uninstall.exe') -ArgumentList '/S' -Wait
Wait-Until { -not (Test-Path $exe.FullName) } 60 'the uninstaller removing the app'
if (-not (Test-Path (Join-Path $dir 'Chats_und_Gedaechtnis\Datenbank\orbit.db'))) { throw 'The uninstaller deleted the chats.' }
Write-Host 'Install, start, stop and uninstall all worked; the data stayed.'
