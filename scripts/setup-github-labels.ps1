<#
.SYNOPSIS
    Idempotently creates the canonical AI_Default GitHub Issue label taxonomy.

.DESCRIPTION
    Uses the GitHub CLI (`gh label create --force`) to ensure all agent workflow labels
    (type, mutually exclusive status, priority, and agent locks) exist with consistent colors.

.PARAMETER Repo
    Optional GitHub repository in OWNER/REPO format. Defaults to the current git repo's remote.
#>
[CmdletBinding()]
param(
    [string]$Repo = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Verify GitHub CLI is installed before attempting label updates.
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Error "GitHub CLI (gh) is not installed or not on PATH."
    exit 1
}

$labels = @(
    @{ Name = "agent-task";         Color = "1D76DB"; Desc = "Atomic work item governed by AGENTS.md" },
    @{ Name = "status:todo";        Color = "EDEDED"; Desc = "Queued task not yet started" },
    @{ Name = "status:in-progress"; Color = "FBCA04"; Desc = "Locked and actively being implemented" },
    @{ Name = "status:in-review";   Color = "5319E7"; Desc = "Implementation complete; PR open for review" },
    @{ Name = "status:blocked";     Color = "B60205"; Desc = "Blocked on external dependency or human decision" },
    @{ Name = "priority:high";      Color = "D93F0B"; Desc = "High priority task" },
    @{ Name = "priority:medium";    Color = "FBCA04"; Desc = "Medium priority task" },
    @{ Name = "priority:low";       Color = "0E8A16"; Desc = "Low priority task" },
    @{ Name = "agent:antigravity";  Color = "0052CC"; Desc = "Locked by Antigravity agent" },
    @{ Name = "agent:claude-code";  Color = "D97706"; Desc = "Locked by Claude Code agent" },
    @{ Name = "agent:codex";        Color = "10A37F"; Desc = "Locked by OpenAI Codex agent" },
    @{ Name = "agent:cursor";       Color = "6B7280"; Desc = "Locked by Cursor agent" }
)

# Apply every canonical label idempotently via --force.
foreach ($lbl in $labels) {
    $argsList = @("label", "create", $lbl.Name, "--color", $lbl.Color, "--description", $lbl.Desc, "--force")
    if (-not [string]::IsNullOrWhiteSpace($Repo)) {
        $argsList += @("--repo", $Repo)
    }

    & gh @argsList
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to create or update label '$($lbl.Name)' (exit $LASTEXITCODE)."
        exit $LASTEXITCODE
    }
}

Write-Host "[PASS] All $($labels.Count) canonical AI workflow labels configured." -ForegroundColor Green
exit 0
