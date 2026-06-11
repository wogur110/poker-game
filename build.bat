@echo off
REM Build PokerNight.exe on Windows.
REM Prerequisites: Python 3.10+ installed and on PATH.

pip install pygame pyinstaller || goto :error
pyinstaller PokerNight.spec --noconfirm || goto :error

echo.
echo Build complete: dist\PokerNight.exe
goto :eof

:error
echo Build failed.
exit /b 1
