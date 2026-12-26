@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$c=Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if(-not $c){Write-Host 'ORBIT is not running on port 8765.'; exit 0}; $p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$c.OwningProcess); if($p -and $p.CommandLine -match 'uvicorn backend.main:app'){Stop-Process -Id $p.ProcessId -Force; Write-Host 'ORBIT stopped.'}else{Write-Host 'Another program uses port 8765, not ORBIT. Nothing was stopped.'}"
endlocal
