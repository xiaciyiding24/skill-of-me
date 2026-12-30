<#
.SYNOPSIS
  Coffee Company Skill - Windows PowerShell sync tool
.DESCRIPTION
  Bidirectional sync between dev and runtime copies.
  Usage: .\sync.ps1 [--to-run | --from-run | --both] [--dry-run]
#>
param(
    [switch]$ToRun,
    [switch]$FromRun,
    [switch]$Both,
    [switch]$DryRun,
    [switch]$Help
)

# 源目录从脚本位置推导,避免硬编码开发机路径
$SRC_DEV = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DST_RUN = "$env:USERPROFILE\.agents\skills\coffee-company"
$BACKUP_KEEP = 5

if ($Help) {
    Get-Help $PSCommandPath -Detailed
    exit 0
}

# Default mode
if (-not $ToRun -and -not $FromRun) { $Both = $true }

$MODE = if ($Both) { "both" } elseif ($ToRun) { "to-run" } else { "from-run" }

Write-Host "Coffee-company sync  mode=$MODE  dry=$DryRun" -ForegroundColor Cyan

if (-not (Test-Path $SRC_DEV)) {
    Write-Host "ERROR: Source not found: $SRC_DEV" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $DST_RUN)) {
    New-Item -ItemType Directory -Path $DST_RUN -Force | Out-Null
}

function Backup-File {
    param($FilePath, $BaseDir)
    $rel = $FilePath.Replace($BaseDir, "").TrimStart("\")
    $ts = Get-Date -Format "yyyyMMdd-HHmmss"
    $backDir = Join-Path $SRC_DEV ".bak" (Get-Date -Format "yyyy-MM-dd")
    New-Item -ItemType Directory -Path $backDir -Force | Out-Null
    $safeName = $rel.Replace("\", "__")
    $dest = Join-Path $backDir "$safeName.$ts.bak"
    Copy-Item $FilePath $dest -Force

    # Cleanup: keep only last BACKUP_KEEP files per name pattern
    $pattern = $safeName -replace '[[\]]', '`$0'
    $backups = Get-ChildItem $backDir -Filter "$pattern.*.bak" |
               Sort-Object LastWriteTime -Descending
    if ($backups.Count -gt $BACKUP_KEEP) {
        $backups[$BACKUP_KEEP..($backups.Count - 1)] | Remove-Item -Force
    }
}

function Copy-IfNewer {
    param($From, $To, [string]$Direction)
    Get-ChildItem $From -Recurse -File |
        Where-Object { $_.FullName -notmatch '__pycache__' -and $_.Extension -ne '.pyc' } |
        ForEach-Object {
        $src = $_.FullName
        $rel = $src.Replace($From, "").TrimStart("\")
        $dst = Join-Path $To $rel
        $dstDir = Split-Path $dst -Parent
        if (-not (Test-Path $dstDir)) {
            New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
        }

        if (-not (Test-Path $dst)) {
            Write-Host "  [NEW] $rel $Direction" -ForegroundColor Cyan
            if (-not $DryRun) { Copy-Item $src $dst -Force }
        }
        elseif ((Get-Item $src).LastWriteTime -gt (Get-Item $dst).LastWriteTime) {
            Write-Host "  [UPD] $rel $Direction" -ForegroundColor Yellow
            if (-not $DryRun) {
                Backup-File -FilePath $dst -BaseDir $To
                Copy-Item $src $dst -Force
            }
        }
    }
}

switch ($MODE) {
    "to-run"   { Copy-IfNewer -From $SRC_DEV -To $DST_RUN -Direction "(D -> C)" }
    "from-run" { Copy-IfNewer -From $DST_RUN -To $SRC_DEV -Direction "(C -> D)" }
    "both"     {
        Copy-IfNewer -From $SRC_DEV -To $DST_RUN -Direction "(D -> C)"
        Copy-IfNewer -From $DST_RUN -To $SRC_DEV -Direction "(C -> D)"
    }
}

Write-Host "Sync complete: $MODE" -ForegroundColor Green
if ($DryRun) { Write-Host "DRY-RUN: no files changed" -ForegroundColor Yellow }
