@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
for /f "tokens=2 delims=:" %%P in ('chcp') do set "MS_ORIGINAL_CP=%%P"
chcp 65001 >nul
rem 使用專案的獨立環境。路徑以雙引號包住，支援中文、空格、驚嘆號與錢字號。
set "MS_PYTHON=.venv\Scripts\python.exe"
set "MS_PACKED=dist\MonsterStrikeAssistant\MonsterStrikeAssistant.exe"
if exist "MonsterStrikeAssistant.exe" set "MS_PACKED=MonsterStrikeAssistant.exe"
set "MS_EXIT=0"
if not exist "%MS_PYTHON%" goto packaged
"%MS_PYTHON%" -c "import importlib.util as u,sys;sys.exit(not all(u.find_spec(m) for m in ('ms_assistant','cv2','numpy','PySide6')))" >nul 2>&1
if not errorlevel 1 goto launch

:packaged
rem 雙擊時可直接開啟已打包的版本。命令列和建置程序則仍需 Python 環境。
if not "%~1"=="" goto prepare
if not exist "%MS_PACKED%" goto prepare
start "" "%MS_PACKED%"
if errorlevel 1 goto failure
goto finish

:prepare
echo 正在準備彈珠周回助手的執行環境，首次安裝需要網路連線。
if not exist "%MS_PYTHON%" goto discover
"%MS_PYTHON%" -c "import sys;sys.exit(not (3,11) <= sys.version_info[:2] <= (3,13))" >nul 2>&1
if not errorlevel 1 goto install

:discover
rem 只在缺少可用環境時嘗試建立，避免每次啟動重裝套件。
py -3.12 -c "import venv" >nul 2>&1
if not errorlevel 1 goto py312
py -3.11 -c "import venv" >nul 2>&1
if not errorlevel 1 goto py311
python -c "import venv,sys;sys.exit(not (3,11) <= sys.version_info[:2] <= (3,13))" >nul 2>&1
if not errorlevel 1 goto system_python
where.exe uv >nul 2>&1
if errorlevel 1 goto no_python
set "UV_CACHE_DIR=%CD%\.uv-cache"
set "UV_PYTHON_INSTALL_DIR=%CD%\.runtime"
uv run --no-project --python 3.12 python -m venv .venv
if errorlevel 1 goto failure
goto install

:py312
py -3.12 -m venv .venv
if errorlevel 1 goto failure
goto install

:py311
py -3.11 -m venv .venv
if errorlevel 1 goto failure
goto install

:system_python
python -m venv .venv
if errorlevel 1 goto failure

:install
"%MS_PYTHON%" -m pip install -e .
if errorlevel 1 goto failure

:launch
rem PowerShell 可要求只準備環境。預設以無主控台視窗的 Python 啟動離線首頁。
if /i "%~1"=="--setup" goto finish
if not "%~1"=="" goto command
if not exist ".venv\Scripts\pythonw.exe" goto command
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m ms_assistant gui
if errorlevel 1 goto failure
goto finish

:command
"%MS_PYTHON%" -X utf8 -m ms_assistant %*
set "MS_EXIT=%ERRORLEVEL%"
goto finish

:no_python
echo 找不到 Python 3.11 至 3.13 或 uv。請先安裝 Python 3.12，或使用打包版。
:failure
set "MS_EXIT=1"
echo 啟動失敗，請檢查上方訊息及 README.md。
if "%~1"=="" pause

:finish
rem 還原呼叫端的字碼頁，避免影響同一個視窗後續執行的命令。
if defined MS_ORIGINAL_CP chcp %MS_ORIGINAL_CP% >nul
popd
exit /b %MS_EXIT%
