<#
.SYNOPSIS
    Install or restore the SCI skills. Requires Python 3.9+.
.EXAMPLE
    .\install.ps1 -Target project -ProjectDir "D:\My Paper" -DryRun
.EXAMPLE
    .\install.ps1 -Target codex -Restore <backup-id>
#>
param(
    [ValidateSet("both", "antigravity", "codex", "project")]
    [string]$Target = "both",
    [string]$ProjectDir = "",
    [switch]$DryRun,
    [string]$Restore,
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$parameters = @((Join-Path $PSScriptRoot "installer.py"), "--target", $Target.ToLowerInvariant())
if ($PSBoundParameters.ContainsKey("ProjectDir")) {
    if ([string]::IsNullOrWhiteSpace($ProjectDir)) { throw "Missing project directory" }
    $parameters += @("--project-dir", $ProjectDir)
}
if ($DryRun) { $parameters += "--dry-run" }
if ($PSBoundParameters.ContainsKey("Restore")) {
    if ([string]::IsNullOrWhiteSpace($Restore)) { throw "Missing backup ID" }
    $parameters += @("--restore", $Restore)
}
& $Python -X utf8 @parameters
if ($LASTEXITCODE -ne 0) { throw "Skill installation failed ($LASTEXITCODE)." }
