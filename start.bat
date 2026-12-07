@echo off
rem Run the wizard in its own "cmd /k" window: it then stays open after the bot
rem stops, even when Ctrl+C is answered with "Terminate batch job (Y/N)? Y".
if not defined THITRAN_WIZARD set "THITRAN_WIZARD=1" & start "thitran-bot" cmd /k call "%~f0" & exit /b
pushd "%~dp0" || goto :fail
setlocal EnableExtensions EnableDelayedExpansion

rem ==========================================================================
rem  thitran-bot start wizard for Windows - just double-click it.
rem   - first start: creates the Python environment and installs the requirements
rem   - asks for 2 accounts (name + token) and writes .env:
rem       account 1 = boat + fishing                  (options: BOAT_ARGS)
rem       account 2 = Mo Da Quy, the gem mine in Lam Son (options: MINE_ARGS)
rem   - then starts both:  bot.py fleet boat BOAT_ARGS
rem  An existing .env can be kept (Y) or entered again (N); the old one is
rem  saved as .env.bak.
rem ==========================================================================
set "BOAT_ARGS=--ground xakhoi --keep --trips 0 --pack none"
rem Options for the mine account, empty = dig gems + clay and make all rings
rem and pottery. Example, gems and rings only:  --dig gem --craft kimcuong,nhan
rem (no quotes, ! or % in these options)
set "MINE_ARGS="
set "GAME_URL=https://thitranonline.com"

chcp 65001 >nul
title thitran-bot
echo.
echo  ===================================================
echo   thitran-bot   account 1: boat   account 2: gem mine
echo  ===================================================
echo.

rem ---- Python environment (a .venv copied from a Mac has no Scripts folder) ----
set "VENV=.venv"
if not exist ".venv\Scripts\python.exe" if exist ".venv\bin" set "VENV=.venv-win"
set "PY=%VENV%\Scripts\python.exe"
if exist "%PY%" goto :venv_ok
call :find_python
if errorlevel 1 goto :fail
echo Creating the Python environment in %VENV% ...
%BASE_PY% -m venv "%VENV%"
if errorlevel 1 goto :fail
:venv_ok
"%PY%" -c "import socketio, websocket" >nul 2>&1
if not errorlevel 1 goto :deps_ok
echo Installing the requirements (only needed once) ...
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :fail
:deps_ok

rem ---- Existing .env: keep it or enter the accounts again ----
if not exist ".env" goto :wizard
set "TOKENS=0"
for /f "delims=" %%l in ('findstr /b /r /c:"TT_TOKEN_[0-9][0-9]*=[0-9a-zA-Z']" ".env"') do set /a TOKENS+=1
if !TOKENS! equ 0 goto :wizard
echo Found a .env with !TOKENS! account(s):
setlocal DisableDelayedExpansion
for /f "tokens=3 delims=_=" %%n in ('findstr /b /r /c:"TT_TOKEN_[0-9][0-9]*=[0-9a-zA-Z']" ".env"') do (
    echo    account %%n:
    for /f "tokens=1,* delims==" %%a in ('findstr /b /r /c:"TT_LABEL_%%n=" /c:"TT_MODE_%%n=" ".env"') do echo       %%a = %%b
)
endlocal
echo    (an account without TT_MODE_^<n^> goes out by boat)
echo.
:ask_keep
choice /c YN /n /m "Start with this .env? Y = start, N = enter the 2 accounts again: "
if errorlevel 2 goto :wizard
if not errorlevel 1 goto :ask_keep
goto :start

rem ---- Wizard: 2 accounts ----
:wizard
echo.
echo  Token: log in to the game in the browser with that account, press F12,
echo  open the Console tab and run:  localStorage.getItem('token')
echo  Copy the long code (64 characters). Each account needs its own token;
echo  logging in again in the browser makes the token invalid.
set "DESC_1=boat + fishing"
set "DESC_2=gem mine in Lam Son (the character must already be in Lam Son)"
set /a I=1
:ask_account
if !I! gtr 2 goto :write_env
echo.
echo  Account !I!: !DESC_%I%!
set "NAME_!I!="
set /p "NAME_!I!=Name (only shown in the log, e.g. GaCon!I!): "
set "N=!NAME_%I%!"
if defined N set "N=!N:"=!"
if defined N set "N=!N:'=!"
if defined N set "N=!N: =!"
if not defined N set "NAME_!I!=acc!I!"
:ask_token
set "TOKEN_!I!="
set /p "TOKEN_!I!=Token: "
set "T=!TOKEN_%I%!"
rem drop quotes and spaces that come along when copying from the console
if defined T set "T=!T:"=!"
if defined T set "T=!T:'=!"
if defined T set "T=!T: =!"
if not defined T (
    echo The token must not be empty.
    goto :ask_token
)
set "TOKEN_!I!=!T!"
if !I! equ 2 if "!TOKEN_1!"=="!TOKEN_2!" (
    echo That is the token of account 1. Account 2 needs the token of its own game account.
    goto :ask_token
)
set "LEN_OK=1"
if "!T:~63!"=="" set "LEN_OK="
if not "!T:~64!"=="" set "LEN_OK="
if not defined LEN_OK (
    echo A token has 64 characters - this one was probably not copied completely.
    choice /c YN /n /m "Use it anyway? Y = yes, N = enter it again: "
    if not errorlevel 1 goto :ask_token
    if errorlevel 2 goto :ask_token
)
set /a I+=1
goto :ask_account

:write_env
rem Back up a hand-made .env; one written by this wizard is not backed up again,
rem so .env.bak keeps the original even after several wizard runs.
set "BACKUP="
if not exist ".env" goto :backup_done
findstr /b /c:"# Created by start.bat" ".env" >nul && goto :backup_done
copy /y ".env" ".env.bak" >nul && set "BACKUP=1" || goto :fail
:backup_done
> ".env" (
    echo(# Created by start.bat. Get a token: log in in the browser, press F12,
    echo(# open the Console and run localStorage.getItem^('token'^)
    echo(TT_URL=%GAME_URL%
    echo(
    echo(# Account 1: boat + fishing ^(options: BOAT_ARGS in start.bat^)
    echo(TT_LABEL_1=!NAME_1!
    echo(TT_TOKEN_1=!TOKEN_1!
    echo(
    echo(# Account 2: gem mine in Lam Son ^(the character must already be in Lam Son^)
    echo(TT_LABEL_2=!NAME_2!
    echo(TT_TOKEN_2=!TOKEN_2!
    echo(TT_MODE_2=mine
    if defined MINE_ARGS echo(TT_ARGS_2=!MINE_ARGS!
) || goto :fail
cls
echo .env written: account 1 "!NAME_1!" goes out by boat, account 2 "!NAME_2!" works the mine.
if defined BACKUP echo The previous .env was saved as .env.bak

rem ---- Start ----
:start
echo.
echo Starting:  bot.py fleet boat %BOAT_ARGS%
echo The mine account must already be in Lam Son - the bot does not take the train.
echo Stop with Ctrl+C - the boat finishes its current trip first.
echo.
set "PYTHONUTF8=1"
"%PY%" bot.py fleet boat %BOAT_ARGS%
echo.
echo The bot has stopped. You can close this window.
exit /b 0

:fail
echo.
echo Something went wrong - see the messages above.
echo If the Python environment is broken, delete the folder %VENV% and start again.
exit /b 1

:find_python
set "BASE_PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1 && set "BASE_PY=py -3"
if defined BASE_PY exit /b 0
python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1 && set "BASE_PY=python"
if defined BASE_PY exit /b 0
echo Python 3.8 or newer was not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" in the installer, then start this file again.
exit /b 1
