@echo off
setlocal
cd /d "%~dp0"
echo Sign in to GitHub once, so ORBIT can upload its own changes.
if not exist "%~dp0Werkstatt\.git" (
  echo The workshop does not exist yet. First enter and save the GitHub address in ORBIT under Settings, Self-development.
  pause
  exit /b 1
)
echo A GitHub window opens now. Sign in there and allow it.
git -C "%~dp0Werkstatt" push -u origin orbit-selbst
if errorlevel 1 (
  echo The upload did not work. The message above says why; most often the account may not write to this repository.
) else (
  echo Done. From now on ORBIT uploads its tested changes by itself.
)
pause
endlocal
