<#
Starts FretBot (back end and front end) from one terminal.

  start_fretbot.cmd                 picks the mode by itself: real on a PC with an NVIDIA GPU, llamacpp on the others
  start_fretbot.cmd -Mode llamacpp  the fine-tuned model through llama.cpp (the AMD PC)
  start_fretbot.cmd -Mode real      the fine-tuned model on an NVIDIA GPU (the setup of the paper's results)
  start_fretbot.cmd -Mode mock      no model, for front-end work on any computer

Press Ctrl+C in this window to stop everything. See HOW_TO_RUN.md.
#>
param(
    [ValidateSet("auto", "llamacpp", "real", "mock")]
    [string]$Mode = "auto",
    # Do not open the browser (used when testing the script).
    [switch]$NoBrowser,
    # Act as if this were the graphics card (used when testing the script's mode choice).
    [string]$TestGpuName = ""
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$server = Join-Path $root "server"
$healthUrl = "http://127.0.0.1:8000/api/health"
$appCheckUrl = "http://127.0.0.1:3000"
$appUrl = "http://localhost:3000"

function Stop-Setup($message) {
    Write-Host ""
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

# Kills a process and every process it started (taskkill /T), for example uvicorn and its llama-server.
function Stop-Tree($proc) {
    if ($proc -and -not $proc.HasExited) {
        $ErrorActionPreference = "SilentlyContinue"
        & taskkill.exe /PID $proc.Id /T /F *> $null
    }
}

function Get-Health {
    try { return (Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2) } catch { return $null }
}

function Test-Page {
    try { $null = Invoke-WebRequest -Uri $appCheckUrl -UseBasicParsing -TimeoutSec 2; return $true } catch { return $false }
}

# Stops with a clear message if another program already listens on the port.
function Assert-PortFree($port, $what) {
    $conn = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
        $name = "process id $($conn.OwningProcess)"
        $p = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        if ($p) { $name = "$($p.ProcessName) (id $($p.Id))" }
        Stop-Setup "Port $port ($what) is already in use by $name. Is FretBot already running in another window? Close it first."
    }
}

# Finds a Python 3.12 or newer to make the virtual environment with.
function Find-BasePython {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
        if ($LASTEXITCODE -eq 0) { return @("py.exe", "-3") }
    }
    if (Get-Command python.exe -ErrorAction SilentlyContinue) {
        & python.exe -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
        if ($LASTEXITCODE -eq 0) { return @("python.exe") }
    }
    Stop-Setup "Python 3.12 or newer was not found. Install it from python.org, then run this again."
}

# The model folders can be inside the clone folder (the folder of this script, whatever its name) or next to it.
# Find-ModelDir returns the first of the two places that has the given file; if neither has it, the place next to
# the clone, so the error message names a place. A set environment variable always wins.
function Find-ModelDir($subPath, $mustHave) {
    $places = @((Join-Path $root $subPath), (Join-Path (Split-Path $root -Parent) $subPath))
    foreach ($place in $places) {
        if (Test-Path (Join-Path $place $mustHave)) { return $place }
    }
    return $places[1]
}

# The ChordLogic-Local folder (llama.cpp and the adapter in llama.cpp format). CHORDLOGIC_LOCAL wins if it is set.
function Find-LocalDir {
    if ($env:CHORDLOGIC_LOCAL) { return $env:CHORDLOGIC_LOCAL }
    # A folder with llama.cpp but no adapter (a half copy) is skipped, so the full folder next to the clone is used
    $full = Find-ModelDir "ChordLogic-Local" "adapters_gguf\final_model\adapter.gguf"
    if (Test-Path (Join-Path $full "llama.cpp\llama-server.exe")) { return $full }
    return Find-ModelDir "ChordLogic-Local" "llama.cpp\llama-server.exe"
}

# The Run 3 adapter folder for real mode (PyTorch). CHORDLOGIC_ADAPTER_DIR wins if it is set.
function Find-AdapterDir {
    if ($env:CHORDLOGIC_ADAPTER_DIR) { return $env:CHORDLOGIC_ADAPTER_DIR }
    return Find-ModelDir "ChordLogic DataPrePro & Model\MODEL\Results\retrain_2026-11-02\chordlogic_final_lora_best" "adapter_model.safetensors"
}

# What llama.cpp mode needs and is missing (an empty list means it is ready).
function Get-LlamaCppMissing {
    $localDir = Find-LocalDir
    $missing = @()
    $exe = Join-Path $localDir "llama.cpp\llama-server.exe"
    if ($env:CHORDLOGIC_LLAMA_DIR) { $exe = Join-Path $env:CHORDLOGIC_LLAMA_DIR "llama-server.exe" }
    $adapter = Join-Path $localDir "adapters_gguf\final_model\adapter.gguf"
    if ($env:CHORDLOGIC_LLAMA_ADAPTER_GGUF) { $adapter = $env:CHORDLOGIC_LLAMA_ADAPTER_GGUF }
    if (-not (Test-Path $exe)) { $missing += "llama.cpp: $exe" }
    if (-not (Test-Path $adapter)) { $missing += "the adapter in llama.cpp format: $adapter" }
    return $missing
}

# What real mode needs and is missing: the GPU Python environment (with PyTorch) and the Run 3 adapter folder.
function Get-RealMissing {
    $missing = @()
    $py = Join-Path $server ".venv\Scripts\python.exe"
    if ($env:CHORDLOGIC_PYTHON) { $py = $env:CHORDLOGIC_PYTHON }
    $torch = Join-Path (Split-Path (Split-Path $py -Parent) -Parent) "Lib\site-packages\torch"
    $adapterDir = Find-AdapterDir
    if (-not (Test-Path $torch)) { $missing += "the GPU Python environment with PyTorch: $torch" }
    if (-not (Test-Path (Join-Path $adapterDir "adapter_model.safetensors"))) { $missing += "the Run 3 adapter folder: $adapterDir" }
    return $missing
}

# With no -Mode, look at the graphics card and at what is set up on this PC. An NVIDIA GPU uses real mode when real
# mode is set up; otherwise it uses llama.cpp (which also runs on NVIDIA cards). Any other card uses llama.cpp.
if ($Mode -eq "auto") {
    $gpus = @()
    try { $gpus = @(Get-CimInstance Win32_VideoController -ErrorAction Stop | ForEach-Object { $_.Name }) } catch { }
    if ($TestGpuName) { $gpus = @($TestGpuName) }
    if ($gpus -match "NVIDIA") {
        $realMissing = @(Get-RealMissing)
        $llamaMissing = @(Get-LlamaCppMissing)
        if ($realMissing.Count -eq 0) {
            $Mode = "real"
            Write-Host "Found NVIDIA GPU: using the fine-tuned model with PyTorch (real mode)."
        } elseif ($llamaMissing.Count -eq 0) {
            $Mode = "llamacpp"
            Write-Host "Found NVIDIA GPU, but real mode is not set up on this PC, so FretBot uses llama.cpp (the same fine-tuned model)."
        } else {
            $lines = ($realMissing + $llamaMissing | ForEach-Object { "         - $_" }) -join "`n"
            Stop-Setup ("The fine-tuned model is not set up on this PC. Not found:`n$lines`n" +
                "       Put the ChordLogic-Local folder inside or next to this folder: see docs\GROUPMATE_SETUP.md.")
        }
    } else {
        $Mode = "llamacpp"
        Write-Host "No NVIDIA GPU ($($gpus -join ', ')): using llama.cpp."
    }
}

Write-Host "FretBot: starting in $Mode mode" -ForegroundColor Cyan

# ---- 1. Settings for the chosen mode ------------------------------------------------------------------------
$defaultPython = Join-Path $server ".venv\Scripts\python.exe"
if ($env:CHORDLOGIC_PYTHON) { $python = $env:CHORDLOGIC_PYTHON } else { $python = $defaultPython }
$env:CHORDLOGIC_MODEL_MODE = $Mode

if ($Mode -eq "llamacpp") {
    # The ChordLogic-Local folder (llama.cpp and the adapter in llama.cpp format), inside or next to the folder of
    # this script (Find-LocalDir). Set CHORDLOGIC_LOCAL to use another place.
    $env:CHORDLOGIC_LOCAL = Find-LocalDir
    if (-not $env:CHORDLOGIC_LLAMA_DIR) { $env:CHORDLOGIC_LLAMA_DIR = Join-Path $env:CHORDLOGIC_LOCAL "llama.cpp" }
    if (-not $env:CHORDLOGIC_LLAMA_ADAPTER_GGUF) {
        $env:CHORDLOGIC_LLAMA_ADAPTER_GGUF = Join-Path $env:CHORDLOGIC_LOCAL "adapters_gguf\final_model\adapter.gguf"
    }
    # Ollama's llama3.2:3b file. This is the same default as server\settings.py.
    $baseGguf = $env:CHORDLOGIC_LLAMA_BASE_GGUF
    if (-not $baseGguf) {
        $baseGguf = Join-Path $env:USERPROFILE ".ollama\models\blobs\sha256-dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff"
    }
    $llamaPort = 8081
    if ($env:CHORDLOGIC_LLAMA_PORT) { $llamaPort = [int]$env:CHORDLOGIC_LLAMA_PORT }
}

if ($Mode -eq "real") {
    # The Run 3 adapter folder: in the research project inside or next to this folder (Find-AdapterDir).
    $env:CHORDLOGIC_ADAPTER_DIR = Find-AdapterDir
    # To put the 6.4 GB base-model download on another drive, remove the # from the next line and change the path.
    # $env:HF_HOME = "D:\hf"
}

# ---- 2. Check the files and tools -----------------------------------------------------------------------------
if (-not (Test-Path (Join-Path $root "package.json"))) { Stop-Setup "package.json not found. Keep this script in the folder you cloned from GitHub." }
if (-not (Test-Path (Join-Path $server "app.py"))) { Stop-Setup "server\app.py not found. Keep this script in the folder you cloned from GitHub." }

$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $npm) { Stop-Setup "Node.js (npm) was not found. Install Node.js 20 or newer (LTS) from nodejs.org." }

