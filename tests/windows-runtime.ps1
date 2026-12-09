#requires -Version 5.1
# Isolated inventories and a short-lived test process. Does not address installed services.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\scripts\local-runtime.ps1')

function Assert-Equal($Actual, $Expected, $Label) {
    if ($Actual -cne $Expected) { throw "$Label expected [$Expected], got [$Actual]" }
}
function Fake-Process($Number, $Parent, $Exe, $ArgsText, $Second) {
    [pscustomobject]@{ProcessId=$Number; ParentProcessId=$Parent; ExecutablePath=$Exe
        CommandLine=('"'+$Exe+'" '+$ArgsText); CreationDate=([datetime]'2026-01-01').AddSeconds($Second)}
}
$argsText = '-m dashboard --port 8770 --network-mode lab'
$rootProc = Fake-Process 111 100 $Python $argsText 1
$child = Fake-Process 112 111 'C:\Fixture\python.exe' $argsText 2
$demo = Fake-Process 113 100 $Python '-m dashboard --port 8765' 1
$binding = [pscustomobject]@{LocalPort=8770; LocalAddress='127.0.0.1'; OwningProcess=112}
$sample = @{Processes=@($rootProc,$child,$demo); Listeners=@($binding)}
$found = Get-Component 'network-8770' $sample
Assert-Equal $found.State 'running' 'venv launcher and child'
Assert-Equal $found.Roots.Count 1 'one logical service'
Assert-Equal $found.Listening $true 'loopback socket owner'
$child.CreationDate = $rootProc.CreationDate.AddSeconds(-1)
Assert-Equal (Get-Component 'network-8770' $sample).State 'conflict' 'reused parent PID'
$child.CreationDate = $rootProc.CreationDate.AddSeconds(1)
$binding.LocalAddress = '0.0.0.0'
Assert-Equal (Get-Component 'network-8770' $sample).State 'conflict' 'wrong bind'
$binding.LocalAddress = '127.0.0.1'
$binding.OwningProcess = 888
Assert-Equal (Get-Component 'network-8770' $sample).State 'conflict' 'unrelated listener'
$sample.Listeners = @()
$sample.Processes = @($demo)
Assert-Equal (Get-Component 'network-8770' $sample).State 'stopped' 'demo excluded'
$sample.Processes = @(Fake-Process 111 100 $Python '-m dashboard --port 8770 --network-mode path-once' 1)
Assert-Equal (Get-Component 'network-8770' $sample).State 'conflict' 'active probe profile'
foreach ($opts in @('--network-mode gateway','--network-mode internet-once','--network-mode vpn-once --vpn-interface-index 21',
    '--network-mode path-once --allow-system-path','--network-mode path-once --network-proxy "socks5h://127.0.0.1:1080"')) {
    $parsed = Get-NetworkProfile ("-m dashboard --port=8770 "+$opts)
    Assert-Equal $parsed ($opts.Split(' ')[1]) 'approved command'
}
foreach ($opts in @('--network-mode vpn-once','--network-mode gateway --vpn-interface-index 2',
    '--network-mode vpn-once --vpn-interface-index 2147483648','--network-mode lab --port 8770',
    '--network-mode lab --dev-assets','--network-mode path-once --network-proxy http://192.0.2.1:80',
    '--network-mode path-once --network-proxy http://127.0.0.1:65536')) {
    Assert-Equal (Get-NetworkProfile ("-m dashboard --port 8770 "+$opts)) $null 'unexpected arguments'
}
$sample.Processes = @($rootProc,(Fake-Process 114 100 $HostPython $argsText 1))
Assert-Equal (Get-Component 'network-8770' $sample).State 'conflict' 'duplicate roots'
$sample.Processes = @(Fake-Process 115 100 $Python ('-m dashboard --production-dir "'+$Snapshots+'" --port 8766') 1)
Assert-Equal (Get-Component 'web-8766' $sample).State 'running' 'production directory'
$sample.Processes = @(Fake-Process 116 100 $HostPython '-m reporting.host_monitor --samples 1' 1)
Assert-Equal (Get-Component 'host-monitor' $sample).State 'conflict' 'one-shot collector'

