# Installs the meeting note taker on Windows (PowerShell):
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
$ErrorActionPreference = "Stop"

$Repo = "swapisticated/meeting-notes"
$Raw = "https://raw.githubusercontent.com/$Repo/main"
$Dir = Join-Path $HOME "meeting-notes"
$Bin = Join-Path $HOME ".local\bin"

Write-Host "Installing meeting notes into $Dir"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (runs Python and its packages for you)..."
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
$env:Path = "$Bin;$env:Path"

New-Item -ItemType Directory -Force -Path $Dir, $Bin | Out-Null
Invoke-WebRequest "$Raw/meet.py" -OutFile (Join-Path $Dir "meet.py") -UseBasicParsing
Invoke-WebRequest "$Raw/tray.py" -OutFile (Join-Path $Dir "tray.py") -UseBasicParsing

$EnvFile = Join-Path $Dir "meet.env"
if (-not (Test-Path $EnvFile)) {
    $secret = Read-Host "Groq API key (ask Swapnil, or create one free at https://console.groq.com/keys)" -AsSecureString
    $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret))
    $name = Read-Host "Your name (so the notes can name you)"
    [IO.File]::WriteAllText($EnvFile, "GROQ_API_KEY=$key`nMEET_NAME=$name`n")
}

[IO.File]::WriteAllText((Join-Path $Bin "meet.cmd"), "@uv run --quiet `"$Dir\meet.py`" %*`r`n")

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($UserPath -split ";") -notcontains $Bin) {
    [Environment]::SetEnvironmentVariable("Path", "$Bin;$UserPath", "User")
}

Write-Host "Downloading packages (first time only)..."
uv run --quiet (Join-Path $Dir "meet.py") test | Out-Null

Write-Host @"

Windows only, once: Settings > Privacy & security > Microphone >
turn on "Let desktop apps access your microphone".

Done. Open a new PowerShell window, put headphones on, play a video, and run:
  meet check            test that your mic and the call audio are both heard
Then for a meeting:
  meet standup          records until Ctrl+C, then writes notes
  meet tray             or: a tray icon with Start / Stop
Meetings are saved in $HOME\meetings\
"@