if ($Mode -eq "llamacpp") {
    $llamaExe = Join-Path $env:CHORDLOGIC_LLAMA_DIR "llama-server.exe"
    if (-not (Test-Path $llamaExe)) {
        Stop-Setup "llama.cpp not found: $llamaExe`n       Put the ChordLogic-Local folder inside or next to this folder, or set CHORDLOGIC_LOCAL (see docs\GROUPMATE_SETUP.md)."
    }
    if (-not (Test-Path $env:CHORDLOGIC_LLAMA_ADAPTER_GGUF)) {
        Stop-Setup "Adapter not found: $($env:CHORDLOGIC_LLAMA_ADAPTER_GGUF)`n       It comes in ChordLogic-Local.zip (see docs\GROUPMATE_SETUP.md)."
    }
    if (-not (Test-Path $baseGguf)) {
        Stop-Setup "The base model was not found: $baseGguf`n       Run: ollama pull llama3.2:3b"
    }
    Write-Host "ChordLogic-Local: $($env:CHORDLOGIC_LOCAL)"
}

if ($Mode -eq "real") {
    if (-not (Test-Path $python)) {
        Stop-Setup "Python not found: $python`n       Make the GPU environment first: HOW_TO_RUN.md, NVIDIA laptop, one-time setup."
    }
    if (-not (Test-Path (Join-Path $env:CHORDLOGIC_ADAPTER_DIR "adapter_model.safetensors"))) {
        Stop-Setup "Adapter not found: $($env:CHORDLOGIC_ADAPTER_DIR)`n       Set CHORDLOGIC_ADAPTER_DIR to the chordlogic_final_lora_best folder, or start with -Mode llamacpp."
    }
    Write-Host "Adapter: $($env:CHORDLOGIC_ADAPTER_DIR)"
}

