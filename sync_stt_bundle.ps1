param(
    [switch]$RuntimeOnly,
    [switch]$ModelsOnly,
    [switch]$IncludeModels
)

$ErrorActionPreference = "Stop"

if ($RuntimeOnly -and ($ModelsOnly -or $IncludeModels)) {
    throw "Choose either -RuntimeOnly or a model-copy option, not both."
}

function Invoke-RobocopyChecked {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination,
        [string[]]$ExtraArgs = @()
    )

    if (!(Test-Path $Source)) {
        throw "Source not found: $Source"
    }
    $resolvedBundle = [IO.Path]::GetFullPath($bundleDir).TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
    $resolvedDestination = [IO.Path]::GetFullPath($Destination)
    if (-not $resolvedDestination.StartsWith($resolvedBundle, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to mirror outside the application bundle: $resolvedDestination"
    }
    $args = @($Source, $Destination, "/MIR", "/R:2", "/W:1", "/NFL", "/NDL", "/NP") + $ExtraArgs
    & robocopy @args
    if ($LASTEXITCODE -ge 8) {
        throw "Robocopy failed copying '$Source' to '$Destination'. Exit code: $LASTEXITCODE"
    }
    $global:LASTEXITCODE = 0
}

$bundleDir = Join-Path $PSScriptRoot "dist\VoiceBridge"
if (!(Test-Path $bundleDir)) {
    throw "Bundle folder not found. Run .\build_app.ps1 first: $bundleDir"
}

if (-not $ModelsOnly) {
    Copy-Item -Path (Join-Path $PSScriptRoot "stt_worker.py") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "local_tts_worker.py") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "voice_modeling_worker.py") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "video_anomaly_worker.py") -Destination $bundleDir -Force
    $workerPackageDir = Join-Path $bundleDir "voicebridge"
    New-Item -ItemType Directory -Path $workerPackageDir -Force | Out-Null
    Copy-Item -Path (Join-Path $PSScriptRoot "voicebridge\__init__.py") -Destination $workerPackageDir -Force
    $workerSupportModules = @(
        "app_paths", "app_settings", "atomic_json", "background_jobs", "file_checks", "json_schemas", "languages",
        "local_tts_presets", "modeling_datasets", "modeling_prompt_generator", "stt_preflight", "tts_text",
        "tts_timeline", "version", "video_anomalies", "voice_modeling", "voice_profiles"
    )
    foreach ($moduleName in $workerSupportModules) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot "voicebridge\$moduleName.py") -Destination $workerPackageDir -Force
    }
    Copy-Item -Path (Join-Path $PSScriptRoot "requirements-stt.txt") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "requirements-local-tts.txt") -Destination $bundleDir -Force
    $bundleConstraintsDir = Join-Path $bundleDir "constraints"
    New-Item -ItemType Directory -Path $bundleConstraintsDir -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "constraints\ml.txt") -Destination $bundleConstraintsDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "README.md") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "CHANGELOG.md") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "CONTRIBUTING.md") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "SECURITY.md") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "Manual.it.html") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "Manual.en.html") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "VERSION") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "LICENSE") -Destination $bundleDir -Force
    Copy-Item -Path (Join-Path $PSScriptRoot "THIRD_PARTY_LICENSES") -Destination $bundleDir -Force

    $mlVenv = Join-Path $PSScriptRoot ".venv-ml"
    if (Test-Path $mlVenv) {
        $runtimeVenv = $mlVenv
        $runtimeName = "python-ml"
    }
    else {
        throw ".venv-ml not found. Offline ML runtime cannot be bundled."
    }

    $venvConfig = Join-Path $runtimeVenv "pyvenv.cfg"
    $pythonHome = ((Get-Content $venvConfig | Where-Object { $_ -match "^home\s*=" } | Select-Object -First 1) -replace "^home\s*=\s*", "").Trim()
    if (!(Test-Path (Join-Path $pythonHome "python.exe"))) {
        throw "Could not find the base Python runtime for ${runtimeVenv}: $pythonHome"
    }

    $portablePython = Join-Path $bundleDir $runtimeName
    # Do not purge the ML site-packages while mirroring the base interpreter.
    Invoke-RobocopyChecked -Source $pythonHome -Destination $portablePython -ExtraArgs @(
        "/XD", "__pycache__", "site-packages", "share", "/XF", "*.pyc"
    )
    Invoke-RobocopyChecked -Source (Join-Path $runtimeVenv "Lib\site-packages") -Destination (Join-Path $portablePython "Lib\site-packages") -ExtraArgs @("/XD", "__pycache__", "/XF", "*.pyc")

    $sttShare = Join-Path $runtimeVenv "share"
    if (Test-Path $sttShare) {
        Invoke-RobocopyChecked -Source $sttShare -Destination (Join-Path $portablePython "share") -ExtraArgs @("/XD", "__pycache__", "/XF", "*.pyc")
    }
    $mediaBinary = Get-ChildItem -LiteralPath (Join-Path $runtimeVenv "Lib\site-packages\imageio_ffmpeg\binaries") -Filter "ffmpeg*.exe" |
        Select-Object -First 1
    if ($null -eq $mediaBinary) {
        throw "Bundled FFmpeg executable not found in the ML runtime."
    }
    $bundleMediaDir = Join-Path $bundleDir ".stt-bin"
    New-Item -ItemType Directory -Path $bundleMediaDir -Force | Out-Null
    Copy-Item -LiteralPath $mediaBinary.FullName -Destination (Join-Path $bundleMediaDir "ffmpeg.exe") -Force
}

if ($ModelsOnly -or $IncludeModels) {
    $modelsDir = Join-Path $PSScriptRoot "models"
    if (!(Test-Path $modelsDir)) {
        throw "Models folder not found. Run prepare_stt_models.py first: $modelsDir"
    }
    Invoke-RobocopyChecked -Source $modelsDir -Destination (Join-Path $bundleDir "models")
}

Write-Host "Offline ML bundle synchronized: $bundleDir"
