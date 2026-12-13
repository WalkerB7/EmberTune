<#
.SYNOPSIS
  Publishes a new EmberTune version: bumps embertune\version.py, commits,
  tags v<version> and pushes. GitHub Actions then builds the installer and
  creates the GitHub Release; installed apps offer it as an update.

.EXAMPLE
  .\packaging\release.ps1 1.2.0
#>
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Version,  # e.g. 1.2.0
    [switch]$Yes                                                     # skip the confirmation
)

$ErrorActionPreference = "Stop"
. "$PSScriptRoot\common.ps1"
Set-Location $ProjectRoot

function Invoke-Git([string[]]$Arguments) {
    $ErrorActionPreference = "Continue"
    $output = & git @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) { throw "git $Arguments failed:`n$output" }
    return $output
}

# --- Checks ------------------------------------------------------------------
$Version = $Version.TrimStart("v")
if (-not (Test-SemanticVersion $Version)) { throw "Version must look like 1.2.3 (got '$Version')" }
$tag = "v$Version"

$current = Get-VersionField "__version__"
if ([version]$Version -le [version]$current) {
    throw "New version $Version must be higher than the current $current."
}
if (Invoke-Git @("status", "--porcelain")) {
    throw "You have uncommitted changes. Commit or stash them first, so the release contains exactly what's in git."
}
if (Invoke-Git @("tag", "--list", $tag)) { throw "Tag $tag already exists." }
$remote = Invoke-Git @("remote", "get-url", "origin")
$branch = Invoke-Git @("rev-parse", "--abbrev-ref", "HEAD")

Write-Host "Release EmberTune $current -> $Version"
Write-Host "  branch: $branch   remote: $remote"
if (-not $Yes) {
    $answer = Read-Host "Commit, tag $tag and push? [y/N]"
    if ($answer -notmatch '^(y|yes|a|ano)$') { Write-Host "Cancelled."; return }
}

# --- Bump, commit, tag, push -------------------------------------------------
Set-VersionField "__version__" $Version
Invoke-Git @("add", $VersionFile) | Out-Null
Invoke-Git @("commit", "-m", "Release $Version") | Out-Null
Invoke-Git @("tag", "-a", $tag, "-m", "EmberTune $Version") | Out-Null
Invoke-Git @("push", "origin", $branch) | Out-Null
Invoke-Git @("push", "origin", $tag) | Out-Null

$repositoryUrl = ($remote -replace '\.git$', '') -replace '^git@github\.com:', 'https://github.com/'
Write-Host "==> Pushed $tag. GitHub is building the release: $repositoryUrl/actions" -ForegroundColor Green
