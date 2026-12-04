$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'ORBIT - Installation und Selbstentwicklung'

function Step([string]$Text) { Write-Host "`n==> $Text" -ForegroundColor Cyan }
function Good([string]$Text) { Write-Host "[OK] $Text" -ForegroundColor Green }
function Note([string]$Text) { Write-Host "[INFO] $Text" -ForegroundColor Gray }
function Warn([string]$Text) { Write-Host "[HINWEIS] $Text" -ForegroundColor Yellow }
function Fail([string]$Text) { Write-Host "[FEHLER] $Text" -ForegroundColor Red }
function WriteUtf8([string]$Path, [string]$Text) {
    [System.IO.File]::WriteAllText($Path, $Text, [System.Text.UTF8Encoding]::new($false))
}
function RefreshUserPath {
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machinePath;$userPath"
}
function InstallWingetPackage([string]$Id) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "WinGet fehlt. Bitte zuerst Python/Ollama manuell installieren und den Installer erneut starten. Paket: $Id"
    }
    Step "Installiere $Id mit WinGet (Benutzerinstallation, soweit vom Paket unterstützt)"
    & winget install --id $Id --exact --accept-package-agreements --accept-source-agreements --silent
    if ($LASTEXITCODE -ne 0) { throw "WinGet-Installation von $Id ist fehlgeschlagen (Exitcode $LASTEXITCODE)." }
    RefreshUserPath
}

