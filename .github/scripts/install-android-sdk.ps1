$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$sdkRoot = Join-Path $env:RUNNER_TEMP "android-sdk"
$zipPath = Join-Path $env:RUNNER_TEMP "commandlinetools-win.zip"
$extractRoot = Join-Path $env:RUNNER_TEMP "android-cmdline-tools"
$toolsRoot = Join-Path $extractRoot "cmdline-tools"
$latest = Join-Path $sdkRoot "cmdline-tools\latest"
$downloadUrl = "https://dl.google.com/android/repository/commandlinetools-win-12266719_latest.zip"

New-Item -ItemType Directory -Force -Path $sdkRoot | Out-Null
if (Test-Path -LiteralPath $extractRoot) { Remove-Item -LiteralPath $extractRoot -Recurse -Force }
New-Item -ItemType Directory -Force -Path $extractRoot | Out-Null
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }

Write-Host "Downloading Android command-line tools..."
Invoke-WebRequest -Uri $downloadUrl -OutFile $zipPath -UseBasicParsing
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    if ($archive.Entries.Count -lt 5) { throw "Android command-line tools download is not a valid SDK archive." }
}
finally { $archive.Dispose() }

Write-Host "Extracting Android command-line tools..."
Expand-Archive -LiteralPath $zipPath -DestinationPath $extractRoot -Force
if (-not (Test-Path -LiteralPath (Join-Path $toolsRoot "bin\sdkmanager.bat"))) {
    throw "sdkmanager.bat was not found in the extracted Android SDK archive."
}
if (Test-Path -LiteralPath $latest) { Remove-Item -LiteralPath $latest -Recurse -Force }
New-Item -ItemType Directory -Force -Path $latest | Out-Null
Get-ChildItem -LiteralPath $toolsRoot | Copy-Item -Destination $latest -Recurse -Force

$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$sdkManager = Join-Path $latest "bin\sdkmanager.bat"
[System.IO.File]::AppendAllText(
    $env:GITHUB_ENV,
    "ANDROID_HOME=$sdkRoot" + [Environment]::NewLine + "ANDROID_SDK_ROOT=$sdkRoot" + [Environment]::NewLine,
    ([System.Text.UTF8Encoding]::new($false))
)

function Invoke-SdkManager {
    param(
        [Parameter(Mandatory = $true)][string[]]$SdkArguments,
        [Parameter(Mandatory = $true)][string]$Description
    )
    $quotedArgs = ($SdkArguments | ForEach-Object { '"' + $_ + '"' }) -join " "
    $command = '"' + $sdkManager + '" --sdk_root="' + $sdkRoot + '" ' + $quotedArgs
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $env:ComSpec
    $startInfo.Arguments = '/d /s /c "' + $command + '"'
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardInput = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo
    Write-Host $Description
    if (-not $process.Start()) { throw "Could not start Android sdkmanager: $Description" }
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    try {
        for ($i = 0; $i -lt 200; $i++) { $process.StandardInput.WriteLine("y") }
    }
    finally { $process.StandardInput.Close() }
    $process.WaitForExit()
    $stdout = $stdoutTask.Result
    $stderr = $stderrTask.Result
    if ($stdout) { Write-Host $stdout }
    if ($stderr) { Write-Host $stderr }
    if ($process.ExitCode -ne 0) {
        throw "Android sdkmanager failed during '$Description' with exit code $($process.ExitCode)."
    }
}

# Accept any licenses already known to the SDK, install all required packages
# while feeding affirmative answers to any package/license prompts, then run
# the license acceptance pass again after the packages are present.
Invoke-SdkManager -SdkArguments @("--licenses") -Description "Accepting available Android SDK licenses..."
Invoke-SdkManager -SdkArguments @(
    "platforms;android-35",
    "build-tools;34.0.0",
    "build-tools;35.0.0",
    "platform-tools"
) -Description "Installing Android SDK platform and build tools..."
Invoke-SdkManager -SdkArguments @("--licenses") -Description "Final Android SDK license acceptance..."

$licenseFile = Join-Path $sdkRoot "licenses\android-sdk-license"
if (-not (Test-Path -LiteralPath $licenseFile)) {
    throw "Android SDK license file was not created. Refusing to start Gradle."
}
$licenseText = Get-Content -LiteralPath $licenseFile -Raw
if ([string]::IsNullOrWhiteSpace($licenseText)) {
    throw "Android SDK license file is empty. Refusing to start Gradle."
}

Write-Host "Validating Android sdkmanager..."
& $sdkManager --sdk_root="$sdkRoot" --version
if ($LASTEXITCODE -ne 0) { throw "Android sdkmanager validation failed with exit code $LASTEXITCODE." }
Write-Host "Android SDK packages installed and license file verified."
