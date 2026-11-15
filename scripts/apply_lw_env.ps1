# Apply T9 LW_* block into .env.example (ASCII-only on purpose: PS 5.1 safe).
# Run: right-click scripts\apply_lw_env.bat , or in PowerShell:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\apply_lw_env.ps1
$ErrorActionPreference = 'Stop'

$root      = Split-Path -Parent $PSScriptRoot
$envFile   = Join-Path $root '.env.example'
$blockFile = Join-Path $PSScriptRoot 'lw_env_block.txt'
$docFile   = Join-Path $root 'docs\lightweight_env.md'
$statusFile= Join-Path $PSScriptRoot 'lw_doc_status.txt'

function Read-Utf8([string]$p) {
    return [System.IO.File]::ReadAllText($p, (New-Object System.Text.UTF8Encoding($false)))
}
function Write-Utf8([string]$p, [string]$t) {
    [System.IO.File]::WriteAllText($p, $t, (New-Object System.Text.UTF8Encoding($false)))
}

if (-not (Test-Path $envFile))   { throw "missing: $envFile" }
if (-not (Test-Path $blockFile)) { throw "missing: $blockFile" }

$existing = Read-Utf8 $envFile
$already  = $existing.Contains('LW_ROUTING_ENABLED')

if (-not $already) {
    # normalize block line endings to CRLF, keep content byte-for-byte otherwise
    $block = (Read-Utf8 $blockFile) -replace "`r`n", "`n" -replace "`n", "`r`n"
    if (-not $block.EndsWith("`r`n")) { $block += "`r`n" }

    # step 2: make sure the existing last line is terminated (content untouched)
    $bytes  = [System.IO.File]::ReadAllBytes($envFile)
    $prefix = ''
    if ($bytes.Length -gt 0 -and $bytes[$bytes.Length - 1] -ne 10) { $prefix = "`r`n" }

    $add = [System.Text.Encoding]::UTF8.GetBytes($prefix + $block)
    $fs  = [System.IO.File]::Open($envFile, 'Append', 'Write')
    try { $fs.Write($add, 0, $add.Length) } finally { $fs.Dispose() }
    Write-Host 'STEP 1/2 OK: trailing newline fixed, 18 lines appended'
} else {
    Write-Host 'STEP 1/2 SKIP: LW_ block already present, nothing appended'
}

$after    = Read-Utf8 $envFile
$keyCount = ([regex]::Matches($after, '(?m)^# LW_[A-Z0-9_]+=')).Count
$tailOk   = $after.TrimEnd("`r", "`n").EndsWith('# LW_STREAM_CHUNK_MAX_CHARS=120')
$endsNl   = $after.EndsWith("`n")
Write-Host ("CHECK keys={0} tail={1} endsWithNewline={2}" -f $keyCount, $tailOk, $endsNl)

if ($keyCount -eq 16 -and $tailOk -and $endsNl) {
    $doc    = Read-Utf8 $docFile
    $marker = [string][char]0x2B1C
    if ($doc.Contains($marker)) {
        $nl     = if ($doc.Contains("`r`n")) { "`r`n" } else { "`n" }
        $lines  = $doc -split "`r?`n"
        $status = (Read-Utf8 $statusFile).Trim()
        for ($i = 0; $i -lt $lines.Length; $i++) {
            if ($lines[$i].Contains($marker)) { $lines[$i] = $status; break }
        }
        Write-Utf8 $docFile ($lines -join $nl)
        Write-Host 'STEP 3 OK: docs/lightweight_env.md status updated'
    } else {
        Write-Host 'STEP 3 SKIP: status marker not found (already updated?)'
    }
    Write-Host ''
    Write-Host 'RESULT: OK'
} else {
    Write-Host ''
    Write-Host 'RESULT: FAILED - do not edit anything else, report the CHECK line'
}
