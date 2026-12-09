#requires -Version 5.1
[CmdletBinding()]
param([ValidateSet('Start','Stop','Status')][string]$Action = 'Status')

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Repo '.venv-test\Scripts\python.exe'
$HostPython = Join-Path $Repo '.venv\Scripts\python.exe'
$Production = Join-Path $env:LOCALAPPDATA 'StatusMonitor\dashboard-production'
$Runtime = Join-Path $Production 'ops\runtime.ps1'
$Snapshots = Join-Path $Production 'snapshots'
$Archive = Join-Path $env:LOCALAPPDATA 'StatusMonitor\telemetry\history.db'
$Kinds = @('host-monitor','publisher','web-8766','network-8770')

function Get-Inventory {
    @{
        Processes = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")
        Listeners = @(Get-NetTCPConnection -State Listen)
    }
}

function Get-NetworkProfile([string]$Arguments) {
    # Accept only the documented operator launch grammar. No evaluation of command text.
    if ($Arguments -cnotmatch '^-m dashboard\s+(?<options>.+)$') { return }
    $parts = @($Matches.options -split '\s+')
    $seen = @{}
    $schemes = @{}
    for ($i=0; $i -lt $parts.Count; $i++) {
        $pair = $parts[$i] -split '=',2
        $key = $pair[0]
        if ($key -ceq '--allow-system-path') {
            if ($pair.Count -ne 1 -or $seen.ContainsKey($key)) { return }
            $seen[$key] = $true
            continue
        }
        if ($key -cnotin @('--port','--network-mode','--vpn-interface-index','--network-proxy')) { return }
        if ($key -ne '--network-proxy' -and $seen.ContainsKey($key)) { return }
        if ($pair.Count -eq 2) { $v = $pair[1] }
        else { $i++; if ($i -ge $parts.Count) { return }; $v = $parts[$i] }
        if ($v -cmatch '^"([^"]+)"$') { $v = $Matches[1] }
        switch ($key) {
            '--port' { if ($v -cne '8770') { return } }
            '--network-mode' { if ($v -cnotin @('lab','gateway','internet-once','vpn-once','path-once')) { return } }
            '--vpn-interface-index' {
                $index = 0
                if ($v -notmatch '^[1-9][0-9]{0,9}$' -or ![int]::TryParse($v,[ref]$index)) { return }
            }
            '--network-proxy' {
                if ($v -cnotmatch '^(http|socks5h)://127\.0\.0\.1:([1-9][0-9]{0,4})$' -or
                    [int]$Matches[2] -gt 65535 -or $schemes.ContainsKey($Matches[1])) { return }
                $schemes[$Matches[1]] = $true
            }
        }
        $seen[$key] = $v
    }
    $mode = $seen['--network-mode']
    if (!$mode -or !$seen['--port']) { return }
    if (($mode -eq 'vpn-once') -ne $seen.ContainsKey('--vpn-interface-index')) { return }
    if (($mode -eq 'path-once') -ne ($schemes.Count -gt 0 -or $seen.ContainsKey('--allow-system-path'))) { return }
    return $mode
}

