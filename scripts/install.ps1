<#
.SYNOPSIS
    Links Cline global rules and skills from this repository into the places
    Cline reads them from, so edits happen once (in git) and never get copied by hand.

.DESCRIPTION
    Default target locations:
      rules  : <MyDocuments>\Cline\Rules
      skills : %USERPROFILE%\.cline\skills\<skill-name>

    Junction mode (default) makes those paths point at the repository folders.
    Copy mode copies the files instead (use -Check later to detect drift).

.PARAMETER RepoPath
    Repository root. Defaults to the parent folder of this script.

.PARAMETER Mode
    Junction (default) or Copy.

.PARAMETER RulesTarget
    Where global rules are linked to. Default: <MyDocuments>\Cline\Rules.

.PARAMETER SkillsRoot
    Where global skills are linked to. Default: %USERPROFILE%\.cline\skills.

.PARAMETER Check
    Dry run: report the current state, change nothing. Exit code 1 if action is needed.

.PARAMETER Uninstall
    Remove the links created earlier and restore the newest *.bak-<stamp> backup.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Check

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Mode Copy

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -Uninstall
#>
#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$RepoPath = '',
    [ValidateSet('Junction', 'Copy')]
    [string]$Mode = 'Junction',
    [string]$RulesTarget = '',
    [string]$SkillsRoot = '',
    [switch]$Check,
    [switch]$Uninstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$script:Results = New-Object System.Collections.ArrayList

if (-not $RepoPath) {
    # $PSScriptRoot is empty while parameters are being bound, so resolve it here.
    $scriptDir = $PSScriptRoot
    if (-not $scriptDir) { $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path }
    if (-not $scriptDir) { throw 'Cannot detect script folder. Pass -RepoPath <path> explicitly.' }
    $RepoPath = Split-Path -Parent $scriptDir
}

# ---------- basic helpers ----------

function Add-Result {
    param([string]$Kind, [string]$Name, [string]$State, [string]$Detail)
    [void]$script:Results.Add([pscustomobject]@{
        Kind   = $Kind
        Name   = $Name
        State  = $State
        Detail = $Detail
    })
}

function Get-NormalPath {
    param([string]$Path)
    if (-not $Path) { return $null }
    $clean = $Path -replace '^\\\\\?\\', ''
    try {
        return [System.IO.Path]::GetFullPath($clean).TrimEnd('\', '/')
    } catch {
        return $clean
    }
}

function Get-LinkInfo {
    param([string]$Path)
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if (-not $item) { return $null }
    $linkType = $null
    $target = $null
    if ($item.PSObject.Properties['LinkType'] -and $item.LinkType) { $linkType = [string]$item.LinkType }
    if ($item.PSObject.Properties['Target'] -and $item.Target) { $target = (@($item.Target))[0] }
    return [pscustomobject]@{
        LinkType = $linkType
        Target   = $target
        IsDir    = [bool]$item.PSIsContainer
    }
}

function Test-LinkPointsTo {
    param([string]$Path, [string]$Expected)
    $info = Get-LinkInfo -Path $Path
    if (-not $info -or -not $info.LinkType -or -not $info.Target) { return $false }
    return ((Get-NormalPath $info.Target) -eq (Get-NormalPath $Expected))
}

function Remove-LinkOnly {
    param([string]$Path)
    # Directory.Delete(..., $false) removes the reparse point itself, never the target.
    if (-not $Path) { return }
    try {
        [System.IO.Directory]::Delete($Path, $false)
    } catch [System.IO.DirectoryNotFoundException] {
        # link already gone (removed by hand or by another run)
    }
}

function Backup-Path {
    param([string]$Path)
    $backup = "$Path.bak-$Stamp"
    $n = 2
    while (Test-Path -LiteralPath $backup) {
        $backup = "$Path.bak-$Stamp-$n"
        $n++
    }
    Rename-Item -LiteralPath $Path -NewName (Split-Path -Leaf $backup)
    return $backup
}

function Restore-LatestBackup {
    param([string]$Path)
    $parent = Split-Path -Parent $Path
    $leaf = Split-Path -Leaf $Path
    if (-not (Test-Path -LiteralPath $parent)) { return $null }
    $backup = Get-ChildItem -LiteralPath $parent -Directory -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like "$leaf.bak-*" } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $backup) { return $null }
    Rename-Item -LiteralPath $backup.FullName -NewName $leaf
    return $backup.FullName
}


function Get-TreeHashes {
    param([string]$Root)
    $map = @{}
    if (-not (Test-Path -LiteralPath $Root)) { return $map }
    Get-ChildItem -LiteralPath $Root -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
        $relative = $_.FullName.Substring($Root.Length).TrimStart('\')
        if ($relative -like '*__pycache__*') { return }
        $map[$relative] = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }
    return $map
}

