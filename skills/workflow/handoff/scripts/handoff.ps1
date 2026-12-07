# handoff: resolves the snapshot path for the handoff skill, under <root>/.ai/sessions/
# Usage: handoff.ps1 snap[:tag] | handoff.ps1 restore[:tag] [branch] | handoff.ps1 clean; output and naming rules are documented in SKILL.md
# Mirrors handoff.sh in Windows PowerShell 5.1 syntax; see handoff.sh for the parity check
Set-StrictMode -Version 2.0
$utf8 = New-Object System.Text.UTF8Encoding $false
try { [Console]::OutputEncoding = $utf8 } catch { }
function Stop-Handoff([string]$Message) { [Console]::Error.WriteLine("error: $Message"); exit 2 }
function Get-Clean([string]$Text) { $Text -creplace '[^A-Za-z0-9]', '' }
# <branch>-<nnnn>[-<tag>].md; groups: 1 branch, 2 number, 3 tag
$snapName = '^([A-Za-z0-9]+)-([0-9]{4})(?:-([a-z0-9]{1,32}))?\.md$'

$argv = @($args)
$word = ''
if ($argv.Count -ge 1) { $word = [string]$argv[0] }
$mode, $tag = $word -split ':', 2
if ($null -eq $tag) { $tag = '' }
elseif ($tag -cnotmatch '^[A-Za-z0-9]{1,32}$') { Stop-Handoff 'a tag is 1 to 32 letters or digits' }
else { $tag = $tag.ToLowerInvariant() }
if ($mode -ceq 'snap') {
    if ($argv.Count -ne 1) { Stop-Handoff 'snap takes no argument' }
} elseif ($mode -ceq 'restore') {
    if ($argv.Count -gt 2) { Stop-Handoff 'restore takes at most one argument, the branch' }
} elseif ($mode -ceq 'clean') {
    if ($argv.Count -ne 1) { Stop-Handoff 'clean takes no argument' }
    if ($tag) { Stop-Handoff 'clean takes no tag' }
} else {
    Stop-Handoff 'expected snap, restore, or clean'
}
$top = git rev-parse --show-toplevel 2>$null
$inGit = ($LASTEXITCODE -eq 0) -and [bool]$top
if ($inGit) { $top = (Resolve-Path -LiteralPath $top).ProviderPath } else { $top = (Get-Location).ProviderPath }
if ($argv.Count -eq 2) { $branch = Get-Clean $argv[1] } else { $branch = Get-Clean (git symbolic-ref --short -q HEAD 2>$null) }
if (-not $branch) { $branch = 'nobranch' }
$dir = Join-Path $top '.ai\sessions'
$files = @()
if (Test-Path -LiteralPath $dir -PathType Container) {
    $files = @(Get-ChildItem -LiteralPath $dir -Filter '*.md' -File | Where-Object { $_.Name -cmatch $snapName })
}

if ($mode -ceq 'clean') {
    # deletes snapshots older than 10 days, oldest first; keeps the newest of each branch and tag pair and never leaves fewer than 5
    $newest = New-Object 'System.Collections.Generic.Dictionary[string,string]'
    $key = @{}
    foreach ($s in $files) {
        $null = $s.Name -cmatch $snapName
        $k = "$($Matches[1])-$($Matches[3])"
        $key[$s.Name] = $k
        if (-not $newest.ContainsKey($k) -or [string]::CompareOrdinal($s.Name, $newest[$k]) -gt 0) { $newest[$k] = $s.Name }
    }
    $limit = (Get-Date).AddDays(-10)
    $removed = 0
    foreach ($s in @($files | Sort-Object LastWriteTime)) {
        if ($removed -ge $files.Count - 5) { break }
        if ($s.LastWriteTime -ge $limit -or $newest[$key[$s.Name]] -ceq $s.Name) { continue }
        Remove-Item -LiteralPath $s.FullName
        "removed $($s.FullName)"
        $removed++
    }
    "kept $($files.Count - $removed)"
    exit 0
}

# lastNumber: highest number of the branch over every tag; found: highest-numbered snapshot that matches the tag, any tag when none is given
$lastNumber = -1
$foundNumber = -1
$found = $null
foreach ($f in $files) {
    $null = $f.Name -cmatch $snapName
    if ($Matches[1] -cne $branch) { continue }
    $n = [int]$Matches[2]
    if ($n -gt $lastNumber) { $lastNumber = $n }
    if ($n -gt $foundNumber -and (-not $tag -or $Matches[3] -ceq $tag)) { $foundNumber = $n; $found = $f.FullName }
}

if ($mode -ceq 'restore') {
    if (-not $found) {
        if ($tag) { Stop-Handoff "no handoff for branch $branch with tag $tag in $dir" }
        Stop-Handoff "no handoff for branch $branch in $dir"
    }
    $found
    exit 0
}

$next = $lastNumber + 1
if ($next -gt 9999) { Stop-Handoff "no free number left: branch $branch already reached 9999 in $dir" }
$suffix = ''
if ($tag) { $suffix = "-$tag" }
$null = [IO.Directory]::CreateDirectory($dir)
$ignore = Join-Path $top '.ai\.gitignore'
if ($inGit -and -not (Test-Path -LiteralPath $ignore)) { [IO.File]::WriteAllText($ignore, "*`n") }
Join-Path $dir ('{0}-{1:D4}{2}.md' -f $branch, $next, $suffix)
if ($inGit) {
    $null = git -C $top check-ignore -q .ai/sessions/probe.md 2>$null
    if ($LASTEXITCODE -ne 0) { [Console]::Error.WriteLine("warning: the existing $ignore does not make Git ignore .ai/sessions/") }
}
