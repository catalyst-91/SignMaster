# Builds SIGNMASTER-Server-Setup.exe on Windows.
# Needs: Python 3.12, Node 22, Inno Setup 6 (iscc on PATH or default location).
# Optional: tools\ffmpeg\ffmpeg.exe + ffprobe.exe and tools\poppler\ (bundled if present).
param([string]$Version = "")
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
if (-not $Version) {  # the server's version (set for releases by tools/set_version.mjs)
  $Version = (Select-String -Path "$root\server\signmaster\__init__.py" -Pattern '__version__ = "(.*)"').Matches[0].Groups[1].Value
}
$here = $PSScriptRoot

Push-Location "$root\player"; npm ci; npm run build; Pop-Location
Push-Location "$root\web";    npm ci; npm run build; Pop-Location

python -m venv "$here\.buildvenv"
& "$here\.buildvenv\Scripts\python.exe" -m pip install --upgrade pip
& "$here\.buildvenv\Scripts\python.exe" -m pip install -r "$root\server\requirements.txt" pyinstaller paho-mqtt
& "$here\.buildvenv\Scripts\python.exe" -m pip install -e "$root\server"
Push-Location $here
& "$here\.buildvenv\Scripts\pyinstaller.exe" --noconfirm signmaster.spec
Pop-Location

New-Item -ItemType Directory -Force "$here\tools" | Out-Null
$winsw = "$here\tools\WinSW-x64.exe"
if (-not (Test-Path $winsw)) {
  Invoke-WebRequest "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe" -OutFile $winsw
}

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
& $iscc "/DAppVersion=$Version" "$here\installer.iss"
Get-FileHash "$here\output\SIGNMASTER-Server-Setup.exe" -Algorithm SHA256 | Format-List
