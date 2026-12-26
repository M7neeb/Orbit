$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backupBase = Join-Path $root 'Backups_und_Versionen\Selbstentwicklung'
if (-not (Test-Path $backupBase)) { throw 'ORBIT has not changed itself yet, so there is nothing to undo.' }
$latest = Get-ChildItem -LiteralPath $backupBase -Directory -Recurse | Where-Object { $_.Name -match '^Zyklus_[0-9]+$' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $latest) { throw 'There is no saved step to go back to.' }
Write-Host "Last saved step: $($latest.FullName)" -ForegroundColor Cyan
$answer = Read-Host 'Undo this change ORBIT made to itself? (Y/N)'
if ($answer -notmatch '^[JjYy]$') { Write-Host 'Cancelled.'; exit 0 }
$files = @(Get-ChildItem -LiteralPath $latest.FullName -File -Recurse)
foreach ($backup in $files) {
  $relative = $backup.FullName.Substring($latest.FullName.Length).TrimStart('\')
  $target = Join-Path $root $relative
  if (-not (Test-Path (Split-Path -Parent $target))) { New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null }
  $content = [System.IO.File]::ReadAllText($backup.FullName, [System.Text.Encoding]::UTF8)
  if ($content -eq '__ORBIT_NEW_FILE__') { if (Test-Path $target) { Remove-Item -LiteralPath $target -Force }; Write-Host "Removed new file: $relative" }
  else { Copy-Item -LiteralPath $backup.FullName -Destination $target -Force; Write-Host "Restored: $relative" }
}
Write-Host 'Undone. Restart ORBIT now.' -ForegroundColor Green
