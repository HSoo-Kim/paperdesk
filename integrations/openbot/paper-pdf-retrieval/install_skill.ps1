<#
.SYNOPSIS
    Install or sync the paper-pdf-retrieval skill into an OpenBot agent directory and verify SHA-256 hashes.
.EXAMPLE
    .\install_skill.ps1 -AgentDir "C:\path\to\OpenBot\Agents\your-agent"
.EXAMPLE
    .\install_skill.ps1 -AgentDir "C:\path\to\OpenBot\Agents\your-agent" -Targets @(".agents\skills", ".claude\skills")
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AgentDir,

    [string[]]$Targets = @(".agents\skills", ".claude\skills")
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$SkillName = "paper-pdf-retrieval"
$SourceDir = (Resolve-Path $PSScriptRoot).Path

if (-not (Test-Path -LiteralPath $AgentDir -PathType Container)) {
    throw "Agent directory does not exist: $AgentDir"
}

$SourceFiles = Get-ChildItem -LiteralPath $SourceDir -Recurse -File | Where-Object {
    $_.FullName -notmatch "[\\/]__pycache__([\\/]|$)" -and $_.Extension -ne ".pyc"
}

foreach ($relTarget in $Targets) {
    $destRoot = Join-Path (Join-Path $AgentDir $relTarget) $SkillName
    New-Item -ItemType Directory -Force -Path $destRoot | Out-Null

    foreach ($file in $SourceFiles) {
        $relPath = $file.FullName.Substring($SourceDir.Length).TrimStart("\", "/")
        $destFile = Join-Path $destRoot $relPath
        $destParent = Split-Path -Parent $destFile
        if (-not (Test-Path -LiteralPath $destParent)) {
            New-Item -ItemType Directory -Force -Path $destParent | Out-Null
        }
        Copy-Item -LiteralPath $file.FullName -Destination $destFile -Force

        $srcHash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        $dstHash = (Get-FileHash -LiteralPath $destFile -Algorithm SHA256).Hash
        if ($srcHash -ne $dstHash) {
            throw "SHA-256 mismatch for $destFile (expected $srcHash, got $dstHash)"
        }
    }

    Write-Host "[OK] Installed and verified $($SourceFiles.Count) files -> $destRoot"
}
