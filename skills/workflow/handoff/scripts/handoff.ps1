# handoff: resolves the snapshot path for the handoff skill, under <root>/.ai/sessions/
# Usage: handoff.ps1 snap | handoff.ps1 restore [branch] | handoff.ps1 clean; output and naming rules are documented in SKILL.md
# Mirrors handoff.sh in Windows PowerShell 5.1 syntax; see handoff.sh for the parity check
Set-StrictMode -Version 2.0
$utf8 = New-Object System.Text.UTF8Encoding $false
try { [Console]::OutputEncoding = $utf8 } catch { }
function Stop-Handoff([string]$Message) { [Console]::Error.WriteLine("error: $Message"); exit 2 }
function Get-Clean([string]$Text) { $Text -creplace '[^A-Za-z0-9]', '' }

$argv = @($args)
$mode = ''
if ($argv.Count -ge 1) { $mode = [string]$argv[0] }
if ($mode -ceq 'snap') {
    if ($argv.Count -ne 1) { Stop-Handoff 'snap takes no argument' }
} elseif ($mode -ceq 'restore') {
    if ($argv.Count -gt 2) { Stop-Handoff 'restore takes at most one argument, the branch' }
} elseif ($mode -ceq 'clean') {
    if ($argv.Count -ne 1) { Stop-Handoff 'clean takes no argument' }
} else {
    Stop-Handoff 'expected snap, restore, or clean'
}
$top = git rev-parse --show-toplevel 2>$null
$inGit = ($LASTEXITCODE -eq 0) -and [bool]$top
if ($inGit) { $top = (Resolve-Path -LiteralPath $top).ProviderPath } else { $top = (Get-Location).ProviderPath }
if ($argv.Count -eq 2) { $branch = Get-Clean $argv[1] } else { $branch = Get-Clean (git symbolic-ref --short -q HEAD 2>$null) }
if (-not $branch) { $branch = 'nobranch' }
$dir = Join-Path $top '.ai\sessions'

if ($mode -ceq 'clean') {
    # deletes snapshots older than 10 days, oldest first; keeps the newest of each branch and never leaves fewer than 5
    $snaps = @()
    if (Test-Path -LiteralPath $dir -PathType Container) {
        $snaps = @(Get-ChildItem -LiteralPath $dir -Filter '*-????.md' -File | Where-Object { $_.Name -cmatch '^[A-Za-z0-9]+-[0-9]{4}\.md$' })
    }
    $newest = New-Object 'System.Collections.Generic.Dictionary[string,string]'
    foreach ($s in $snaps) {
        $b = $s.Name.Substring(0, $s.Name.Length - 8)
        if (-not $newest.ContainsKey($b) -or [string]::CompareOrdinal($s.Name, $newest[$b]) -gt 0) { $newest[$b] = $s.Name }
    }
    $limit = (Get-Date).AddDays(-10)
    $removed = 0
    foreach ($s in @($snaps | Sort-Object LastWriteTime)) {
        if ($removed -ge $snaps.Count - 5) { break }
        if ($s.LastWriteTime -ge $limit -or $newest[$s.Name.Substring(0, $s.Name.Length - 8)] -ceq $s.Name) { continue }
        Remove-Item -LiteralPath $s.FullName
        "removed $($s.FullName)"
        $removed++
    }
    "kept $($snaps.Count - $removed)"
    exit 0
}

$pattern = '^' + [regex]::Escape($branch) + '-([0-9]{4})\.md$'
$last = $null
$lastNumber = -1
if (Test-Path -LiteralPath $dir -PathType Container) {
    foreach ($f in Get-ChildItem -LiteralPath $dir -Filter "$branch-*.md" -File) {
        if ($f.Name -cmatch $pattern -and [int]$Matches[1] -gt $lastNumber) { $lastNumber = [int]$Matches[1]; $last = $f.FullName }
    }
}

if ($mode -ceq 'restore') {
    if (-not $last) { Stop-Handoff "no handoff for branch $branch in $dir" }
    $last
    exit 0
}

$next = $lastNumber + 1
if ($next -gt 9999) { Stop-Handoff "no free number left: $(Join-Path $dir "$branch-9999.md") already exists" }
$null = [IO.Directory]::CreateDirectory($dir)
$ignore = Join-Path $top '.ai\.gitignore'
if ($inGit -and -not (Test-Path -LiteralPath $ignore)) { [IO.File]::WriteAllText($ignore, "*`n") }
Join-Path $dir ('{0}-{1:D4}.md' -f $branch, $next)
if ($inGit) {
    $null = git -C $top check-ignore -q .ai/sessions/probe.md 2>$null
    if ($LASTEXITCODE -ne 0) { [Console]::Error.WriteLine("warning: the existing $ignore does not make Git ignore .ai/sessions/") }
}
