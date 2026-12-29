<#
.SYNOPSIS
    One-click installer for sci-research-skills on Windows.
.DESCRIPTION
    Copies the 4 skills into Antigravity (~/.gemini/config/skills),
    Codex (~/.codex/skills), both (default), or a specific project (.agents/skills).
.EXAMPLE
    .\install.ps1
    .\install.ps1 -Target antigravity
    .\install.ps1 -Target codex
    .\install.ps1 -Target project -ProjectDir "D:\MyPaper"
#>
param(
    [ValidateSet("both", "antigravity", "codex", "project")]
    [string]$Target = "both",

    [string]$ProjectDir = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $RepoRoot "skills"
$SkillNames = @(
    "sci-research-pipeline",
    "my-sci-paper",
    "sci-method-figures",
    "codex-architect-loop"
)

if (-not (Test-Path $SkillsSrc)) {
    throw "Cannot find skills directory at: $SkillsSrc"
}

$Destinations = @()
switch ($Target) {
    "antigravity" {
        $Destinations += (Join-Path $HOME ".gemini\config\skills")
    }
    "codex" {
        $Destinations += (Join-Path $HOME ".codex\skills")
    }
    "both" {
        $Destinations += (Join-Path $HOME ".gemini\config\skills")
        $Destinations += (Join-Path $HOME ".codex\skills")
    }
    "project" {
        if ([string]::IsNullOrWhiteSpace($ProjectDir)) {
            throw "When using -Target project, please provide -ProjectDir <path>."
        }
        $Destinations += (Join-Path $ProjectDir ".agents\skills")
    }
}

foreach ($dest in $Destinations) {
    if (-not (Test-Path $dest)) {
        New-Item -ItemType Directory -Path $dest -Force | Out-Null
    }
    Write-Host "Installing skills to: $dest" -ForegroundColor Cyan
    foreach ($name in $SkillNames) {
        $srcPath = Join-Path $SkillsSrc $name
        $dstPath = Join-Path $dest $name
        if (Test-Path $dstPath) {
            Remove-Item -Path $dstPath -Recurse -Force
        }
        Copy-Item -Path $srcPath -Destination $dstPath -Recurse -Force
        Write-Host "  [OK] $name" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "Done! Restart or start a new conversation in Antigravity / Codex to use the installed skills." -ForegroundColor Yellow
Write-Host "Optional: copy skills\sci-research-pipeline\templates\SCI_AGENTS.md to your paper repo as AGENTS.md." -ForegroundColor Gray
