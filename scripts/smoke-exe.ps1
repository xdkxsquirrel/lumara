<#
.SYNOPSIS
    Runs the smoke test of Lumara.exe, and ends with exit code 0 only if it passes.

.DESCRIPTION
    Lumara.exe has no console. PowerShell does not wait for such a program, shows nothing from it,
    and keeps the old value of $LASTEXITCODE, so calling it directly always looks successful.
    This script waits for the program and prints its report.

.PARAMETER Program
    The program to test. Defaults to dist\Lumara.exe in this repository.

.PARAMETER TimeoutSeconds
    How long to wait. Lumara ends a hanging smoke test by itself after 60 seconds. The rest is for
    the first start, when the file unpacks itself and an antivirus program reads all of it.
#>
[CmdletBinding()]
param(
    [string]$Program = "",
    [ValidateRange(1, 3600)]
    [int]$TimeoutSeconds = 120
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Lumara.exe consists of two processes. The first one unpacks the files, starts the second one, and
# deletes the files when that one has ended. It gets this long to do so.
$CleanupMilliseconds = 10000

function Stop-Program {
    <#
    .SYNOPSIS
        Stops the program and everything it has started, and nothing else.
    #>
    param([System.Diagnostics.Process]$Process)

    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $($Process.Id)"
    foreach ($child in $children) {
        # Windows uses the numbers of old processes again. An older one belongs to someone else.
        if ($child.CreationDate -ge $Process.StartTime) {
            # It may have ended by now, and that is no error.
            & cmd.exe /c "taskkill /PID $($child.ProcessId) /T /F >nul 2>&1"
        }
    }
    if (-not $Process.WaitForExit($CleanupMilliseconds)) {
        $Process.Kill()
    }
}

if ([string]::IsNullOrWhiteSpace($Program)) {
    $Program = Join-Path (Split-Path -Parent $PSScriptRoot) "dist\Lumara.exe"
}
if (-not (Test-Path -LiteralPath $Program -PathType Leaf)) {
    Write-Output "FAILED: There is no program at $Program. Build it first."
    exit 1
}

# A new name each time, so that an old report never counts.
$report = Join-Path ([System.IO.Path]::GetTempPath()) "lumara-smoke-$([guid]::NewGuid()).txt"
try {
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = (Resolve-Path -LiteralPath $Program).ProviderPath
    $start.Arguments = "--headless-smoke --smoke-report `"$report`""
    # Start-Process can forget the exit code, or connect the program with this console. Every line
    # would then appear twice.
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $process = [System.Diagnostics.Process]::Start($start)
    $finished = $process.WaitForExit($TimeoutSeconds * 1000)
    if (-not $finished) {
        Stop-Program -Process $process
    }

    $lines = @()
    if (Test-Path -LiteralPath $report) {
        $lines = @(Get-Content -LiteralPath $report -Encoding UTF8)
    }
    $lines | Write-Output
    if (-not $finished) {
        Write-Output "FAILED: The program was still running after $TimeoutSeconds seconds."
        exit 1
    }
    if ($lines.Count -eq 0) {
        Write-Output "FAILED: The program wrote no report. Its exit code was $($process.ExitCode)."
        exit 1
    }
    exit $process.ExitCode
} finally {
    Remove-Item -LiteralPath $report -Force -ErrorAction SilentlyContinue
}
