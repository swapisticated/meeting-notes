# Installs the meeting note taker on Windows (PowerShell):
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
$ErrorActionPreference = "Stop"

$Repo = "swapisticated/meeting-notes"
$Raw = "https://raw.githubusercontent.com/$Repo/main"
$Dir = Join-Path $HOME "meeting-notes"
$Bin = Join-Path $HOME ".local\bin"

Write-Host ""
Write-Host " meet " -ForegroundColor Cyan -NoNewline
Write-Host "· installing" -ForegroundColor DarkGray
Write-Host ""

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (runs Python and its packages for you)..."
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
$env:Path = "$Bin;$env:Path"

New-Item -ItemType Directory -Force -Path $Dir, $Bin | Out-Null
Invoke-WebRequest "$Raw/meet.py" -OutFile (Join-Path $Dir "meet.py") -UseBasicParsing
Invoke-WebRequest "$Raw/tray.py" -OutFile (Join-Path $Dir "tray.py") -UseBasicParsing
Invoke-WebRequest "$Raw/setup.py" -OutFile (Join-Path $Dir "setup.py") -UseBasicParsing

[IO.File]::WriteAllText((Join-Path $Bin "meet.cmd"), "@uv run --quiet `"$Dir\meet.py`" %*`r`n")

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($UserPath -split ";") -notcontains $Bin) {
    [Environment]::SetEnvironmentVariable("Path", "$Bin;$UserPath", "User")
}

Write-Host " Getting packages ready (first time takes a minute)..." -ForegroundColor DarkGray
uv run --quiet (Join-Path $Dir "meet.py") test | Out-Null

Write-Host ""
Write-Host "Windows, once: Settings > Privacy & security > Microphone > turn on 'Let desktop apps access your microphone'." -ForegroundColor DarkGray
# Hand over to the interactive setup (which AI and its key, name, Slack, folder, audio check).
uv run --quiet (Join-Path $Dir "setup.py")
