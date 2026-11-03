param(
    [switch]$Clean,
    [string]$PythonPath = (Join-Path $PSScriptRoot ".venv\Scripts\python.exe")
)

$ErrorActionPreference = "Stop"

$bundleDir = Join-Path $PSScriptRoot "dist\VoiceBridge"
$preserveRoot = Join-Path $PSScriptRoot "dist\.preserve-stt-$PID"
$preserveNames = @("python-ml", ".stt-bin", "models", "voice_profiles", "modeling_exports", "voice_models", "logs")

function Assert-ProjectChildPath([string]$Path) {
    $resolvedRoot = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
    $resolvedTarget = [IO.Path]::GetFullPath($Path)
    if (-not $resolvedTarget.StartsWith($resolvedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to modify outside project folder: $resolvedTarget"
    }
}

try {
    # Preserve runtime and user data before cleaning, including on partial move failure.
    if (Test-Path -LiteralPath $bundleDir) {
        New-Item -ItemType Directory -Path $preserveRoot -Force | Out-Null
        foreach ($name in $preserveNames) {
            $source = Join-Path $bundleDir $name
            if (Test-Path -LiteralPath $source) {
                Assert-ProjectChildPath $source
                Assert-ProjectChildPath (Join-Path $preserveRoot $name)
                Move-Item -LiteralPath $source -Destination (Join-Path $preserveRoot $name) -Force
            }
        }
    }
    if ($Clean) {
        $buildDir = Join-Path $PSScriptRoot "build"
        foreach ($target in @($buildDir, $bundleDir)) {
            if (Test-Path $target) {
                $resolvedTarget = (Resolve-Path $target).Path
                Assert-ProjectChildPath $resolvedTarget
                Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
            }
        }
    }

    & $PythonPath -m PyInstaller `
        --noconfirm `
        --distpath (Join-Path $PSScriptRoot "dist") `
        --workpath (Join-Path $PSScriptRoot "build") `
        (Join-Path $PSScriptRoot "VoiceBridge.spec")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed. Exit code: $LASTEXITCODE"
    }
}
finally {
    if (Test-Path $preserveRoot) {
        New-Item -ItemType Directory -Path $bundleDir -Force | Out-Null
        foreach ($name in $preserveNames) {
            $preserved = Join-Path $preserveRoot $name
            if (Test-Path $preserved) {
                $destination = Join-Path $bundleDir $name
                Assert-ProjectChildPath $destination
                Assert-ProjectChildPath $preserved
                if (Test-Path $destination) {
                    throw "Preserved data could not be restored because the destination exists: $destination. Recovery folder: $preserveRoot"
                }
                Move-Item -LiteralPath $preserved -Destination $destination -Force
            }
        }
        Assert-ProjectChildPath $preserveRoot
        Remove-Item -LiteralPath $preserveRoot -Force
    }
}

if (!(Test-Path $bundleDir)) {
    throw "Expected bundle folder not found: $bundleDir"
}

Copy-Item -Path (Join-Path $PSScriptRoot "stt_worker.py") -Destination $bundleDir -Force
Copy-Item -Path (Join-Path $PSScriptRoot "local_tts_worker.py") -Destination $bundleDir -Force
Copy-Item -Path (Join-Path $PSScriptRoot "voice_modeling_worker.py") -Destination $bundleDir -Force
Copy-Item -Path (Join-Path $PSScriptRoot "video_anomaly_worker.py") -Destination $bundleDir -Force
$workerPackageDir = Join-Path $bundleDir "voicebridge"
New-Item -ItemType Directory -Path $workerPackageDir -Force | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "voicebridge\__init__.py") -Destination $workerPackageDir -Force
$workerSupportModules = @(
    "app_paths",
    "app_settings",
    "atomic_json",
    "background_jobs",
    "file_checks",
    "json_schemas",
    "languages",
    "local_tts_presets",
    "modeling_datasets",
    "modeling_prompt_generator",
    "stt_preflight",
    "tts_text",
    "tts_timeline",
    "version",
    "video_anomalies",
    "voice_modeling",
    "voice_profiles"
)
foreach ($moduleName in $workerSupportModules) {
    Copy-Item -Path (Join-Path $PSScriptRoot "voicebridge\$moduleName.py") -Destination $workerPackageDir -Force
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
$bundleDocsImagesDir = Join-Path $bundleDir "docs\images"
New-Item -ItemType Directory -Path $bundleDocsImagesDir -Force | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "docs\images\voicebridge-dashboard.png") -Destination $bundleDocsImagesDir -Force

Write-Host "App bundle updated: $bundleDir"
