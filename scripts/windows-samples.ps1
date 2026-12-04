# Read counters as the current user. Only numeric samples and adapter pseudonyms leave this process.
param([ValidateRange(1,60)][int]$Samples = 4, [ValidateRange(1,30)][int]$Interval = 3, [switch]$Stream,
      [switch]$NetworkCounters, [ValidateRange(0,2147483647)][int]$ProcessId=0, [switch]$BootEvents, [switch]$DiskCounters)
$ErrorActionPreference = 'Stop'
function Stamp { [DateTimeOffset]::UtcNow.ToString('o') }
function Read-CounterClass($Class, $Filter) {
    try {
        if ($Filter) { return Get-CimInstance -ClassName $Class -Filter $Filter -OperationTimeoutSec 3 }
        return Get-CimInstance -ClassName $Class -OperationTimeoutSec 3
    } catch { return $null }
}
function Read-Power {
    try {
        $ids = if ($BootEvents) { @(41,42,107) } else { @(42,107) }
        $events = @(Get-WinEvent -MaxEvents 64 -FilterHashtable @{LogName='System'
            ProviderName='Microsoft-Windows-Kernel-Power'; Id=$ids; StartTime=([datetime]::Now.AddHours(-24))} |
            ForEach-Object { @{id=$_.Id; at=$_.TimeCreated.ToUniversalTime().ToString('o')} })
        return @{power=$events; power_status='ok'}
    } catch {
        $quality = if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') {'no_events'} else {'unavailable'}
        return @{power=@(); power_status=$quality}
    }
}
$records = @()
$powerAt = [datetime]::MinValue
for ($i = 0; $i -lt $Samples; $i++) {
    $cpu = Read-CounterClass Win32_PerfFormattedData_PerfOS_Processor "Name='_Total'"
    $cpuAt = Stamp
    $memory = Read-CounterClass Win32_PerfFormattedData_PerfOS_Memory
    $memAt = Stamp
    $disk = Read-CounterClass Win32_PerfRawData_PerfDisk_PhysicalDisk "Name='_Total'"
    $diskAt = Stamp
    $nics = @()
    $physicalCount = $null
    try {
        foreach ($nic in @(Get-NetAdapter -Physical | Where-Object { $_.HardwareInterface -and !$_.Virtual })) {
            $stat = $null
            try { $stat = $nic | Get-NetAdapterStatistics } catch {}
            $sha = [Security.Cryptography.SHA256]::Create()
            try {
                $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes([string]$nic.InterfaceGuid))
                $key = 'nic-' + ([BitConverter]::ToString($hash).Replace('-','').Substring(0,12).ToLowerInvariant())
            } finally { $sha.Dispose() }
            $link = switch ($nic.Status) { 'Up' {1} 'Disconnected' {0} 'Disabled' {0} default {$null} }
            $item = @{key=$key; at=(Stamp); rx=$stat.ReceivedBytes; tx=$stat.SentBytes; link_up=$link
                rx_capacity=$nic.ReceiveLinkSpeed; tx_capacity=$nic.TransmitLinkSpeed}
            if ($NetworkCounters) {
                $item.monotonic_s = [Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency
                $item.rx_discards = $stat.ReceivedDiscardedPackets
                $item.tx_discards = $stat.OutboundDiscardedPackets
                $item.rx_errors = $stat.ReceivedPacketErrors
                $item.tx_errors = $stat.OutboundPacketErrors
            }
            $nics += $item
        }
        $physicalCount = $nics.Count
    } catch { $nics = @() }
    $row = @{cpu=$cpu.PercentProcessorTime; cpu_at=$cpuAt; memory=$memory.AvailableBytes; memory_at=$memAt
        disk_at=$diskAt; tick=$disk.Timestamp_PerfTime; freq=$disk.Frequency_PerfTime
        disk_read=$disk.DiskReadBytesPersec; disk_write=$disk.DiskWriteBytesPersec
        read_ticks=$disk.AvgDisksecPerRead; read_ops=$disk.AvgDisksecPerRead_Base
        write_ticks=$disk.AvgDisksecPerWrite; write_ops=$disk.AvgDisksecPerWrite_Base; nics=$nics
        physical_adapters=$physicalCount}
    if ($DiskCounters) { $row.disk_queue = $disk.CurrentDiskQueueLength }
    if ($ProcessId) {
        $proc = $null
        try {
            $props = 'ProcessId','CreationDate','UserModeTime','KernelModeTime','ReadTransferCount','WriteTransferCount'
            $p = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -Property $props -OperationTimeoutSec 3
            if ($p -and $p.CreationDate) {
                $identity = "$ProcessId/$($p.CreationDate.ToUniversalTime().Ticks)"
                $sha = [Security.Cryptography.SHA256]::Create()
                try {
                    $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($identity))
                    $key = 'proc-' + ([BitConverter]::ToString($hash).Replace('-','').Substring(0,12).ToLowerInvariant())
                } finally { $sha.Dispose() }
                $cpuTime = if ($null -ne $p.UserModeTime -and $null -ne $p.KernelModeTime) {
                    [uint64]$p.UserModeTime + [uint64]$p.KernelModeTime }
                $proc = @{key=$key; cpu=$cpuTime; read=$p.ReadTransferCount; write=$p.WriteTransferCount}
                $proc.monotonic_s = [Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency
            }
        } catch {}
        $row.process = $proc
        $row.process_at = Stamp
    }
    if ($Stream) {
        $packet = @{power=@(); power_status='ok'}
        if (([datetime]::UtcNow - $powerAt).TotalSeconds -ge 60) {
            $packet = Read-Power
            $powerAt = [datetime]::UtcNow
        }
        $packet.samples = @($row)
        $packet.boot_events = [bool]$BootEvents
        $packet.observed = Stamp
        $packet | ConvertTo-Json -Depth 5 -Compress
    } else {
        $records += $row
    }
    if ($i + 1 -lt $Samples) { Start-Sleep -Seconds $Interval }
}
if (!$Stream) {
    $packet = Read-Power
    $packet.samples = $records
    $packet.observed = Stamp
    $packet | ConvertTo-Json -Depth 5 -Compress
}