function Copy-Tree {
    param([string]$Source, [string]$Destination)
    if (-not (Test-Path -LiteralPath $Destination)) {
        New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    }
    Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
        if ($_.Name -eq '__pycache__') { return }
        $child = Join-Path $Destination $_.Name
        if ($_.PSIsContainer) { Copy-Tree -Source $_.FullName -Destination $child }
        else { Copy-Item -LiteralPath $_.FullName -Destination $child -Force }
    }
}

function Get-TreeDiff {
    param([string]$Source, [string]$Destination, [switch]$IgnoreExtra)
    $sourceMap = Get-TreeHashes -Root $Source
    $destMap = Get-TreeHashes -Root $Destination
    $diff = New-Object System.Collections.ArrayList
    foreach ($key in $sourceMap.Keys) {
        if (-not $destMap.ContainsKey($key)) { [void]$diff.Add("missing $key") }
        elseif ($sourceMap[$key] -ne $destMap[$key]) { [void]$diff.Add("changed $key") }
    }
    if (-not $IgnoreExtra) {
        foreach ($key in $destMap.Keys) {
            if (-not $sourceMap.ContainsKey($key)) { [void]$diff.Add("extra $key") }
        }
    }
    return $diff
}

# ---------- install / check ----------

function Install-LinkedPath {
    param([string]$Kind, [string]$Link, [string]$Target)

    if (-not (Test-Path -LiteralPath $Target)) {
        Add-Result $Kind $Link 'ERROR' "source folder missing: $Target"
        return
    }

    $exists = Test-Path -LiteralPath $Link
    $info = Get-LinkInfo -Path $Link

    if ($info -and $info.LinkType) {
        if ($exists -and (Test-LinkPointsTo -Path $Link -Expected $Target)) {
            Add-Result $Kind $Link 'OK' 'already linked to repository'
            return
        }
        $was = if ($info.Target) { $info.Target } else { '?' }
        if ($Check) {
            if ($exists) { Add-Result $Kind $Link 'STALE' "link points to $was" }
            else { Add-Result $Kind $Link 'BROKEN' "link points to missing path $was" }
            return
        }
        Remove-LinkOnly -Path $Link
        Add-Result $Kind $Link 'RELINKED' "old link pointed to $was"
    } elseif ($exists) {
        if ($Check) {
            Add-Result $Kind $Link 'NOT-LINK' 'real folder: would be backed up and linked'
            return
        }
        $backup = Backup-Path -Path $Link
        Add-Result $Kind $Link 'BACKUP' "saved as $(Split-Path -Leaf $backup)"
    }

    $parent = Split-Path -Parent $Link
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    New-Item -ItemType Junction -Path $Link -Target $Target | Out-Null
    Add-Result $Kind $Link 'LINK' "-> $Target"
}

function Install-CopiedPath {
    param([string]$Kind, [string]$Destination, [string]$Source, [switch]$IgnoreExtra)

    if (Test-Path -LiteralPath $Destination) {
        $info = Get-LinkInfo -Path $Destination
        if ($info -and $info.LinkType) {
            if ($Check) {
                Add-Result $Kind $Destination 'STALE' "link to $($info.Target), copy mode needs a real folder"
                return
            }
            Remove-LinkOnly -Path $Destination
            Add-Result $Kind $Destination 'UNLINKED' "link to $($info.Target) removed"
        }
    }

    if (-not (Test-Path -LiteralPath $Destination)) {
        if ($Check) { Add-Result $Kind $Destination 'MISSING' 'folder not found'; return }
        Copy-Tree -Source $Source -Destination $Destination
        Add-Result $Kind $Destination 'COPIED' 'created from repository'
        return
    }

    $diff = @(Get-TreeDiff -Source $Source -Destination $Destination -IgnoreExtra:$IgnoreExtra)
    if ($diff.Count -eq 0) {
        Add-Result $Kind $Destination 'OK' 'identical to repository'
        return
    }
    if ($Check) {
        $preview = ($diff | Select-Object -First 5) -join '; '
        Add-Result $Kind $Destination 'DIFF' ("{0} difference(s): {1}" -f $diff.Count, $preview)
        return
    }
    Copy-Tree -Source $Source -Destination $Destination
    Add-Result $Kind $Destination 'COPIED' ("{0} difference(s) synced" -f $diff.Count)
}

# ---------- main ----------

$RepoPath = Get-NormalPath $RepoPath
$repoReady = (Test-Path -LiteralPath (Join-Path $RepoPath 'rules')) -and (Test-Path -LiteralPath (Join-Path $RepoPath 'skills'))
if (-not $repoReady) {
    throw "Repository not found at '$RepoPath' (expected rules\ and skills\). Pass -RepoPath <path>."
}

