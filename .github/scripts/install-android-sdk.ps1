$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression.FileSystem

# Windows PowerShell 5.1 may otherwise negotiate an older TLS version.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$sdkRoot = Join-Path $env:RUNNER_TEMP "android-sdk"
$zipPath = Join-Path $env:RUNNER_TEMP "commandlinetools-win.zip"
$extractRoot = Join-Path $env:RUNNER_TEMP "android-cmdline-tools"
$toolsRoot = Join-Path $extractRoot "cmdline-tools"
$latest = Join-Path $sdkRoot "cmdline-tools\latest"
$downloadUrl = "https://dl.google.com/android/repository/commandlinetools-win-12266719_latest.zip"

New-Item -ItemType Directory -Force -Path $sdkRoot | Out-Null
if (Test-Path -LiteralPath $extractRoot) {
    Remove-Item -LiteralPath $extractRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}

Write-Host "Downloading Android command-line tools..."
Invoke-WebRequest -Uri $downloadUrl -OutFile $zipPath -UseBasicParsing

$archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    if ($archive.Entries.Count -lt 5) {
        throw "Android command-line tools download is not a valid SDK archive."
    }
}
finally {
    $archive.Dispose()
}

Write-Host "Extracting Android command-line tools..."
Expand-Archive -LiteralPath $zipPath -DestinationPath $extractRoot -Force
if (-not (Test-Path -LiteralPath (Join-Path $toolsRoot "bin\sdkmanager.bat"))) {
    throw "sdkmanager.bat was not found in the extracted Android SDK archive."
}

if (Test-Path -LiteralPath $latest) {
    Remove-Item -LiteralPath $latest -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $latest | Out-Null
Get-ChildItem -LiteralPath $toolsRoot | Copy-Item -Destination $latest -Recurse -Force

$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$sdkManager = Join-Path $latest "bin\sdkmanager.bat"

[System.IO.File]::AppendAllText(
    $env:GITHUB_ENV,
    "ANDROID_HOME=$sdkRoot`nANDROID_SDK_ROOT=$sdkRoot`n",
    ([System.Text.UTF8Encoding]::new($false))
)

Write-Host "Accepting Android SDK licenses..."
1..30 | ForEach-Object { "y" } | & $sdkManager --sdk_root="$sdkRoot" --licenses 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) {
    throw "Android SDK license acceptance failed with exit code $LASTEXITCODE."
}

Write-Host "Android command-line tools installed successfully."
& $sdkManager --sdk_root="$sdkRoot" --version 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) {
    throw "Android sdkmanager validation failed with exit code $LASTEXITCODE."
}
