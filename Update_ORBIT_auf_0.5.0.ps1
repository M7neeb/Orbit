$ErrorActionPreference = 'Stop'
try {
    Write-Host "ORBIT-Update auf 0.4.0 (behaelt Chats, Datenbank und Einstellungen)" -ForegroundColor Cyan
    $entered = Read-Host 'Pfad deiner bestehenden ORBIT-Installation (Ordner mit Start_ORBIT.bat), z. B. D:\ORBIT'
    $root = [Environment]::ExpandEnvironmentVariables($entered.Trim().Trim('"'))
    if (-not (Test-Path (Join-Path $root 'Anwendung\backend\main.py'))) { throw "Dort wurde keine ORBIT-Installation gefunden: $root" }
    $running = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
    if ($running) { throw 'ORBIT laeuft noch (Port 8765). Bitte zuerst Stop_ORBIT.bat ausfuehren und das ORBIT-Server-Fenster schliessen.' }
    $payload = Join-Path $PSScriptRoot 'payload'
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $backup = Join-Path $root "Backups_und_Versionen\Anwendung\vor_0.4.0_$stamp"
    $files = @(
        'Anwendung\backend\main.py', 'Anwendung\backend\self_development.py', 'Anwendung\backend\hardware.py', 'Anwendung\frontend\index.html',
        'Anwendung\tests\test_static.py', 'Anwendung\tests\test_controller.py',
        'Diagnose_ORBIT.bat', 'Start_ORBIT.bat', 'Start_ORBIT_Server.bat', 'Stop_ORBIT.bat', 'README_ORBIT.txt'
    )
    foreach ($f in $files) {
        $src = Join-Path $payload $f
        $dst = Join-Path $root $f
        if (Test-Path $dst) {
            $b = Join-Path $backup $f
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $b) | Out-Null
            Copy-Item -LiteralPath $dst -Destination $b -Force
        }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -LiteralPath $src -Destination $dst -Force
        Write-Host "aktualisiert: $f"
    }
    $venvPython = Join-Path $root 'Anwendung\.venv\Scripts\python.exe'
    Push-Location (Join-Path $root 'Anwendung')
    try {
        & $venvPython -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { throw 'Tests nach dem Update fehlgeschlagen. Sicherung liegt in: ' + $backup }
    } finally { Pop-Location }
    Write-Host "`nUpdate fertig. Alte Dateien gesichert in: $backup" -ForegroundColor Green
    Write-Host 'Jetzt Start_ORBIT.bat ausfuehren.' -ForegroundColor Green
    Read-Host 'Enter zum Schliessen'
} catch {
    Write-Host "[FEHLER] $($_.Exception.Message)" -ForegroundColor Red
    Read-Host 'Enter zum Schliessen'
    exit 1
}
