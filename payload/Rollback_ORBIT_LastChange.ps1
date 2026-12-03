$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backupBase = Join-Path $root 'Backups_und_Versionen\Selbstentwicklung'
if (-not (Test-Path $backupBase)) { throw 'Es wurden noch keine Selbstentwicklungs-Backups gefunden.' }
$latest = Get-ChildItem -LiteralPath $backupBase -Directory -Recurse | Where-Object { $_.Name -match '^Zyklus_[0-9]+$' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest) { throw 'Kein Zyklus-Backup gefunden.' }
Write-Host "Letzte Sicherung: $($latest.FullName)" -ForegroundColor Cyan
$answer = Read-Host 'Diesen Entwicklungszyklus wirklich zurücksetzen? (J/N)'
if ($answer -notmatch '^[JjYy]$') { Write-Host 'Abgebrochen.'; exit 0 }
$files = @(Get-ChildItem -LiteralPath $latest.FullName -File -Recurse)
foreach ($backup in $files) {
  $relative = $backup.FullName.Substring($latest.FullName.Length).TrimStart('\')
  $target = Join-Path $root $relative
  if (-not (Test-Path (Split-Path -Parent $target))) { New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null }
  $content = [System.IO.File]::ReadAllText($backup.FullName, [System.Text.Encoding]::UTF8)
  if ($content -eq '__ORBIT_NEW_FILE__') { if (Test-Path $target) { Remove-Item -LiteralPath $target -Force }; Write-Host "Neue Datei entfernt: $relative" }
  else { Copy-Item -LiteralPath $backup.FullName -Destination $target -Force; Write-Host "Wiederhergestellt: $relative" }
}
Write-Host 'Rollback abgeschlossen. Starte ORBIT neu.' -ForegroundColor Green
