<#
.SYNOPSIS
  Builds EmberTune locally. Never publishes anything - for that see release.ps1.

  Default:     tools + Tailwind CSS + PyInstaller + self-test -> build\dist\EmberTune\EmberTune.exe
  -Installer:  additionally Inno Setup -> build\installer\EmberTune-Setup-<version>.exe
  -ToolsOnly:  only fetch ffmpeg + Deno into build\tools (needed to run from source)

.EXAMPLE
  .\packaging\build.ps1 -ToolsOnly   # once, before `python gui\app.py`
  .\packaging\build.ps1              # app for local testing
  .\packaging\build.ps1 -Installer   # + installer (to test the setup wizard)
  # CI (release workflow):
  .\packaging\build.ps1 -Installer -ExpectVersion v1.2.0 -Repo owner/EmberTune -InstallDeps
#>
param(
    [switch]$Installer,       # also build the Inno Setup installer
    [switch]$ToolsOnly,       # only fetch the bundled tools
    [string]$ExpectVersion,   # fail unless embertune\version.py has this version (CI: the git tag)
    [string]$Repo,            # "owner/name" the in-app updater checks; rewrites embertune\version.py
    [string]$Python,          # Python interpreter to use (default: .venv, else python on PATH)
    [switch]$InstallDeps      # install pip + npm packages and Inno Setup (CI / fresh machines)
)

$ErrorActionPreference = "Stop"
. "$PSScriptRoot\common.ps1"
Set-Location $ProjectRoot

# Bundled tools: exact versions, verified against pinned SHA-256 hashes (taken
# from the GitHub release assets). Bump version + URL + hash together.
$Tools = @(
    @{
        Name   = "Deno 2.9.9"
        Url    = "https://github.com/denoland/deno/releases/download/v2.9.9/deno-x86_64-pc-windows-msvc.zip"
        Sha256 = "efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade"
        Files  = @{ "deno.exe" = "deno.exe" }
    },
    @{
        Name   = "ffmpeg 9.1 (gyan.dev essentials)"
        Url    = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
        Sha256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
        Files  = @{ "ffmpeg.exe" = "ffmpeg-9.1-essentials_build/bin/ffmpeg.exe"; "ffmpeg-LICENSE.txt" = "ffmpeg-9.1-essentials_build/LICENSE" }
    }
)
$InnoSetupVersion = "6.7.1"

function Get-Tools {
    $toolsDir = "build\tools"
    $cacheDir = "build\cache"
    New-Item -ItemType Directory -Force $toolsDir, $cacheDir | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    foreach ($tool in $Tools) {
        $missing = $tool.Files.Keys | Where-Object { -not (Test-Path (Join-Path $toolsDir $_)) }
        if (-not $missing) { continue }

        $archive = Join-Path $cacheDir ([IO.Path]::GetFileName($tool.Url))
        if (-not (Test-Path $archive) -or (Get-FileHash $archive -Algorithm SHA256).Hash -ne $tool.Sha256) {
            Write-Host "==> Downloading $($tool.Name)" -ForegroundColor Cyan
            $ProgressPreference = "SilentlyContinue"
            Invoke-WebRequest $tool.Url -OutFile $archive -UseBasicParsing
            if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $tool.Sha256) {
                Remove-Item $archive
                throw "$($tool.Name): SHA-256 mismatch - refusing to use the download."
            }
        }

        $zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path $archive))
        try {
            foreach ($target in $tool.Files.Keys) {
                $entry = $zip.GetEntry($tool.Files[$target])
                if (-not $entry) { throw "$($tool.Name): $($tool.Files[$target]) not found in the archive" }
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $ProjectRoot "$toolsDir\$target"), $true)
            }
        } finally { $zip.Dispose() }
    }
    Write-Host "==> Tools ready in $toolsDir" -ForegroundColor Green
}

function Find-InnoSetup {
    $command = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
}

# --- Tools -------------------------------------------------------------------
Get-Tools
if ($ToolsOnly) { return }

# --- Version / repo ------------------------------------------------------------
$version = Get-VersionField "__version__"
if ($ExpectVersion -and $ExpectVersion.TrimStart("v") -ne $version) {
    throw "Tag '$ExpectVersion' doesn't match __version__ '$version' in embertune\version.py. Release with packaging\release.ps1."
}
if ($Repo) {
    if ($Repo -notmatch '^[\w.-]+/[\w.-]+$') { throw "Repo must look like owner/name (got '$Repo')" }
    Set-VersionField "GITHUB_REPO" $Repo
}
$repository = Get-VersionField "GITHUB_REPO"
Write-Host "==> Building EmberTune $version (updates from github.com/$repository)" -ForegroundColor Cyan

# --- Python dependencies -------------------------------------------------------
if (-not $Python) {
    $Python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
}
if ($InstallDeps) {
    Invoke-Checked $Python @("-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt")
}

# --- CSS + vendored JS -------------------------------------------------------
Push-Location gui\web
try {
    if ($InstallDeps -or -not (Test-Path node_modules)) { Invoke-Checked "npm" @("ci", "--no-audit", "--no-fund") }
    Invoke-Checked "npm" @("run", "build")
} finally { Pop-Location }

# --- PyInstaller -------------------------------------------------------------
Invoke-Checked $Python @("-m", "PyInstaller", "packaging\EmberTune.spec", "--noconfirm", "--clean",
    "--distpath", "build\dist", "--workpath", "build\work")
Write-Host "==> App: build\dist\EmberTune\EmberTune.exe" -ForegroundColor Green

# --- Self-test of the built app (bundled ffmpeg, Deno, yt-dlp-ejs, Shazam core) ---
$report = Join-Path $ProjectRoot "build\self-test.txt"
Remove-Item $report -ErrorAction SilentlyContinue
$selfTest = Start-Process "build\dist\EmberTune\EmberTune.exe" -ArgumentList "--self-test", "`"$report`"" -Wait -PassThru
Get-Content $report -ErrorAction SilentlyContinue | Write-Host
if ($selfTest.ExitCode -ne 0) { throw "Self-test of the built app failed (exit code $($selfTest.ExitCode))." }

if (-not $Installer) { return }

# --- Inno Setup ----------------------------------------------------------------
if ($InstallDeps) {
    Invoke-Checked "choco" @("install", "innosetup", "--version", $InnoSetupVersion, "-y", "--no-progress", "--allow-downgrade")
}
$innoSetup = Find-InnoSetup
if (-not $innoSetup) { throw "Inno Setup 6 not found. Install it: winget install JRSoftware.InnoSetup" }

Invoke-Checked $innoSetup @("/Qp", "/DMyAppVersion=$version", "/DMyAppRepo=$repository", "packaging\installer.iss")

$setup = "build\installer\EmberTune-Setup-$version.exe"
if (-not (Test-Path $setup)) { throw "Expected installer not found: $setup" }
Write-Host "==> Installer: $setup" -ForegroundColor Green
