$ErrorActionPreference = 'Stop'
try {
    Write-Host "ORBIT-Update auf 0.14.0 (behaelt Chats, Datenbank und Einstellungen)" -ForegroundColor Cyan
    $entered = Read-Host 'Pfad deiner bestehenden ORBIT-Installation (Ordner mit Start_ORBIT.bat), z. B. D:\ORBIT'
    $root = [Environment]::ExpandEnvironmentVariables($entered.Trim().Trim('"'))
    if (-not (Test-Path (Join-Path $root 'Anwendung\backend\main.py'))) { throw "Dort wurde keine ORBIT-Installation gefunden: $root" }
    $running = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
    if ($running) { throw 'ORBIT laeuft noch (Port 8765). Bitte zuerst Stop_ORBIT.bat ausfuehren und das ORBIT-Server-Fenster schliessen.' }
    $payload = Join-Path $PSScriptRoot 'payload'
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $backup = Join-Path $root "Backups_und_Versionen\Anwendung\vor_0.14.0_$stamp"
    $files = @(
        'Anwendung\backend\main.py', 'Anwendung\backend\self_development.py', 'Anwendung\backend\hardware.py',
        'Anwendung\backend\workshop.py', 'Anwendung\backend\guard.py', 'Anwendung\backend\idle.py',
        'Anwendung\backend\memory.py', 'Anwendung\backend\engine.py', 'Anwendung\backend\brain.py', 'Anwendung\backend\tools.py', 'Anwendung\frontend\next\app.js', 'Anwendung\frontend\next\data\LICENSE-FreeSurfer.txt', 'Anwendung\frontend\next\data\LICENSES.txt', 'Anwendung\frontend\next\data\cortex.bin', 'Anwendung\frontend\next\geist-latin-ext-wght-normal.woff2', 'Anwendung\frontend\next\geist-latin-wght-normal.woff2', 'Anwendung\frontend\next\index.css', 'Anwendung\backend\chat_stream.py', 'Anwendung\backend\models.py', 'Anwendung\backend\llama_server.py', 'Anwendung\tests\test_engine.py', 'Anwendung\tests\test_llama_server.py', 'Anwendung\backend\planner.py', 'Anwendung\tests\test_planner.py', 'Anwendung\backend\phone.py', 'Anwendung\backend\secrets_store.py', 'Anwendung\backend\push.py', 'Anwendung\backend\notify.py', 'Anwendung\backend\telegram.py', 'Anwendung\backend\pc.py', 'Anwendung\backend\desk.py', 'Anwendung\backend\brains.py', 'Anwendung\tests\test_brains.py', 'Anwendung\tests\test_desk.py', 'Anwendung\tests\test_pc.py', 'Anwendung\backend\pc_driver.py', 'Anwendung\tests\test_pc_driver.py', 'Anwendung\backend\web.py', 'Anwendung\tests\test_web.py', 'Anwendung\tests\web_article.html', 'Anwendung\backend\weather.py', 'Anwendung\tests\test_weather.py', 'Anwendung\backend\mail.py', 'Anwendung\backend\mail_client.py', 'Anwendung\backend\calendars.py', 'Anwendung\backend\skills.py', 'Anwendung\backend\webuntis.py', 'Anwendung\tests\test_calendars.py', 'Anwendung\tests\test_mail.py', 'Anwendung\tests\test_telegram.py', 'Anwendung\tests\test_phone.py', 'Anwendung\requirements.txt', 'Anwendung\tests\test_memory.py',
        'Anwendung\frontend\index.html', 'Anwendung\docs\DEVELOPMENT_GOALS.md',
        'Anwendung\frontend\manifest.webmanifest', 'Anwendung\frontend\sw.js',
        'Anwendung\frontend\icons\icon-192.png', 'Anwendung\frontend\icons\icon-512.png',
        'Anwendung\frontend\icons\icon-maskable-512.png', 'Anwendung\frontend\icons\apple-touch-icon.png',
        'Anwendung\tests\test_static.py', 'Anwendung\tests\test_controller.py', 'Anwendung\tests\test_workshop.py',
        'Diagnose_ORBIT.bat', 'Start_ORBIT.bat', 'Start_ORBIT_Server.bat', 'Stop_ORBIT.bat', 'GitHub_Anmelden.bat',
        'Rollback_ORBIT_LastChange.bat', 'Rollback_ORBIT_LastChange.ps1', 'README_ORBIT.txt'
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
    # Files that no longer exist in this version (renamed or dropped). They move into the backup so
    # they don't end up in the workshop.
    $removed = @("Anwendung\docs\ENTWICKLUNGSZIEL.md",
        "Anwendung\frontend\fonts\Spectral-400.woff2", "Anwendung\frontend\fonts\Spectral-600.woff2",
        "Anwendung\frontend\fonts\IBMPlexSans-400.woff2", "Anwendung\frontend\fonts\IBMPlexSans-500.woff2",
        "Anwendung\frontend\fonts\IBMPlexSans-600.woff2", "Anwendung\frontend\fonts\IBMPlexMono-500.woff2",
        "Anwendung\frontend\fonts\LICENSE-Spectral.txt", "Anwendung\frontend\fonts\LICENSE-IBM-Plex.txt")
    foreach ($f in $removed) {
        $old = Join-Path $root $f
        if (Test-Path $old) {
            $b = Join-Path $backup $f
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $b) | Out-Null
            Move-Item -LiteralPath $old -Destination $b -Force
            Write-Host "entfernt (gesichert): $f"
        }
    }
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -and -not (Test-Path (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))) {
        Write-Host 'Git fehlt (wird fuer die Selbstentwicklung gebraucht). Installiere Git mit WinGet ...' -ForegroundColor Cyan
        & winget install --id Git.Git --exact --accept-package-agreements --accept-source-agreements --silent
        if ($LASTEXITCODE -ne 0) { Write-Host "Git konnte nicht installiert werden. Spaeter im Terminal: winget install Git.Git" -ForegroundColor Yellow }
    }
    $venvPython = Join-Path $root 'Anwendung\.venv\Scripts\python.exe'
    Write-Host 'Installiere fehlende Python-Pakete ...' -ForegroundColor Cyan
    & $venvPython -m pip install --disable-pip-version-check -q -r (Join-Path $root 'Anwendung\requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Python-Pakete konnten nicht installiert werden (Internet?). Sicherung liegt in: ' + $backup }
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
