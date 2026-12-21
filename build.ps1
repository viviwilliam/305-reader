$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    python -m venv .venv
}
& $python -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Install failed" }
gcc -O3 -shared -s -static-libgcc palmdoc.c -o palmdoc.dll
if ($LASTEXITCODE -ne 0) { throw "MOBI decoder build failed" }
& $python -c "from main import setup,icon; app=setup(); assert icon('logo').pixmap(256,256).save('305.ico','ICO')"
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }
$ffi = & $python -c "import sys,pathlib;print(pathlib.Path(sys.base_prefix)/'Library'/'bin'/'ffi.dll')"
$extra = @()
if (Test-Path -LiteralPath $ffi) {
    $extra = @('--add-binary', "$ffi;.")
}
& $python -m PyInstaller --noconfirm --onedir --windowed --name '305阅读室' --icon 305.ico --add-binary 'palmdoc.dll;.' @extra --exclude-module tkinter --exclude-module numpy --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 main.py
if ($LASTEXITCODE -ne 0) { throw "Packaging failed" }
