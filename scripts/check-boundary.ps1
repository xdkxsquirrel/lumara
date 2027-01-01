<#
.SYNOPSIS
    Enforces declarative architectural boundary rules from .ai/boundary-rules.json.

.DESCRIPTION
    Scans configured source paths for forbidden import/include/symbol regex patterns
    so pure domain logic remains isolated from UI, web frameworks, and OS shells.

.PARAMETER ProjectRoot
    Root directory of the target repository. Defaults to the parent of scripts/.

.PARAMETER ConfigPath
    Path to the JSON boundary rules config. Defaults to <ProjectRoot>/.ai/boundary-rules.json.
#>
[CmdletBinding()]
param(
    [string]$ProjectRoot = "",
    [string]$ConfigPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Resolve repository root from this script's location when not explicitly provided.
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path $ProjectRoot).Path
}

# Resolve default boundary config path relative to the repository root.
if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $ConfigPath = Join-Path $ProjectRoot ".ai\boundary-rules.json"
}

# Fail clearly if the boundary config file does not exist.
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    Write-Error "Boundary config not found: $ConfigPath"
    exit 1
}

$config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
$violations = New-Object System.Collections.Generic.List[string]
$totalFilesChecked = 0

# Iterate through each configured architectural boundary.
foreach ($boundary in $config.boundaries) {
    # Skip explicitly disabled boundary rules.
    if ($null -ne $boundary.PSObject.Properties["enabled"] -and -not $boundary.enabled) {
        continue
    }

    $allowEmpty = $false
    if ($null -ne $boundary.PSObject.Properties["allowEmpty"]) {
        $allowEmpty = [bool]$boundary.allowEmpty
    }

    $extensions = @()
    if ($null -ne $boundary.extensions) {
        $extensions = @($boundary.extensions | ForEach-Object { $_.ToLowerInvariant() })
    }

    $matchedFiles = New-Object System.Collections.Generic.List[string]

    # Collect matching source files across all declared boundary paths.
    foreach ($relPath in $boundary.paths) {
        $fullDir = Join-Path $ProjectRoot $relPath
        if (-not (Test-Path -LiteralPath $fullDir)) {
            continue
        }

        $items = Get-ChildItem -LiteralPath $fullDir -Recurse -File -ErrorAction SilentlyContinue
        foreach ($item in $items) {
            if ($extensions.Count -eq 0 -or ($extensions -contains $item.Extension.ToLowerInvariant())) {
                $matchedFiles.Add($item.FullName)
            }
        }
    }

    # Guard against misconfigured paths unless empty directories are explicitly permitted.
    if ($matchedFiles.Count -eq 0) {
        if (-not $allowEmpty) {
            $violations.Add("[$($boundary.name)] No matching files found under configured paths: $($boundary.paths -join ', ')")
        } else {
            Write-Host "[INFO] Boundary '$($boundary.name)': no source files present yet (allowEmpty=true)."
        }
        continue
    }

    # Scan each file line-by-line against every forbidden pattern.
    foreach ($filePath in $matchedFiles) {
        $totalFilesChecked += 1
        $relFile = $filePath.Substring($ProjectRoot.Length).TrimStart('\', '/')
        # Get-Content returns no list for an empty or one-line file, so @() makes one.
        $lines = @(Get-Content -LiteralPath $filePath -Encoding UTF8)

        for ($lineIdx = 0; $lineIdx -lt $lines.Count; $lineIdx++) {
            $lineText = $lines[$lineIdx]
            foreach ($rule in $boundary.forbiddenPatterns) {
                $regexOptions = [System.Text.RegularExpressions.RegexOptions]::None
                if ($null -ne $rule.PSObject.Properties["caseInsensitive"] -and [bool]$rule.caseInsensitive) {
                    $regexOptions = [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
                }

                if ([System.Text.RegularExpressions.Regex]::IsMatch($lineText, [string]$rule.pattern, $regexOptions)) {
                    $lineNum = $lineIdx + 1
                    $violations.Add("[$($boundary.name)] ${relFile}:${lineNum} — $($rule.message) (matched /$($rule.pattern)/)")
                }
            }
        }
    }
}

# Report violations and fail closed if any boundary was breached.
if ($violations.Count -gt 0) {
    Write-Host "[FAIL] Boundary isolation check failed with $($violations.Count) violation(s):" -ForegroundColor Red
    foreach ($v in $violations) {
        Write-Host "  - $v" -ForegroundColor Red
    }
    exit 1
}

Write-Host "[PASS] Boundary isolation check passed ($totalFilesChecked file(s) scanned)." -ForegroundColor Green
exit 0