Assert-PortFree 8000 "the back end"
Assert-PortFree 3000 "the web page"
if ($Mode -eq "llamacpp") { Assert-PortFree $llamaPort "llama.cpp" }

# ---- 3. First run: make the Python environment and install the web packages ------------------------------------
if ($Mode -ne "real") {
    if (-not (Test-Path $python)) {
        if ($python -ne $defaultPython) { Stop-Setup "Python not found: $python (from CHORDLOGIC_PYTHON)." }
        Write-Host "First run: making the Python environment in server\.venv ..." -ForegroundColor Cyan
        $base = Find-BasePython
        $baseArgs = @()
        if ($base.Count -gt 1) { $baseArgs = $base[1..($base.Count - 1)] }
        & $base[0] @baseArgs -m venv (Join-Path $server ".venv")
        if ($LASTEXITCODE -ne 0) { Stop-Setup "Could not make server\.venv." }
    }
    # Install the packages if they are missing (first run, or a new requirements.txt).
    # Windows PowerShell 5.1 turns a program's error output into a stop when it is hidden, so allow it here.
    $ErrorActionPreference = "Continue"
    & $python -c "import fastapi, uvicorn, pydantic, music21" *> $null
    $importsOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = "Stop"
    if (-not $importsOk) {
        Write-Host "Installing the Python packages (server\requirements.txt) ..." -ForegroundColor Cyan
        & $python -m pip install -r (Join-Path $server "requirements.txt")
        if ($LASTEXITCODE -ne 0) {
            Stop-Setup "pip install failed. If server\.venv came from another computer, delete it and run this again."
        }
    }
}

