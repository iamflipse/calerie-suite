$ErrorActionPreference = "Stop"

Write-Host "=== Calerie.ai (PLSI) — 100% Local Installer (Windows) ==="
$InstallDir = if ($env:PLSI_INSTALL_DIR) { $env:PLSI_INSTALL_DIR } else { Join-Path $HOME "calerie-plsi" }
$Port = if ($env:PLSI_PORT) { $env:PLSI_PORT } else { "8097" }

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Error "Python 3 is required. Install it from https://www.python.org/downloads/ and re-run."
  exit 1
}

if (-not (Test-Path (Join-Path $InstallDir ".git"))) {
  Write-Host "Downloading Calerie PLSI into $InstallDir..."
  git clone https://github.com/iamflipse/plsi.git $InstallDir
} else {
  Write-Host "Updating Calerie PLSI in $InstallDir..."
  git -C $InstallDir pull --ff-only
}

Set-Location $InstallDir
if (-not (Test-Path ".venv")) {
  Write-Host "Setting up local Python environment..."
  python -m venv .venv
}

Write-Host "Installing dependencies..."
& .\.venv\Scripts\pip.exe install -q -r requirements.txt

# Detect total system RAM in GB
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
} else {
  Write-Host "Running in lightweight Core PLSI mode (full PhenoAge, lab PDFs, wearables & PubMed)."
}

if (-not (Test-Path (Join-Path $InstallDir "data\vault.sqlite"))) {
  Write-Host "Loading sample demo profile so you can explore right away..."
  & .\.venv\Scripts\python.exe -m plsi.cli demo | Out-Null
}

$Url = "http://127.0.0.1:$Port/"
Write-Host ""
Write-Host "Starting Calerie PLSI at $Url (100% private to your device)..."
Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 2; Start-Process $u } -ArgumentList $Url | Out-Null
& .\.venv\Scripts\python.exe -m plsi.server
