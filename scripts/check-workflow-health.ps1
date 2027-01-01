<#
.SYNOPSIS
    Validates AI workflow repository files, configs, skill frontmatter, and rule budgets.

.DESCRIPTION
    Checks required workflow files, verifies CLAUDE.md imports @AGENTS.md, checks AGENTS.md
    fits within the 24,000-byte per-file rule limit, validates JSON files, verifies skill
    frontmatter, validates docs/memory/INDEX.md links, and optionally fails on unreplaced
    template placeholders when -Strict is passed.

.PARAMETER ProjectRoot
    Root directory of the target repository. Defaults to the parent of scripts/.

.PARAMETER Strict
    When set, fails if unreplaced {{PLACEHOLDER}} tokens remain in AGENTS.md or PROGRESS.md.
#>
[CmdletBinding()]
param(
    [string]$ProjectRoot = "",
    [switch]$Strict
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Antigravity truncates single rule files beyond 24,000 bytes; keep AGENTS.md under this cap.
$MaxRuleFileBytes = 24000

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path $ProjectRoot).Path
}

$errors = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

$requiredFiles = @(
    "AGENTS.md",
    "CLAUDE.md",
    "PROGRESS.md",
    ".ai\boundary-rules.json",
    ".github\ISSUE_TEMPLATE\agent-task.md",
    ".github\PULL_REQUEST_TEMPLATE.md",
    "tasks\_TEMPLATE.md",
    "docs\memory\INDEX.md",
    "docs\memory\_TEMPLATE.md",
    "docs\adr\0000-template.md",
    "docs\HANDOFF_TEMPLATE.md"
)

# 1. Confirm all canonical workflow state files and templates exist.
foreach ($rel in $requiredFiles) {
    $full = Join-Path $ProjectRoot $rel
    if (-not (Test-Path -LiteralPath $full)) {
        $errors.Add("Missing required workflow file: $rel")
    }
}

# 2. Verify CLAUDE.md delegates cleanly to AGENTS.md without drift.
$claudePath = Join-Path $ProjectRoot "CLAUDE.md"
if (Test-Path -LiteralPath $claudePath) {
    $claudeText = (Get-Content -LiteralPath $claudePath -Raw -Encoding UTF8).Trim()
    if ($claudeText -notmatch '(?m)^@AGENTS\.md$') {
        $errors.Add("CLAUDE.md must import @AGENTS.md to prevent rule drift.")
    }
}

# 3. Verify AGENTS.md stays within the 24,000-byte per-file rule cap.
$agentsPath = Join-Path $ProjectRoot "AGENTS.md"
if (Test-Path -LiteralPath $agentsPath) {
    $agentsBytes = (Get-Item -LiteralPath $agentsPath).Length
    if ($agentsBytes -gt $MaxRuleFileBytes) {
        $errors.Add("AGENTS.md is $agentsBytes bytes, exceeding the $MaxRuleFileBytes-byte rule limit. Move bulky details into .agents/skills/ or docs/.")
    } else {
        Write-Host "[INFO] AGENTS.md size: $agentsBytes / $MaxRuleFileBytes bytes."
    }
}

# 4. Validate JSON configuration files parse cleanly.
$jsonFiles = @(
    ".ai\boundary-rules.json",
    ".agents\hooks.example.json",
    ".agents\hooks.json",
    ".claude\launch.example.json"
)
foreach ($rel in $jsonFiles) {
    $full = Join-Path $ProjectRoot $rel
    if (Test-Path -LiteralPath $full) {
        try {
            $null = Get-Content -LiteralPath $full -Raw -Encoding UTF8 | ConvertFrom-Json
        } catch {
            $errors.Add("Invalid JSON in ${rel}: $($_.Exception.Message)")
        }
    }
}

