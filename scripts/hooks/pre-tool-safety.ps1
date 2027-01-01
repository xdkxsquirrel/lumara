<#
.SYNOPSIS
    Sample Antigravity PreToolUse safety hook blocking high-risk shell commands.

.DESCRIPTION
    Reads the camelCase PreToolUse JSON payload from stdin, inspects run_command's
    CommandLine argument, and emits a strict protojson decision on stdout:
      - deny: force-push to main/master, --no-verify hook bypass, or catastrophic root delete
      - ask:  git reset --hard or git clean -fd
      - allow: all other commands
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$rawInput = [Console]::In.ReadToEnd()

# Allow cleanly if stdin is empty or cannot be parsed.
if ([string]::IsNullOrWhiteSpace($rawInput)) {
    Write-Output '{"decision":"allow"}'
    exit 0
}

try {
    $payload = $rawInput | ConvertFrom-Json
} catch {
    Write-Output '{"decision":"allow"}'
    exit 0
}

$cmd = ""
if ($null -ne $payload.PSObject.Properties["toolCall"] -and
    $null -ne $payload.toolCall.PSObject.Properties["args"] -and
    $null -ne $payload.toolCall.args.PSObject.Properties["CommandLine"]) {
    $cmd = [string]$payload.toolCall.args.CommandLine
}

# Hard-deny force pushes targeting default branches.
if ($cmd -match '(?i)\bgit\s+push\b.*(--force\b|-f\b|--force-with-lease\b).*\b(main|master)\b' -or
    $cmd -match '(?i)\bgit\s+push\b.*\b(main|master)\b.*(--force\b|-f\b|--force-with-lease\b)') {
    @{ decision = "deny"; reason = "Force-pushing to main/master is forbidden by AGENTS.md Section 4.4." } | ConvertTo-Json -Compress
    exit 0
}

# Hard-deny bypassing git hooks via --no-verify.
if ($cmd -match '(?i)\bgit\s+(commit|push)\b.*--no-verify\b') {
    @{ decision = "deny"; reason = "Bypassing git hooks with --no-verify is forbidden by AGENTS.md Section 4.4." } | ConvertTo-Json -Compress
    exit 0
}

# Hard-deny catastrophic root or home directory wipes.
if ($cmd -match '(?i)\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+(/|~|\$HOME)(\s|$)') {
    @{ decision = "deny"; reason = "Catastrophic recursive delete blocked by safety-gate hook." } | ConvertTo-Json -Compress
    exit 0
}

# Require explicit user confirmation for destructive working-tree resets or cleans.
if ($cmd -match '(?i)\bgit\s+reset\s+--hard\b' -or $cmd -match '(?i)\bgit\s+clean\s+-[a-z]*f') {
    @{ decision = "ask"; reason = "Destructive working-tree command requires explicit user confirmation." } | ConvertTo-Json -Compress
    exit 0
}

Write-Output '{"decision":"allow"}'
exit 0
