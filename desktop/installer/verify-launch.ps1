# Only the unique installation in this disposable hosted run may be closed.
param([Parameter(Mandatory)][string]$InstalledFolder, [switch]$ExpectClosed)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $InstalledFolder -notmatch '^[A-Za-z]:\\StatusMonitor-[a-f0-9]{32}$') { throw 'Expected disposable installation' }
$expected = Join-Path $InstalledFolder 'StatusMonitor.exe'
$limit = [datetime]::UtcNow.AddSeconds(15)
do {
    $found = @(Get-Process -Name StatusMonitor -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $expected })
    if ($ExpectClosed) {
        if ($found.Count) { throw 'Exit unexpectedly launched the app' }
        exit 0
    }
    if ($found.Count -eq 1) { break }
    Start-Sleep -Milliseconds 200
} while ([datetime]::UtcNow -lt $limit)
if ($found.Count -ne 1) { throw 'Expected one app launched from the new installation' }
$app = $found[0]
# The one-time readings are collapsed on the monitoring home page. Check the visible idle
# controls here and independently require both databases to be empty in acceptance.py.
foreach ($marker in @('Start continuous monitoring','Run offline rehearsal','One-time test history')) {
    & powershell.exe -NoProfile -STA -File "$PSScriptRoot\..\acceptance-window.ps1" $app.Id wait $marker
    if ($LASTEXITCODE) { throw "Launched desktop did not reach its overview ($marker)" }
}
$app.Refresh()
if ($app.Path -ne $expected -or !$app.CloseMainWindow() -or !$app.WaitForExit(20000) -or $app.ExitCode) {
    throw 'Launched desktop did not close cleanly'
}
