# Helpers shared by build.ps1, release.ps1 and the update-ytdlp workflow.
# Dot-source it: . "$PSScriptRoot\common.ps1"

$ProjectRoot = Split-Path $PSScriptRoot -Parent
$VersionFile = Join-Path $ProjectRoot "embertune\version.py"
$RequirementsFile = Join-Path $ProjectRoot "requirements.txt"

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    # Judge native tools by exit code only - Windows PowerShell 5.1 would otherwise
    # turn harmless stderr output (warnings, progress) into terminating errors.
    $ErrorActionPreference = "Continue"
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "'$Executable $Arguments' failed with exit code $LASTEXITCODE" }
}

function Write-Utf8File([string]$Path, [string]$Text) {
    [IO.File]::WriteAllText($Path, $Text, [Text.UTF8Encoding]::new($false))
}

# The version.py patterns have no end-of-line anchor: on a Windows checkout the
# lines end with CRLF, and "$" doesn't match before "\r".
function Get-VersionField([string]$Name) {
    $match = [regex]::Match((Get-Content $VersionFile -Raw -Encoding UTF8), "(?m)^$Name = `"([^`"]+)`"")
    if (-not $match.Success) { throw "Couldn't read $Name from $VersionFile" }
    return $match.Groups[1].Value
}

function Set-VersionField([string]$Name, [string]$Value) {
    $text = (Get-Content $VersionFile -Raw -Encoding UTF8) -replace "(?m)^$Name = `"[^`"]*`"", "$Name = `"$Value`""
    Write-Utf8File $VersionFile $text
}

function Test-SemanticVersion([string]$Version) {
    return $Version -match '^\d+\.\d+\.\d+$'
}
