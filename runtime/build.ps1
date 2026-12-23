# FOR DEVELOPERS ONLY (players: python d2mod.py runtime install). Build the D2ModKit Runtime -> build\avrt.dll  (needs Visual Studio 2022 with C++; players never build it,
# the kit ships the built DLL). MSVC x64, static CRT. Installing is done by the kit:
#   python d2mod.py runtime install
param([switch]$Developer)
if (-not $Developer) {
    'FOR DEVELOPERS ONLY. Players never need this file.'
    'The kit already contains the signed runtime: install it with   python d2mod.py runtime install'
    'This script only exists so anyone can rebuild the DLL from runtime\d2runtime.cpp (reproducible: the same Visual Studio'
    'version gives the same SHA-256 as runtime\SHA256.txt). A DLL you build'
    'yourself is NOT signed: the kit refuses to install it (unless you add --unsigned), and "verify" will list it.'
    'To build anyway:   .\build.ps1 -Developer'
    exit 1
}
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$vc = "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if (-not (Test-Path $vc)) { "Visual Studio 2022 (C++ workload) not found: $vc"; exit 1 }
New-Item -ItemType Directory -Force "$here\build" | Out-Null
& C:\Windows\System32\cmd.exe /c "`"$vc`" >nul 2>nul && cd /d `"$here\build`" && cl /nologo /Brepro /O2 /MT /EHsc /W3 /LD ..\d2runtime.cpp /Fe:avrt.dll user32.lib /link /Brepro"
if ($LASTEXITCODE -ne 0) { "BUILD FAILED"; exit 1 }
Get-FileHash "$here\build\avrt.dll" -Algorithm SHA256 | ForEach-Object { "built $($_.Path)`nSHA256 $($_.Hash)" }