if (-not (Test-Path (Join-Path $root "node_modules"))) {
    Write-Host "First run: installing the web packages (npm install) ..." -ForegroundColor Cyan
    Push-Location $root
    try { & $npm.Source install } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { Stop-Setup "npm install failed." }
}

# ---- 4. Start the back end, then the front end ----------------------------------------------------------------
$backend = $null
$frontend = $null
$failed = $false
try {
    Write-Host ""
    Write-Host "Starting the back end on http://localhost:8000 ..." -ForegroundColor Cyan
    $backend = Start-Process -FilePath $python -NoNewWindow -PassThru -WorkingDirectory $server `
        -ArgumentList "-m", "uvicorn", "app:app", "--port", "8000"
    $null = $backend.Handle  # keeps the exit code readable after the process ends

    # Wait until the model is loaded. The first start in real mode also downloads the base model (6.4 GB).
    $timeout = 300
    if ($Mode -eq "real") { $timeout = 3600 }
    $start = Get-Date
    $health = $null
    while ($true) {
        if ($backend.HasExited) { throw "The back end stopped while starting (exit code $($backend.ExitCode)). Read the messages above." }
        $health = Get-Health
        if ($health -and $health.model_ready) { break }
        $seconds = [int]((Get-Date) - $start).TotalSeconds
        if ($seconds -ge $timeout) { throw "The back end was not ready after $timeout seconds." }
        if ($seconds -gt 0 -and $seconds % 30 -eq 0) { Write-Host "  still loading the model ($seconds s) ..." }
        Start-Sleep -Seconds 1
    }

    Write-Host ""
    Write-Host "Back end ready:" -ForegroundColor Green
    Write-Host "  model           = $($health.model)"
    Write-Host "  fine_tuned      = $($health.fine_tuned)"
    Write-Host "  adapter_is_run3 = $($health.adapter_is_run3)"
    Write-Host "  version         = $($health.version)   (v2 = with the changes of 2026-12-05; evaluated = the paper's version)"
    if ($health.device) { Write-Host "  device          = $($health.device)" }
    if ($Mode -ne "mock" -and -not $health.adapter_is_run3) {
        Write-Host "  WARNING: the loaded adapter is NOT Run 3. Check the adapter path." -ForegroundColor Yellow
    }

    Write-Host ""
    Write-Host "Starting the web page on $appUrl ..." -ForegroundColor Cyan
    $frontend = Start-Process -FilePath $npm.Source -NoNewWindow -PassThru -WorkingDirectory $root -ArgumentList "run", "dev"
    $null = $frontend.Handle

    $start = Get-Date
    while (-not (Test-Page)) {
        if ($frontend.HasExited) { throw "The web page stopped while starting. Read the messages above." }
        if (((Get-Date) - $start).TotalSeconds -ge 120) { throw "The web page did not start in 120 seconds." }
        Start-Sleep -Seconds 1
    }

    if (-not $NoBrowser) { Start-Process $appUrl }
    Write-Host ""
    Write-Host "FretBot is running at $appUrl" -ForegroundColor Green
    Write-Host "Press Ctrl+C here to stop everything." -ForegroundColor Green
    Write-Host ""

    while (-not $backend.HasExited -and -not $frontend.HasExited) { Start-Sleep -Seconds 1 }
    if ($backend.HasExited) { Write-Host "The back end stopped (exit code $($backend.ExitCode))." -ForegroundColor Yellow }
    if ($frontend.HasExited) { Write-Host "The web page stopped." -ForegroundColor Yellow }
}
catch {
    $failed = $true
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    if ($Mode -eq "llamacpp") { Write-Host "The llama.cpp log is in server\data\llama-server.log" }
}
finally {
    # This also runs after Ctrl+C. Stop both programs and everything they started (llama-server too).
    Write-Host "Stopping FretBot ..."
    Stop-Tree $frontend
    Stop-Tree $backend
    Write-Host "FretBot stopped."
}
if ($failed) { exit 1 }
