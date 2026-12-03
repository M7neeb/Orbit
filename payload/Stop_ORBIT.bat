@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$c=Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if(-not $c){Write-Host 'Kein ORBIT-Backend auf Port 8765 gefunden.'; exit 0}; $p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$c.OwningProcess); if($p -and $p.CommandLine -match 'uvicorn backend.main:app'){Stop-Process -Id $p.ProcessId -Force; Write-Host 'ORBIT-Backend beendet.'}else{Write-Host 'Port 8765 gehoert nicht eindeutig zu ORBIT. Nichts beendet.'}"
endlocal
