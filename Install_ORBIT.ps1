$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'ORBIT - Setup'

function Step([string]$Text) { Write-Host "`n==> $Text" -ForegroundColor Cyan }
function Good([string]$Text) { Write-Host "[OK] $Text" -ForegroundColor Green }
function Note([string]$Text) { Write-Host "[INFO] $Text" -ForegroundColor Gray }
function Warn([string]$Text) { Write-Host "[NOTE] $Text" -ForegroundColor Yellow }
function Fail([string]$Text) { Write-Host "[ERROR] $Text" -ForegroundColor Red }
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
        throw "WinGet is missing. Install Python and Ollama by hand first, then start this setup again. Package: $Id"
    }
    Step "Installing $Id with WinGet (for this user, if the package allows it)"
    & winget install --id $Id --exact --accept-package-agreements --accept-source-agreements --silent
    if ($LASTEXITCODE -ne 0) { throw "WinGet could not install $Id (exit code $LASTEXITCODE)." }
    RefreshUserPath
}

try {
    Write-Host @'
   ____  ____  ____  ___ _____
  / __ \/ __ \/ __ \/ / / / _ \
 / /_/ / /_/ / /_/ / /_/ /  __/
 \____/\____/\____/\__,_/\___/

ORBIT, your own assistant on your own PC
'@ -ForegroundColor Magenta

    Step 'Choose where to install'
    $defaultRoot = if (Test-Path 'D:\') { 'D:\ORBIT' } elseif (Test-Path 'E:\') { 'E:\ORBIT' } else { Join-Path $env:USERPROFILE 'ORBIT' }
    Write-Host "Suggested folder: $defaultRoot"
    $entered = Read-Host 'Enter a folder for ORBIT, or press Enter for the suggested one'
    if ([string]::IsNullOrWhiteSpace($entered)) { $root = $defaultRoot }
    else { $root = [Environment]::ExpandEnvironmentVariables($entered.Trim().Trim('"')) }
    if (-not [IO.Path]::IsPathRooted($root)) { throw 'Enter the whole path, for example E:\ORBIT.' }
    $root = [IO.Path]::GetFullPath($root)
    $driveRoot = [IO.Path]::GetPathRoot($root)
    if (-not (Test-Path $driveRoot)) { throw "This drive does not exist: $driveRoot" }
    if (Test-Path $root) {
        $existing = @(Get-ChildItem -LiteralPath $root -Force)
        if ($existing.Count -gt 0) { throw "This folder is not empty. Choose a new, empty one, so nothing in it gets overwritten: $root" }
    }
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $probe = Join-Path $root '.orbit_write_test'
    WriteUtf8 $probe 'ok'
    Remove-Item -LiteralPath $probe -Force
    Good "ORBIT can write into this folder: $root"

    Step 'Looking for Python 3.10 or newer'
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
        if (-not $pythonCmd) { throw 'Python is installed, but this window does not see it yet. Close it and start INSTALL-ORBIT.bat again.' }
    }
    Good "Found Python: $pythonVersion"

    Step 'Looking for Git (for self-development)'
    if (-not (Get-Command git -ErrorAction SilentlyContinue) -and -not (Test-Path (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))) {
        try { InstallWingetPackage 'Git.Git' } catch { Warn $_.Exception.Message; Warn 'Without Git ORBIT cannot improve itself. You can add it later: winget install Git.Git' }
    } else { Good 'Found Git.' }

    Step 'Looking for Ollama and its models'
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        try { InstallWingetPackage 'Ollama.Ollama' } catch { Warn $_.Exception.Message; Warn 'The chat and self-development need Ollama installed and running.' }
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
        Good "Ollama is running. Models found: $($models.Count)"
    } catch {
        $ollamaExe = Get-Command ollama -ErrorAction SilentlyContinue
        if ($ollamaExe) {
            Note 'Ollama does not answer yet. Starting it and trying again.'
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
        if ($ollamaOnline) { Good "Ollama started. Models found: $($models.Count)" }
        else { Warn 'Ollama cannot be reached. ORBIT gets installed anyway, but the chat needs Ollama and at least one model.' }
    }

    $defaultModel = $null
    if ($models.Count -gt 0) {
        $preferred = @($models | Where-Object { $_ -match '(?i)gemma.*heretic|heretic.*gemma' })
        if ($preferred.Count -eq 0) { $preferred = @($models | Where-Object { $_ -match '(?i)gemma' }) }
        $choices = if ($preferred.Count -gt 0) { $preferred } else { $models }
        Write-Host "`nYour models:" -ForegroundColor Gray
        for ($i=0; $i -lt $models.Count; $i++) {
            $mark = if ($choices -contains $models[$i]) { ' *' } else { '' }
            Write-Host ("  [{0}] {1}{2}" -f ($i+1), $models[$i], $mark)
        }
        $suggestion = if ($choices.Count -eq 1) { [array]::IndexOf($models, $choices[0]) + 1 } else { '' }
        $pick = Read-Host "Number of the model ORBIT should use (Enter = choose later in the settings; suggested: $suggestion)"
        if ($pick -match '^\d+$' -and [int]$pick -ge 1 -and [int]$pick -le $models.Count) { $defaultModel = $models[[int]$pick - 1] }
        elseif ($choices.Count -eq 1) { $defaultModel = $choices[0] }
    }

    Step 'Copying ORBIT'
    $payload = Join-Path $PSScriptRoot 'payload'
    if (-not (Test-Path (Join-Path $payload 'Anwendung\backend\main.py'))) { throw 'Files are missing. Unpack the whole ZIP and start INSTALL-ORBIT.bat again.' }
    Copy-Item -Path (Join-Path $payload '*') -Destination $root -Recurse -Force

    $directories = @(
      'Chats_und_Gedaechtnis\Datenbank','Chats_und_Gedaechtnis\Chats','Chats_und_Gedaechtnis\Erinnerungen','Chats_und_Gedaechtnis\Entscheidungen','Chats_und_Gedaechtnis\Aufgabenhistorie','Chats_und_Gedaechtnis\Index',
      'Zwischenspeicher\Aktive_Projekte','Zwischenspeicher\Unterbrochene_Projekte','Zwischenspeicher\Zwischenstaende','Zwischenspeicher\Wiederaufnahme','Zwischenspeicher\Selbstentwicklung',
      'Projekte_Fertig','Backups_und_Versionen\Datenbank','Backups_und_Versionen\Anwendung','Backups_und_Versionen\Projekte','Backups_und_Versionen\Selbstentwicklung','Protokolle','KI_Modelle\Modellinformationen','Wissensdokumente\Dokumentationen','Wissensdokumente\Programmierung','Wissensdokumente\Recherche','System_und_Erweiterungen'
    )
    foreach ($d in $directories) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
    Good 'Copied ORBIT and made its folders.'

    Step 'Writing the settings'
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

    Step 'Setting up Python for ORBIT'
    $venv = Join-Path $root 'Anwendung\.venv'
    if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
        & $pythonCmd @pythonArgs -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw 'The Python environment could not be created.' }
    }
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'Updating pip failed.' }
    & $venvPython -m pip install -r (Join-Path $root 'Anwendung\requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The Python packages could not be installed. Check the internet connection and start the setup again.' }

    Step 'Testing ORBIT'
    & $venvPython -m compileall -q (Join-Path $root 'Anwendung\backend')
    if ($LASTEXITCODE -ne 0) { throw 'The Python files have an error.' }
    Push-Location (Join-Path $root 'Anwendung')
    try {
        & $venvPython -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { throw "ORBIT's tests failed." }
        & $venvPython -c 'from backend.main import app; print("Loaded", app.title)'
        if ($LASTEXITCODE -ne 0) { throw "ORBIT's server does not load." }
    } finally { Pop-Location }

    Step 'Finishing'
    Write-Host "`nORBIT is installed in: $root" -ForegroundColor Green
    Write-Host 'Start:     Start_ORBIT.bat' -ForegroundColor Cyan
    Write-Host 'Problems:  Diagnose_ORBIT.bat' -ForegroundColor Cyan
    Write-Host 'Stop:      Stop_ORBIT.bat' -ForegroundColor Cyan
    if (-not $defaultModel) { Warn 'No model is chosen yet. Start Ollama and pick one in ORBIT under Settings, Model.' }
    $startNow = Read-Host 'Start ORBIT now? (Y/N)'
    if ($startNow -match '^[JjYy]') { Start-Process -FilePath (Join-Path $root 'Start_ORBIT.bat') }
    Write-Host "`nDone. More about ORBIT: $root\README_ORBIT.txt" -ForegroundColor Green
    Read-Host 'Press Enter to close'
}
catch {
    Fail $_.Exception.Message
    Write-Host 'Your Ollama models were not touched.' -ForegroundColor Yellow
    Read-Host 'Press Enter to close'
    exit 1
}
