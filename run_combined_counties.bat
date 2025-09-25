@echo off
echo ====================================
echo Combined Counties Master Controller
echo ====================================
echo.
echo This will run the unified system for:
echo - Cuyahoga County (Judgment liens)
echo - Stark County (Civil cases)  
echo - Summit County (Foreclosure cases)
echo.

cd /d "%~dp0"

echo Checking Python installation...
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python and try again
    pause
    exit /b 1
)

echo Checking required packages...
python -c "import schedule" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages...
    pip install schedule
)

echo.
echo Starting Combined Counties Master Controller...
echo.
python main.py

pause
