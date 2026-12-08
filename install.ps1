$ErrorActionPreference = "Stop"

Write-Host "=== Calerie.ai (PLSI + Forkcast) — 100% Local Installer (Windows) ==="
$InstallDir = if ($env:CALERIE_DIR) { $env:CALERIE_DIR } else { Join-Path $HOME "calerie-suite" }
$PlsiPort = if ($env:PLSI_PORT) { $env:PLSI_PORT } else { "8097" }
$ForkPort = if ($env:FORKCAST_PORT) { $env:FORKCAST_PORT } else { "8098" }

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Error "Python 3 is required. Install it from https://www.python.org/downloads/ and re-run."
  exit 1
}

if (-not (Test-Path (Join-Path $InstallDir ".git"))) {
  Write-Host "Downloading Calerie Suite into $InstallDir..."
  git clone https://github.com/iamflipse/calerie-suite.git $InstallDir
} else {
  Write-Host "Updating Calerie Suite in $InstallDir..."
  git -C $InstallDir pull --ff-only
}

Set-Location $InstallDir
if (-not (Test-Path ".venv")) {
  Write-Host "Creating local Python environment..."
  python -m venv .venv
}

Write-Host "Installing dependencies..."
& .\.venv\Scripts\pip.exe install -q -r requirements.txt

$RamGB = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$Model = ""
if ($RamGB -ge 32) { $Model = "qwen2.5:14b" }
elseif ($RamGB -ge 16) { $Model = "qwen2.5:7b" }
elseif ($RamGB -ge 8) { $Model = "llama3.2:3b" }

Write-Host "Detected ~${RamGB} GB RAM."
if ($Model -ne "") {
  if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Write-Host "Ollama found — pulling recommended local model ($Model)..."
    ollama pull $Model
    $env:PLSI_MODEL = $Model
  } else {
    Write-Host "Tip: Your PC can run '$Model' locally. Install Ollama (https://ollama.com) anytime for private AI chat."
  }
}

$env:FORKCAST_DATA = Join-Path $InstallDir "forkcast\data"
New-Item -ItemType Directory -Force -Path $env:FORKCAST_DATA | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "plsi\data") | Out-Null

if (-not (Test-Path (Join-Path $InstallDir "plsi\data\vault.sqlite"))) {
  Push-Location (Join-Path $InstallDir "plsi")
  & ..\.venv\Scripts\python.exe -m plsi.cli demo | Out-Null
  Pop-Location
}

Write-Host "Starting Forkcast on http://127.0.0.1:$ForkPort/ and PLSI on http://127.0.0.1:$PlsiPort/..."
Start-Process -NoNewWindow -FilePath (Join-Path $InstallDir ".venv\Scripts\uvicorn.exe") -ArgumentList "server:app --host 127.0.0.1 --port $ForkPort" -WorkingDirectory (Join-Path $InstallDir "forkcast")
Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 2; Start-Process $u } -ArgumentList "http://127.0.0.1:$PlsiPort/" | Out-Null
Set-Location (Join-Path $InstallDir "plsi")
& ..\.venv\Scripts\python.exe -m plsi.server