function Get-Component($Kind, $Inventory) {
    $snap = '"?' + [regex]::Escape($Snapshots) + '"?'
    $hist = '"?' + [regex]::Escape($Archive) + '"?'
    $port = 0
    switch ($Kind) {
        'host-monitor' {
            $candidate = '^-m reporting\.host_monitor(?:\s|$)'
            $exact = "^-m reporting\.host_monitor(?: --history $hist)?$"
        }
        'publisher' {
            $candidate = '^-m dashboard\.bridge\s.*' + [regex]::Escape($Snapshots)
            $exact = "^-m dashboard\.bridge --directory $snap --cluster [0-9]+ --port 5432 --host-archive $hist --watch$"
        }
        'web-8766' {
            $port = 8766
            $candidate = '^-m dashboard\s.*--port[= ]"?8766\b'
            $exact = "^-m dashboard --production-dir $snap --port 8766$"
        }
        'network-8770' {
            $port = 8770
            $candidate = '^-m dashboard\s.*--port[= ]"?8770\b'
        }
    }
    $members = @()
    $roots = @()
    $state = 'stopped'
    $profile = $networkArgs = $null
    foreach ($proc in $Inventory.Processes) {
        if ($proc.CommandLine -notmatch '^\s*(?:"[^"]+"|\S+)\s+(.+?)\s*$') { continue }
        $arguments = $Matches[1]
        if ($arguments -notmatch $candidate) { continue }
        $members += $proc
        if ($Kind -eq 'network-8770') {
            $profile = Get-NetworkProfile $arguments
            if (!$profile -or ($networkArgs -and $networkArgs -cne $arguments)) { $state = 'conflict'; continue }
            $networkArgs = $arguments
        } elseif ($arguments -notmatch $exact) { $state = 'conflict'; continue }
        if ($proc.ExecutablePath -in @($Python, $HostPython)) { $roots += $proc }
    }
    if ($members.Count -and $state -ne 'conflict') {
        $state = 'conflict'
        if ($roots.Count -eq 1) {
            $root = $roots[0]
            $others = @($members | Where-Object { $_.ProcessId -ne $root.ProcessId })
            # Windows venv launcher and its child are one logical process.
            if ($others.Count -le 1 -and -not @($others | Where-Object {
                $_.ParentProcessId -ne $root.ProcessId -or $_.CreationDate -lt $root.CreationDate
            }).Count) { $state = 'running' }
        }
    }
    $bound = @($Inventory.Listeners | Where-Object { $port -and $_.LocalPort -eq $port })
    if (@($bound | Where-Object { $_.LocalAddress -ne '127.0.0.1' -or $_.OwningProcess -notin @($members.ProcessId) }).Count) {
        $state = 'conflict'
    }
    [pscustomobject]@{Kind=$Kind; State=$state; Roots=$roots; Members=$members; Listening=($bound.Count -gt 0); Profile=$profile}
}

function Read-Loopback($Port, $Path, [switch]$Json) {
    $req = [Net.HttpWebRequest]::Create("http://127.0.0.1:$Port$Path")
    $req.Proxy = $null
    $req.AllowAutoRedirect = $false
    $req.Timeout = 3000
    $req.ReadWriteTimeout = 3000
    $req.Headers.Add('X-Dashboard-Client', 'dashboard-v1')
    $response = $req.GetResponse()
    try {
        if ([int]$response.StatusCode -ne 200) { throw 'Unexpected HTTP status.' }
        if ($Json) {
            $reader = New-Object IO.StreamReader($response.GetResponseStream())
            try { return ($reader.ReadToEnd() | ConvertFrom-Json) } finally { $reader.Dispose() }
        }
        return $true
    } finally { $response.Dispose() }
}

function Invoke-Probe($Command) {
    & $Python -m scripts.windows_runtime $Command | Out-Host
    return ($LASTEXITCODE -eq 0)
}

function Show-Status {
    $ok = Invoke-Probe Status
    $inventory = Get-Inventory
    $windows = @{}
    foreach ($kind in $Kinds) {
        $item = Get-Component $kind $inventory
        $windows[$kind] = $item
        Write-Host "$kind process: $($item.State)"
        if ($item.State -ne 'running') { $ok = $false }
    }
    if (-not (Invoke-Probe HostSample)) { $ok = $false }
    foreach ($health in @('api','prometheus','grafana','web-8766','network-8770')) {
        try {
            if ($windows.ContainsKey($health) -and ($windows[$health].State -ne 'running' -or !$windows[$health].Listening)) {
                throw 'No verified listener.'
            }
            switch ($health) {
                'api' { $ready = (Read-Loopback 8000 '/db-health' -Json).database -eq 'ok' }
                'prometheus' { $ready = Read-Loopback 9090 '/-/ready' }
                'grafana' { $ready = (Read-Loopback 3000 '/api/health' -Json).database -eq 'ok' }
                'web-8766' {
                    $w = Read-Loopback 8766 '/api/dashboard/v1/workspace' -Json
                    $ready = $w.source -eq 'production' -and $w.data.bridge.freshness -eq 'fresh' -and
                        $w.data.bridge.refresh_result -in @('published','refreshing')
                    Write-Host "Publisher snapshot: $($w.data.bridge.refresh_result) $($w.data.bridge.freshness) as-of=$($w.as_of)"
                }
                'network-8770' {
                    $w = Read-Loopback 8770 '/api/dashboard/v1/network-history' -Json
                    $ready = $w.version -eq 'active-network-v1' -and $w.profile -ceq $windows[$health].Profile
                }
            }
            if (-not $ready) { throw 'Not ready.' }
            Write-Host "$health HTTP readiness: ready"
        } catch {
            Write-Host "$health HTTP readiness: unavailable/degraded"
            $ok = $false
        }
    }
    return $ok
}

