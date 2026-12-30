# Copy the portable skill into one existing project. No host setup or model calls.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Workspace,
    [ValidateSet('Agents', 'Claude')][string]$Layout = 'Agents'
)

$ErrorActionPreference = 'Stop'
$project = Get-Item -LiteralPath $Workspace -Force
if ($project -isnot [IO.DirectoryInfo] -or ($project.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Workspace must be an existing filesystem directory, not a link or junction.'
}

$hostFolder = if ($Layout -eq 'Claude') { '.claude' } else { '.agents' }
$hostRoot = Join-Path $project.FullName $hostFolder
$skills = Join-Path $hostRoot 'skills'
$target = Join-Path $skills 'tierly'
foreach ($path in @($hostRoot, $skills)) {
    $existing = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if ($null -ne $existing -and ($existing -isnot [IO.DirectoryInfo] -or
        ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
        throw "Install path is not a plain directory: $path"
    }
}
if (Test-Path -LiteralPath $target) {
    throw "Tierly already exists at $target. Move it out of the skills directory before reinstalling."
}

$source = Join-Path $PSScriptRoot '../../skills/tierly'
$files = @('SKILL.md', 'references/config-and-routing.md', 'scripts/route.py')
foreach ($file in $files) {
    if (-not [IO.File]::Exists((Join-Path $source $file))) { throw "Missing skill file: $file" }
}

$null = [IO.Directory]::CreateDirectory($skills)
# Stage outside the discovery directory; Move fails rather than replacing an existing install.
$stage = Join-Path $hostRoot ('.tierly-' + [guid]::NewGuid())
$null = [IO.Directory]::CreateDirectory($stage)
try {
    foreach ($file in $files) {
        $copy = Join-Path $stage $file
        $null = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($copy))
        [IO.File]::Copy((Join-Path $source $file), $copy)
    }
    [IO.Directory]::Move($stage, $target)
} finally {
    if ([IO.Directory]::Exists($stage)) { [IO.Directory]::Delete($stage, $true) }
}
Write-Output $target
