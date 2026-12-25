@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === Запуск приложения «Сумки и аксессуары» ===

if not exist ".venv\Scripts\python.exe" (
    echo Создаю виртуальное окружение...
    py -3 -m venv .venv
    if errorlevel 1 python -m venv .venv
    if errorlevel 1 (
        echo Не удалось создать виртуальное окружение. Установите Python 3.11+.
        pause
        exit /b 1
    )
)
set "PYTHON=%~dp0.venv\Scripts\python.exe"

%PYTHON% -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    echo В текущей установке Python отсутствует Tkinter.
    echo Переустановите Python с компонентом Tcl/Tk and IDLE.
    pause
    exit /b 1
)

%PYTHON% -c "import PIL, matplotlib" >nul 2>nul
if errorlevel 1 (
    echo Устанавливаю библиотеки Pillow и Matplotlib...
    %PYTHON% -m pip install --upgrade pip
    if errorlevel 1 goto :install_error
    %PYTHON% -m pip install -r requirements.txt
    if errorlevel 1 goto :install_error
)

%PYTHON% database.py init
if errorlevel 1 (
    echo Не удалось создать базы данных.
    pause
    exit /b 1
)
%PYTHON% app.py
if errorlevel 1 pause
exit /b 0

:install_error
echo Не удалось установить зависимости. Проверьте подключение к интернету.
echo Можно выполнить вручную: .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1
