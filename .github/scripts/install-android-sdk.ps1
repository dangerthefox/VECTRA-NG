$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression.FileSystem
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
    "ANDROID_HOME=$sdkRoot" + [Environment]::NewLine + "ANDROID_SDK_ROOT=$sdkRoot" + [Environment]::NewLine,
    ([System.Text.UTF8Encoding]::new($false))
)

function Invoke-SdkManagerWithLicenseInput {
    param(
        [Parameter(Mandatory = $true)][string]$SdkManagerPath,
        [Parameter(Mandatory = $true)][string]$SdkRootPath
    )

    # Use .NET redirected stdin; PowerShell's native-command pipeline can fail
    # to feed interactive sdkmanager license prompts on Windows PowerShell 5.1.
    $command = '"' + $SdkManagerPath + '" --sdk_root="' + $SdkRootPath + '" --licenses'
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
    if (-not $process.Start()) {
        throw "Could not start Android sdkmanager to accept licenses."
    }

    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    try {
        for ($i = 0; $i -lt 100; $i++) {
            $process.StandardInput.WriteLine("y")
        }
    }
    finally {
        $process.StandardInput.Close()
    }

    $process.WaitForExit()
    $stdout = $stdoutTask.Result
    $stderr = $stderrTask.Result
    if ($stdout) { Write-Host $stdout }
    if ($stderr) { Write-Host $stderr }
    if ($process.ExitCode -ne 0) {
        throw "Android SDK license acceptance failed with exit code $($process.ExitCode)."
    }
}

Write-Host "Accepting Android SDK licenses..."
Invoke-SdkManagerWithLicenseInput -SdkManagerPath $sdkManager -SdkRootPath $sdkRoot

Write-Host "Validating Android sdkmanager..."
& $sdkManager --sdk_root="$sdkRoot" --version
if ($LASTEXITCODE -ne 0) {
    throw "Android sdkmanager validation failed with exit code $LASTEXITCODE."
}

Write-Host "Android command-line tools installed and licenses accepted."