& {
    # Exercise the actual per-component lifecycle against a fake launcher and private runtime.
    $fixture = @{Processes=@();Listeners=@()}
    $launches = New-Object 'System.Collections.Generic.List[string]'
    function Get-Inventory { return $fixture }
    function Assert-Owner($Item) {}
    function Start-Process($FilePath,$ArgumentList,$WorkingDirectory,$WindowStyle) {
        $launches.Add($ArgumentList)
        $fixture.Processes = @($rootProc)
        $fixture.Listeners = @([pscustomobject]@{LocalPort=8770;LocalAddress='127.0.0.1';OwningProcess=111})
    }
    function Read-Loopback($Port,$Path,[switch]$Json) {
        return @{profile='lab';version='active-network-v1';items=@(@{state='running'})}
    }
    Start-Component 'network-8770'
    Start-Component 'network-8770'
    Assert-Equal $launches.Count 1 'repeat Start'
    Assert-Equal $launches[0] $argsText 'lab by default'
    $busy = $false
    try { Stop-Component 'network-8770' }
    catch { $busy = $_.Exception.Message -like 'Network diagnostic active*' }
    Assert-Equal $busy $true 'live network run is protected'
    $custom = '-m dashboard --network-mode internet-once --port 8770'
    $fixture.Processes = @(Fake-Process 111 100 $Python $custom 1)
    function Stop-OwnedProcesses($Item) { $launches.Add('stop/net'); $fixture.Processes=@(); $fixture.Listeners=@() }
    $netReply = @{profile='lab';version='active-network-v1';items=@()}
    function Read-Loopback($Port,$Path,[switch]$Json) { return $netReply }
    foreach ($invalid in @('wrong profile','missing history','active')) {
        if ($invalid -eq 'missing history') { $netReply.profile='internet-once'; $netReply.items=$null }
        if ($invalid -eq 'active') { $netReply.items=@(@{state='running'}) }
        $blocked = $false
        try { Stop-Component 'network-8770' } catch { $blocked = $true }
        Assert-Equal $blocked $true $invalid
    }
    $netReply.items=@()
    Stop-Component 'network-8770'
    Assert-Equal $fixture.Processes.Count 0 'verified idle internet-once stopped'
    function Invoke-DashboardRuntime($Verb) {
        $launches.Add($Verb)
        if ($Verb -eq 'StartWeb') {
            $fixture.Processes = @(Fake-Process 117 100 $Python ('-m dashboard --production-dir "'+$Snapshots+'" --port 8766') 1)
            $fixture.Listeners = @([pscustomobject]@{LocalPort=8766;LocalAddress='127.0.0.1';OwningProcess=117})
        } else { $fixture.Processes=@(); $fixture.Listeners=@(); throw 'simulated helper exit race' }
    }
    function Test-WebReady($Kind) { return $true }
    Start-Component 'web-8766'
    Stop-Component 'web-8766'
    Stop-Component 'web-8766'
    Assert-Equal ($launches -join ',') ($argsText+',stop/net,StartWeb,StopWeb') 'private helper/idempotence'
    Start-Component 'web-8766'
    function Invoke-DashboardRuntime($Verb) { throw 'simulated failure before exit' }
    $blocked = $false
    try { Stop-Component 'web-8766' } catch { $blocked = $_.Exception.Message -like 'StopWeb did not release*' }
    Assert-Equal $blocked $true 'helper failure while process remains'
    function Invoke-DashboardRuntime($Verb) { $fixture.Processes=@(); throw 'simulated port takeover' }
    $blocked = $false
    try { Stop-Component 'web-8766' } catch { $blocked = $_.Exception.Message -like '*identity/port conflict after StopWeb*' }
    Assert-Equal $blocked $true 'unrelated listener blocks subsequent shutdown'
}

& {
    $Runtime = $PSCommandPath # presence check only
    $calls = New-Object 'System.Collections.Generic.List[string]'
    $flags = @{docker=$true}
    function Get-Inventory { return @{Processes=@();Listeners=@()} }
    function Invoke-Probe($Command) { $calls.Add($Command); return $flags.docker }
    function Start-Component($Kind) { $calls.Add("start/$Kind") }
    function Stop-Component($Kind) { $calls.Add("stop/$Kind") }
    function Show-Status { $calls.Add('health'); return $true }
    Assert-Equal (Invoke-DailyRuntime Start) $true 'startup'
    Assert-Equal ($calls -join ',') 'Start,start/host-monitor,start/publisher,start/web-8766,start/network-8770,health' 'startup order'
    $calls.Clear()
    Assert-Equal (Invoke-DailyRuntime Stop) $true 'shutdown'
    Assert-Equal ($calls -join ',') 'StopCheck,stop/network-8770,stop/publisher,stop/web-8766,stop/host-monitor,Stop' 'shutdown order'
    $calls.Clear()
    $flags.docker = $false
    $failed = $false
    try { Invoke-DailyRuntime Stop } catch { $failed = $true }
    Assert-Equal $failed $true 'docker inventory failure'
    Assert-Equal ($calls -join ',') 'StopCheck' 'stop without side effects on unknown inventory'
}
& {
    $childProc = Start-Process (Join-Path $PSHOME 'powershell.exe') -ArgumentList '-NoProfile -Command Start-Sleep -Seconds 45' -WindowStyle Hidden -PassThru
    try {
        $member = [pscustomobject]@{ProcessId=$childProc.Id;CreationDate=$childProc.StartTime.AddSeconds(-1)}
        $item = @{Kind='fixture';Members=@($member)}
        $refused = $false
        try { Stop-OwnedProcesses $item } catch { $refused = $_.Exception.Message -like '*identity changed*' }
        Assert-Equal $refused $true 'stale process identity refused'
        Assert-Equal $childProc.HasExited $false 'fixture remains running'
        $member.CreationDate = $childProc.StartTime
        Stop-OwnedProcesses $item
        Assert-Equal ($childProc.WaitForExit(5000)) $true 'pinned fixture process stopped'
    } finally {
        if (!$childProc.HasExited) { $childProc.Kill() }
        $childProc.Dispose()
    }
}
Write-Host 'Windows runtime lifecycle and identity checks passed.'
