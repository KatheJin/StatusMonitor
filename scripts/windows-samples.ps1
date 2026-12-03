# Read counters as the current user. Only numeric samples and adapter pseudonyms leave this process.
param([ValidateRange(1,60)][int]$Samples = 4, [ValidateRange(1,30)][int]$Interval = 3, [switch]$Stream)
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
        $events = @(Get-WinEvent -MaxEvents 64 -FilterHashtable @{LogName='System'
            ProviderName='Microsoft-Windows-Kernel-Power'; Id=42,107; StartTime=([datetime]::Now.AddHours(-24))} |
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
            $nics += @{key=$key; at=(Stamp); rx=$stat.ReceivedBytes; tx=$stat.SentBytes; link_up=$link
                rx_capacity=$nic.ReceiveLinkSpeed; tx_capacity=$nic.TransmitLinkSpeed}
        }
        $physicalCount = $nics.Count
    } catch { $nics = @() }
    $row = @{cpu=$cpu.PercentProcessorTime; cpu_at=$cpuAt; memory=$memory.AvailableBytes; memory_at=$memAt
        disk_at=$diskAt; tick=$disk.Timestamp_PerfTime; freq=$disk.Frequency_PerfTime
        disk_read=$disk.DiskReadBytesPersec; disk_write=$disk.DiskWriteBytesPersec
        read_ticks=$disk.AvgDisksecPerRead; read_ops=$disk.AvgDisksecPerRead_Base
        write_ticks=$disk.AvgDisksecPerWrite; write_ops=$disk.AvgDisksecPerWrite_Base; nics=$nics
        physical_adapters=$physicalCount}
    if ($Stream) {
        $packet = @{power=@(); power_status='ok'}
        if (([datetime]::UtcNow - $powerAt).TotalSeconds -ge 60) {
            $packet = Read-Power
            $powerAt = [datetime]::UtcNow
        }
        $packet.samples = @($row)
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