function Assert-Owner($Item) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    foreach ($proc in $Item.Members) {
        $owner = Invoke-CimMethod -InputObject $proc -MethodName GetOwnerSid
        if ($owner.ReturnValue -ne 0 -or $owner.Sid -ne $sid) { throw "$($Item.Kind): process owner mismatch." }
    }
}

function Invoke-DashboardRuntime($Verb) {
    try { & $Runtime $Verb | Out-Null }
    catch { throw "Installed dashboard runtime failed at $Verb. Inspect its private operator logs." }
}

function Test-WebReady($Kind, $Profile) {
    if ($Kind -eq 'network-8770') {
        $h = Read-Loopback 8770 '/api/dashboard/v1/network-history' -Json
        return ($h.profile -ceq $Profile -and $h.version -eq 'active-network-v1')
    }
    $w = Read-Loopback 8766 '/api/dashboard/v1/workspace' -Json
    return ($w.source -eq 'production')
}

function Start-Component($Kind) {
    $item = Get-Component $Kind (Get-Inventory)
    if ($item.State -eq 'conflict') { throw "$Kind identity/port conflict." }
    if ($item.State -eq 'stopped') {
        switch ($Kind) {
            'publisher' { Invoke-DashboardRuntime StartPublisher }
            'web-8766' { Invoke-DashboardRuntime StartWeb }
            'host-monitor' {
                Start-Process $HostPython -ArgumentList ('-m reporting.host_monitor --history "'+$Archive+'"') -WorkingDirectory $Repo -WindowStyle Hidden
            }
            'network-8770' {
                Start-Process $Python -ArgumentList '-m dashboard --port 8770 --network-mode lab' -WorkingDirectory $Repo -WindowStyle Hidden
            }
        }
    }
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $item = Get-Component $Kind (Get-Inventory)
        if ($item.State -eq 'conflict') { throw "$Kind identity/port conflict." }
        if ($item.State -eq 'running') {
            Assert-Owner $item
            if ($Kind -notin @('web-8766','network-8770')) { return }
            if ($item.Listening) {
                try { if (Test-WebReady $Kind $item.Profile) { return } } catch { }
            }
        }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "$Kind failed to start or become ready."
}

function Stop-OwnedProcesses($Item) {
    # Pin all verified handles before stopping any process. A venv launcher normally
    # exits when its Python child exits. Leave unrelated descendants alone.
    $handles = @()
    try {
        foreach ($member in @($Item.Members | Sort-Object CreationDate -Descending)) {
            $process = Get-Process -Id $member.ProcessId -ErrorAction SilentlyContinue
            if (!$process) { continue }
            $handles += $process
            $null = $process.Handle
            if ([Math]::Abs(($process.StartTime.ToUniversalTime() - $member.CreationDate.ToUniversalTime()).TotalMilliseconds) -ge 1) {
                throw "$($Item.Kind) process identity changed."
            }
        }
        foreach ($process in $handles) {
            if (!$process.HasExited) {
                try { $process.Kill() } catch { if (!$process.HasExited) { throw } }
                if (!$process.WaitForExit(5000)) { throw "$($Item.Kind) did not exit." }
            }
        }
    } finally { foreach ($process in $handles) { $process.Dispose() } }
}