try {
    Write-Host @'
   ____  ____  ____  ___ _____
  / __ \/ __ \/ __ \/ / / / _ \
 / /_/ / /_/ / /_/ / /_/ /  __/
 \____/\____/\____/\__,_/\___/

ORBIT - Local AI + kontrollierte autonome Selbstentwicklung
'@ -ForegroundColor Magenta

    Step 'Installationsort wählen'
    $defaultRoot = if (Test-Path 'D:\') { 'D:\ORBIT' } elseif (Test-Path 'E:\') { 'E:\ORBIT' } else { Join-Path $env:USERPROFILE 'ORBIT' }
    Write-Host "Vorgeschlagener Pfad: $defaultRoot"
    $entered = Read-Host 'Pfad für ORBIT eingeben oder Enter für den Vorschlag'
    if ([string]::IsNullOrWhiteSpace($entered)) { $root = $defaultRoot }
    else { $root = [Environment]::ExpandEnvironmentVariables($entered.Trim().Trim('"')) }
    if (-not [IO.Path]::IsPathRooted($root)) { throw 'Bitte einen absoluten Pfad angeben, zum Beispiel E:\ORBIT.' }
    $root = [IO.Path]::GetFullPath($root)
    $driveRoot = [IO.Path]::GetPathRoot($root)
    if (-not (Test-Path $driveRoot)) { throw "Ziellaufwerk existiert nicht: $driveRoot" }
    if (Test-Path $root) {
        $existing = @(Get-ChildItem -LiteralPath $root -Force)
        if ($existing.Count -gt 0) { throw "Der Zielordner ist nicht leer. Zum Schutz vorhandener Daten bitte einen neuen leeren Ordner wählen: $root" }
    }
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $probe = Join-Path $root '.orbit_write_test'
    WriteUtf8 $probe 'ok'
    Remove-Item -LiteralPath $probe -Force
    Good "Zielordner ist beschreibbar: $root"

    Step 'Python 3.10 oder neuer prüfen'
    $pythonCmd = $null
    $pythonArgs = @()
    $pythonVersion = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($candidate in @('-3.13','-3.12','-3.11','-3.10','-3')) {
            try {
                $v = & py $candidate --version 2>&1
                if ($LASTEXITCODE -eq 0 -and ([string]$v -match 'Python\s+3\.(1[0-9]|[1-9][0-9])')) {
                    $pythonCmd = 'py'; $pythonArgs = @($candidate); $pythonVersion = [string]$v; break
                }
            } catch {}
        }
    }
    if (-not $pythonCmd -and (Get-Command python -ErrorAction SilentlyContinue)) {
        try {
            $v = & python --version 2>&1
            if ($LASTEXITCODE -eq 0 -and ([string]$v -match 'Python\s+3\.(1[0-9]|[1-9][0-9])')) {
                $pythonCmd = 'python'; $pythonArgs = @(); $pythonVersion = [string]$v
            }
        } catch {}
    }
    if (-not $pythonCmd) {
        InstallWingetPackage 'Python.Python.3.12'
        RefreshUserPath
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $v = & py -3.12 --version 2>&1
            if ($LASTEXITCODE -eq 0) { $pythonCmd = 'py'; $pythonArgs = @('-3.12'); $pythonVersion = [string]$v }
        }
        if (-not $pythonCmd) {
            $candidatePath = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
            if (Test-Path $candidatePath) { $pythonCmd = $candidatePath; $pythonArgs = @(); $pythonVersion = (& $pythonCmd --version 2>&1).ToString() }
        }
        if (-not $pythonCmd) { throw 'Python wurde installiert, ist in dieser Sitzung aber noch nicht auffindbar. Bitte Windows-Terminal schließen, neu öffnen und INSTALL-ORBIT.bat erneut starten.' }
    }
    Good "Python gefunden: $pythonVersion"

    Step 'Git prüfen (für die Selbstentwicklung)'
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -and -not (Test-Path (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))) {
        try { InstallWingetPackage 'Git.Git' } catch { Warn $_.Exception.Message; Warn 'Ohne Git kann ORBIT sich nicht selbst weiterentwickeln. Später: winget install Git.Git' }
    } else { Good 'Git gefunden.' }

    Step 'Ollama und lokale Modelle erkennen'
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        try { InstallWingetPackage 'Ollama.Ollama' } catch { Warn $_.Exception.Message; Warn 'Ollama muss für Chat und Selbstentwicklung installiert und gestartet sein.' }
        RefreshUserPath
        $ollamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (Test-Path $ollamaExe) { $env:Path = "$(Split-Path $ollamaExe);$env:Path" }
    }
    $models = @()
    $ollamaOnline = $false
    try {
        $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 6
        $models = @($tags.models | ForEach-Object { [string]$_.name } | Where-Object { $_ })
        $ollamaOnline = $true
        Good "Ollama erreichbar; $($models.Count) Modell(e) erkannt."
    } catch {
        $ollamaExe = Get-Command ollama -ErrorAction SilentlyContinue
        if ($ollamaExe) {
            Note 'Ollama-API antwortet noch nicht. Starte Ollama und prüfe erneut.'
            try { Start-Process -FilePath $ollamaExe.Source -ArgumentList 'serve' -WindowStyle Hidden -ErrorAction SilentlyContinue } catch {}
            for ($attempt=0; $attempt -lt 12; $attempt++) {
                Start-Sleep -Seconds 2
                try {
                    $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3
                    $models = @($tags.models | ForEach-Object { [string]$_.name } | Where-Object { $_ })
                    $ollamaOnline = $true
                    break
                } catch {}
            }
        }
        if ($ollamaOnline) { Good "Ollama gestartet; $($models.Count) Modell(e) erkannt." }
        else { Warn 'Ollama ist nicht erreichbar. ORBIT wird installiert; Chat und Selbstentwicklung benötigen Ollama und mindestens ein lokales Modell.' }
    }

    $defaultModel = $null
    if ($models.Count -gt 0) {
        $preferred = @($models | Where-Object { $_ -match '(?i)gemma.*heretic|heretic.*gemma' })
        if ($preferred.Count -eq 0) { $preferred = @($models | Where-Object { $_ -match '(?i)gemma' }) }
        $choices = if ($preferred.Count -gt 0) { $preferred } else { $models }
        Write-Host "`nVerfügbare Modelle:" -ForegroundColor Gray
        for ($i=0; $i -lt $models.Count; $i++) {
            $mark = if ($choices -contains $models[$i]) { ' *' } else { '' }
            Write-Host ("  [{0}] {1}{2}" -f ($i+1), $models[$i], $mark)
        }
        $suggestion = if ($choices.Count -eq 1) { [array]::IndexOf($models, $choices[0]) + 1 } else { '' }
        $pick = Read-Host "Nummer des ORBIT-Standardmodells wählen (Enter = später im Dashboard; Gemma-Vorschlag: $suggestion)"
        if ($pick -match '^\d+$' -and [int]$pick -ge 1 -and [int]$pick -le $models.Count) { $defaultModel = $models[[int]$pick - 1] }
        elseif ($choices.Count -eq 1) { $defaultModel = $choices[0] }
    }

    Step 'ORBIT-Dateien kopieren'
    $payload = Join-Path $PSScriptRoot 'payload'
    if (-not (Test-Path (Join-Path $payload 'Anwendung\backend\main.py'))) { throw 'Installer-Payload fehlt oder ist unvollständig. ZIP vollständig entpacken und INSTALL-ORBIT.bat erneut starten.' }
    Copy-Item -Path (Join-Path $payload '*') -Destination $root -Recurse -Force

    $directories = @(
      'Chats_und_Gedaechtnis\Datenbank','Chats_und_Gedaechtnis\Chats','Chats_und_Gedaechtnis\Erinnerungen','Chats_und_Gedaechtnis\Entscheidungen','Chats_und_Gedaechtnis\Aufgabenhistorie','Chats_und_Gedaechtnis\Index',
      'Zwischenspeicher\Aktive_Projekte','Zwischenspeicher\Unterbrochene_Projekte','Zwischenspeicher\Zwischenstaende','Zwischenspeicher\Wiederaufnahme','Zwischenspeicher\Selbstentwicklung',
      'Projekte_Fertig','Backups_und_Versionen\Datenbank','Backups_und_Versionen\Anwendung','Backups_und_Versionen\Projekte','Backups_und_Versionen\Selbstentwicklung','Protokolle','KI_Modelle\Modellinformationen','Wissensdokumente\Dokumentationen','Wissensdokumente\Programmierung','Wissensdokumente\Recherche','System_und_Erweiterungen'
    )
    foreach ($d in $directories) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
    Good 'Anwendung, Originaldesign, Selbstentwicklungs-Kern und Projektordner kopiert.'

    Step 'Konfiguration schreiben'
    $config = [ordered]@{
        app_name = 'ORBIT'
        app_version = '0.14.0'
        ollama_url = 'http://127.0.0.1:11434'
        default_model = $defaultModel
        advanced_model = $null
        max_loaded_models = 1
        max_parallel_inference = 1
        num_ctx = 'auto'
        num_predict_chat = 4096
        num_predict_dev = 3072
        inference_timeout_s = 600
        self_development_enabled = $true
        self_development_max_cycles_per_run = 30
        self_development_auto_promote_after_static_tests = $true
        auto_dev = $true
        auto_dev_idle_min = 15
        dev_git_remote = $null
        protected_self_development_controller = 'Anwendung/backend/self_development.py'
        original_html_template = 'Anwendung/frontend/ORBIT_Originalvorlage.html'
        install_root = $root
    }
    $settingsDir = Join-Path $root 'Anwendung\config'
    New-Item -ItemType Directory -Force -Path $settingsDir | Out-Null
    $settingsPath = Join-Path $settingsDir 'settings.json'
    WriteUtf8 $settingsPath ($config | ConvertTo-Json -Depth 6)

    Step 'Virtuelle Python-Umgebung erstellen'
    $venv = Join-Path $root 'Anwendung\.venv'
    if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
        & $pythonCmd @pythonArgs -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw 'Python-Umgebung konnte nicht erstellt werden.' }
    }
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip-Update fehlgeschlagen.' }
    & $venvPython -m pip install -r (Join-Path $root 'Anwendung\requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Python-Abhängigkeiten konnten nicht installiert werden. Internetverbindung prüfen und Installer erneut starten.' }

    Step 'Syntax- und Grundtests ausführen'
    & $venvPython -m compileall -q (Join-Path $root 'Anwendung\backend')
    if ($LASTEXITCODE -ne 0) { throw 'Python-Syntaxprüfung fehlgeschlagen.' }
    Push-Location (Join-Path $root 'Anwendung')
    try {
        & $venvPython -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { throw 'ORBIT-Grundtests fehlgeschlagen.' }
        & $venvPython -c 'from backend.main import app; print("FastAPI-App importiert:", app.title)'
        if ($LASTEXITCODE -ne 0) { throw 'Backend konnte nicht importiert werden.' }
    } finally { Pop-Location }

    Step 'Installation abschließen'
    Write-Host "`nORBIT wurde installiert nach: $root" -ForegroundColor Green
    Write-Host 'Start:      Start_ORBIT.bat' -ForegroundColor Cyan
    Write-Host 'Diagnose:   Diagnose_ORBIT.bat' -ForegroundColor Cyan
    Write-Host 'Stoppen:    Stop_ORBIT.bat' -ForegroundColor Cyan
    Write-Host 'Entwicklung: Im ORBIT-Chat „Entwickle dich selbst“ schreiben.' -ForegroundColor Cyan
    if (-not $defaultModel) { Warn 'Noch kein Standardmodell gesetzt. Starte Ollama und wähle im Dashboard ein installiertes Modell aus.' }
    $startNow = Read-Host 'ORBIT jetzt starten? (J/N)'
    if ($startNow -match '^[JjYy]') { Start-Process -FilePath (Join-Path $root 'Start_ORBIT.bat') }
    Write-Host "`nFertig. Lies bei Bedarf: $root\README_ORBIT.txt" -ForegroundColor Green
    Read-Host 'Enter zum Schließen'
}
catch {
    Fail $_.Exception.Message
    Write-Host 'Es wurden keine bestehenden Ollama-Modellgewichte gelöscht oder verschoben.' -ForegroundColor Yellow
    Read-Host 'Enter zum Schließen'
    exit 1
}