# 5. Validate every SKILL.md under .agents/skills/ contains YAML frontmatter with name and description.
$skillsRoot = Join-Path $ProjectRoot ".agents\skills"
if (Test-Path -LiteralPath $skillsRoot) {
    $skillFiles = Get-ChildItem -LiteralPath $skillsRoot -Recurse -Filter "SKILL.md" -File
    foreach ($skillFile in $skillFiles) {
        $rel = $skillFile.FullName.Substring($ProjectRoot.Length).TrimStart('\', '/')
        $content = Get-Content -LiteralPath $skillFile.FullName -Raw -Encoding UTF8
        if ($content -notmatch '(?s)^---\r?\n.*?\r?\n---') {
            $errors.Add("Skill missing YAML frontmatter block: $rel")
            continue
        }
        $frontmatter = ($content -split '(?m)^---\r?$', 3)[1]
        if ($frontmatter -notmatch '(?m)^name:\s*[a-z0-9][a-z0-9-]*\s*$') {
            $errors.Add("Skill frontmatter missing lowercase hyphenated 'name': $rel")
        }
        if ($frontmatter -notmatch '(?m)^description:\s*\S+') {
            $errors.Add("Skill frontmatter missing 'description': $rel")
        }
    }
}

# 6. Verify every markdown file link inside docs/memory/INDEX.md resolves to an existing note.
$memoryIndex = Join-Path $ProjectRoot "docs\memory\INDEX.md"
if (Test-Path -LiteralPath $memoryIndex) {
    $memoryDir = Split-Path -Parent $memoryIndex
    $indexContent = Get-Content -LiteralPath $memoryIndex -Raw -Encoding UTF8
    # Strip HTML comments so template examples inside comments do not trigger false failures.
    $indexWithoutComments = [System.Text.RegularExpressions.Regex]::Replace($indexContent, '(?s)<!--.*?-->', '')
    $linkMatches = [System.Text.RegularExpressions.Regex]::Matches($indexWithoutComments, '\[[^\]]+\]\(([^)]+\.md)\)')
    foreach ($m in $linkMatches) {
        $target = $m.Groups[1].Value
        if ($target -match '^https?://') {
            continue
        }
        $targetPath = Join-Path $memoryDir $target
        if (-not (Test-Path -LiteralPath $targetPath)) {
            $errors.Add("Broken link in docs/memory/INDEX.md: $target")
        }
    }
}

# 7. Check for unreplaced {{PLACEHOLDER}} tokens in AGENTS.md and PROGRESS.md.
foreach ($rel in @("AGENTS.md", "PROGRESS.md")) {
    $full = Join-Path $ProjectRoot $rel
    if (Test-Path -LiteralPath $full) {
        $text = Get-Content -LiteralPath $full -Raw -Encoding UTF8
        # Ignore explanatory documentation references to the literal token {{PLACEHOLDER}} or {{...}}.
        $matches = [System.Text.RegularExpressions.Regex]::Matches($text, '\{\{([^{}]+)\}\}')
        $unresolved = New-Object System.Collections.Generic.List[string]
        foreach ($m in $matches) {
            $token = $m.Value
            if ($token -ne "{{PLACEHOLDER}}" -and $token -ne "{{...}}") {
                $unresolved.Add($token)
            }
        }
        if ($unresolved.Count -gt 0) {
            $unique = ($unresolved | Select-Object -Unique) -join ", "
            $msg = "Unreplaced template placeholders in ${rel}: $unique"
            if ($Strict) {
                $errors.Add($msg)
            } else {
                $warnings.Add("$msg (run with -Strict after bootstrapping a real project)")
            }
        }
    }
}

foreach ($w in $warnings) {
    Write-Host "[WARN] $w" -ForegroundColor Yellow
}

if ($errors.Count -gt 0) {
    Write-Host "[FAIL] Workflow health check failed with $($errors.Count) error(s):" -ForegroundColor Red
    foreach ($e in $errors) {
        Write-Host "  - $e" -ForegroundColor Red
    }
    exit 1
}

Write-Host "[PASS] Workflow health check passed." -ForegroundColor Green
exit 0