function Stop-Component($Kind) {
    $item = Get-Component $Kind (Get-Inventory)
    if ($item.State -eq 'stopped') { return }
    if ($item.State -ne 'running') { throw "$Kind identity/port conflict." }
    Assert-Owner $item
    if ($Kind -eq 'network-8770') {
        if (!$item.Listening) { throw 'Network diagnostic activity cannot be verified without its listener.' }
        $h = Read-Loopback 8770 '/api/dashboard/v1/network-history' -Json
        if ($h.profile -cne $item.Profile -or $h.version -ne 'active-network-v1' -or $h.items -isnot [array] -or
            @($h.items | Where-Object { $_.state -notin @('completed','incomplete','interrupted') }).Count) {
            throw 'Network diagnostic active or unexpected profile. Let the test finish, then repeat Stop.'
        }
    }
    if ($Kind -eq 'publisher') {
        $marker = Join-Path $Snapshots 'refresh.json'
        $deadline = [DateTime]::UtcNow.AddSeconds(45)
        while (Test-Path -LiteralPath $marker -PathType Leaf) {
            $publication = (Get-Content -Raw -LiteralPath $marker | ConvertFrom-Json)
            if ($publication.result -ne 'refreshing') { break }
            if ([DateTime]::UtcNow -ge $deadline) { throw 'Publisher is still marked refreshing; inspect before stopping.' }
            Start-Sleep -Seconds 1
        }
        Invoke-DashboardRuntime StopPublisher
    }
    elseif ($Kind -eq 'web-8766') {
        $helperFailed = $false
        try { Invoke-DashboardRuntime StopWeb } catch { $helperFailed = $true }
        $deadline = [DateTime]::UtcNow.AddSeconds(5)
        do {
            $inventory = Get-Inventory
            $after = Get-Component $Kind $inventory
            if ($after.State -eq 'conflict') { throw 'web-8766 identity/port conflict after StopWeb.' }
            $remaining = @($inventory.Processes | Where-Object { $_.ProcessId -in $item.Members.ProcessId })
            if ($after.State -eq 'stopped' -and !$after.Listening -and !$remaining.Count) { break }
            if (@($after.Members | Where-Object { $_.ProcessId -notin $item.Members.ProcessId }).Count) {
                throw 'web-8766 identity changed after StopWeb.'
            }
            if ([DateTime]::UtcNow -ge $deadline) { throw 'StopWeb did not release all verified processes and port 8766.' }
            Start-Sleep -Milliseconds 250
        } while ($true)
        if ($helperFailed) { Write-Warning 'StopWeb reported an error; verified the original processes exited and port 8766 was released.' }
    }
    else { Stop-OwnedProcesses $item }
    if ((Get-Component $Kind (Get-Inventory)).State -ne 'stopped') { throw "$Kind still active." }
    Write-Host "Stopped $Kind."
}

function Invoke-DailyRuntime($Operation) {
    if ($Operation -eq 'Status') { return (Show-Status) }
    $inventory = Get-Inventory
    foreach ($kind in $Kinds) {
        $item = Get-Component $kind $inventory
        if ($item.State -eq 'conflict') { throw "$kind identity/port conflict; check Status." }
        if ($item.State -eq 'running') { Assert-Owner $item }
    }
    if (!(Test-Path -LiteralPath $Runtime -PathType Leaf)) { throw 'Installed dashboard runtime.ps1 unavailable.' }
    if ($Operation -eq 'Start') {
        if (-not (Invoke-Probe Start)) { throw 'Container startup incomplete; inspect Status.' }
        foreach ($kind in $Kinds) { Start-Component $kind }
        # Allow one publisher cycle and the first monitoring/Shadow cycle after boot.
        $deadline = [DateTime]::UtcNow.AddSeconds(160)
        do {
            if (Show-Status) { return $true }
            $current = Get-Inventory
            foreach ($kind in $Kinds) {
                if ((Get-Component $kind $current).State -ne 'running') { throw "$kind exited or has conflicting ownership." }
            }
            if ([DateTime]::UtcNow -ge $deadline) { throw 'Startup health verification timed out; inspect Status.' }
            Start-Sleep -Seconds 10
        } while ($true)
    } else {
        if (-not (Invoke-Probe StopCheck)) { throw 'Docker inventory unavailable or unsafe; shutdown has not started.' }
        foreach ($kind in @('network-8770','publisher','web-8766','host-monitor')) { Stop-Component $kind }
        if (-not (Invoke-Probe Stop)) { throw 'Container shutdown incomplete; inspect Status.' }
    }
    return $true
}

if ($MyInvocation.InvocationName -ne '.') {
    $mutex = New-Object Threading.Mutex($false, 'Local\StatusMonitor-DailyRuntime')
    $locked = $false
    $result = 1
    Push-Location -LiteralPath $Repo
    try {
        if ($Action -ne 'Status') {
            try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
            if (-not $locked) { throw 'Another daily runtime operation is in progress.' }
        }
        if (Invoke-DailyRuntime $Action) { $result = 0; Write-Host "$Action complete." }
    } catch { Write-Warning $_.Exception.Message }
    finally {
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
        Pop-Location
    }
    exit $result
}