$rulesSource  = Join-Path $RepoPath 'rules'
$skillsSource = Join-Path $RepoPath 'skills'
if (-not $RulesTarget) { $RulesTarget = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Cline\Rules' }
if (-not $SkillsRoot) { $SkillsRoot = Join-Path $env:USERPROFILE '.cline\skills' }
$rulesTarget  = $RulesTarget
$skillsRoot   = $SkillsRoot

$skillNames = @(Get-ChildItem -LiteralPath $skillsSource -Directory |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md') } |
    ForEach-Object { $_.Name } | Sort-Object)

if ($Check) { $modeLabel = 'CHECK ONLY - nothing will be changed' }
elseif ($Uninstall) { $modeLabel = 'UNINSTALL' }
else { $modeLabel = "MODE=$Mode" }

Write-Host ''
Write-Host "ClineSkillset / $modeLabel" -ForegroundColor Cyan
Write-Host "  repository : $RepoPath"
Write-Host "  rules      : $rulesTarget"
Write-Host "  skills     : $skillsRoot  ($($skillNames.Count) skill(s))"
Write-Host ''

$pairs = @([pscustomobject]@{ Kind = 'rules'; Link = $rulesTarget; Target = $rulesSource })
foreach ($skill in $skillNames) {
    $pairs += [pscustomobject]@{
        Kind   = 'skill'
        Link   = (Join-Path $skillsRoot $skill)
        Target = (Join-Path $skillsSource $skill)
    }
}

if ($Uninstall) {
    foreach ($pair in $pairs) {
        $info = Get-LinkInfo -Path $pair.Link
        if ($info -and $info.LinkType) {
            $old = $info.Target
            Remove-LinkOnly -Path $pair.Link
            $restored = Restore-LatestBackup -Path $pair.Link
            if ($restored) { Add-Result $pair.Kind $pair.Link 'RESTORED' "backup $(Split-Path -Leaf $restored) is back" }
            else { Add-Result $pair.Kind $pair.Link 'UNLINKED' "link to $old removed, no backup found" }
        } elseif (Test-Path -LiteralPath $pair.Link) {
            Add-Result $pair.Kind $pair.Link 'SKIPPED' 'real folder, not a link - left untouched'
        } else {
            Add-Result $pair.Kind $pair.Link 'MISSING' 'nothing to remove'
        }
    }
} elseif ($Mode -eq 'Junction') {
    Install-LinkedPath -Kind 'rules' -Link $rulesTarget -Target $rulesSource
    foreach ($pair in $pairs | Where-Object { $_.Kind -eq 'skill' }) {
        Install-LinkedPath -Kind $pair.Kind -Link $pair.Link -Target $pair.Target
    }
} else {
    Install-CopiedPath -Kind 'rules' -Destination $rulesTarget -Source $rulesSource -IgnoreExtra
    foreach ($pair in $pairs | Where-Object { $_.Kind -eq 'skill' }) {
        Install-CopiedPath -Kind $pair.Kind -Destination $pair.Link -Source $pair.Target
    }
}

# ---------- report ----------

foreach ($r in $script:Results) {
    $color = switch ($r.State) {
        'OK'       { 'Green' }
        'LINK'     { 'Green' }
        'COPIED'   { 'Green' }
        'RESTORED' { 'Green' }
        'BACKUP'   { 'DarkYellow' }
        'RELINKED' { 'DarkYellow' }
        'UNLINKED' { 'DarkYellow' }
        'SKIPPED'  { 'DarkGray' }
        'MISSING'  { 'Yellow' }
        'NOT-LINK' { 'Yellow' }
        'STALE'    { 'Yellow' }
        'DIFF'     { 'Yellow' }
        'BROKEN'   { 'Red' }
        'ERROR'    { 'Red' }
        default    { 'White' }
    }
    Write-Host ("  [{0,-8}] {1}" -f $r.State, $r.Name) -ForegroundColor $color
    if ($r.Detail) { Write-Host ("             {0}" -f $r.Detail) -ForegroundColor DarkGray }
}

$problems = @($script:Results | Where-Object { $_.State -in @('MISSING', 'NOT-LINK', 'STALE', 'DIFF', 'BROKEN', 'ERROR') })
Write-Host ''
if ($problems.Count -gt 0) {
    if ($Check) {
        Write-Host ("Result: {0} place(s) need attention. Run the script without -Check to fix." -f $problems.Count) -ForegroundColor Yellow
        exit 1
    }
    Write-Host ("Result: {0} problem(s) above." -f $problems.Count) -ForegroundColor Yellow
    exit 2
}

Write-Host 'Result: everything is in place. Restart the Cline window to pick up rules and skills.' -ForegroundColor Green
exit 0

