# Route lookups use numeric addresses only. The echo mode is a separate active test.
param([ValidateSet('route','echo','vpn','paired')][string]$Mode, [string]$Address)
$ErrorActionPreference = 'Stop'
if ($Mode -eq 'paired') {
    function Get-SelectedRoute([string]$NumericAddress) {
        try {
            $ip = [ipaddress]::Parse($NumericAddress)
            $routes = @(Find-NetRoute -RemoteIPAddress $ip.ToString() | Where-Object {
                $_.PSObject.Properties['DestinationPrefix']
            })
            if ($routes.Count -eq 1 -and $routes[0].InterfaceIndex -gt 0) {
                return @{ quality='observed'; index=[int]$routes[0].InterfaceIndex }
            }
            if ($routes.Count -gt 1) { return @{ quality='ambiguous' } }
        } catch { return @{ quality='unknown'; reason='system_interface_unavailable' } }
        return @{ quality='unknown'; reason='no_selected_route' }
    }
    $result = @{ destination=@{ quality='not_supplied' }; dns_quality='unknown'; dns_routes=@() }
    if ($Address) { $result.destination = Get-SelectedRoute $Address }
    try {
        $active = @(Get-NetIPInterface -ConnectionState Connected | ForEach-Object { $_.InterfaceIndex })
        $servers = @(Get-DnsClientServerAddress | Where-Object { $active -contains $_.InterfaceIndex } |
            ForEach-Object { $_.ServerAddresses } | Where-Object { $_ } | Sort-Object -Unique)
        $result.dns_routes = @(foreach ($server in ($servers | Select-Object -First 6)) {
            Get-SelectedRoute $server
        })
        if ($servers.Count -gt 6) { $result.dns_quality = 'truncated' }
        elseif ($servers.Count -gt 0) { $result.dns_quality = 'enumerated' }
        else { $result.dns_reason = 'no_configured_resolvers' }
    } catch { $result.dns_reason = 'system_interface_unavailable' }
    $result | ConvertTo-Json -Depth 4 -Compress
    return
}
if ($Mode -eq 'vpn') {
    $row = @{ adapters=$null; connected_profiles=$null }
    try {
        # Interface names are used only for local classification. Export indices and state.
        $row.adapters = @(Get-NetAdapter | Where-Object {
            ($_.Name + ' ' + $_.InterfaceDescription) -match 'VPN|Wintun|WireGuard|TAP-Windows|Tailscale|Tunnel|AnyConnect'
        } | Select-Object -First 16 | ForEach-Object { @{ index=[int]$_.ifIndex; up=($_.Status -eq 'Up') } })
    } catch {}
    try {
        $profiles = @(Get-VpnConnection) + @(Get-VpnConnection -AllUserConnection)
        $row.connected_profiles = @($profiles | Where-Object ConnectionStatus -eq 'Connected').Count
    } catch {}
    $row | ConvertTo-Json -Depth 4 -Compress
    return
}
if ($Mode -eq 'echo') {
    $ip = [ipaddress]::Parse($Address)
    $ping = [Net.NetworkInformation.Ping]::new()
    try {
        $samples = @(foreach ($i in 1..3) {
            try {
                $r = $ping.Send($ip, 800, (New-Object byte[] 32))
                @{ status = $r.Status.ToString(); ms = $(if ($r.Status -eq 'Success') { $r.RoundtripTime }) }
            } catch { @{ status = 'Unavailable'; ms = $null } }
        })
        ConvertTo-Json -InputObject $samples -Compress
    } finally { $ping.Dispose() }
    return
}
$routes = @(foreach ($r in @(Get-NetRoute -AddressFamily IPv4 -PolicyStore ActiveStore -DestinationPrefix '0.0.0.0/0')) {
    $interface = Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex $r.InterfaceIndex
    if ($interface.ConnectionState -eq 'Connected' -and $r.State -ne 'Dead') {
        [pscustomobject]@{ index = $r.InterfaceIndex; gateway = $r.NextHop; metric = [int]$r.RouteMetric + [int]$interface.InterfaceMetric }
    }
})
if ($routes.Count -eq 0) { '{"quality":"missing"}'; return }
$min = ($routes | Measure-Object -Property metric -Minimum).Minimum
$best = @($routes | Where-Object { $_.metric -eq $min })
if ($best.Count -ne 1) { '{"quality":"ambiguous"}'; return }
$row = @{ quality='ok'; interface_index=[int]$best[0].index; gateway=[string]$best[0].gateway; physical_adapter=$null }
$nic = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object {
    $_.ifIndex -eq $row.interface_index -and $_.HardwareInterface -and !$_.Virtual })
if ($nic.Count -eq 1) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes([string]$nic[0].InterfaceGuid))
        $row.physical_adapter = 'nic-' + ([BitConverter]::ToString($hash).Replace('-','').Substring(0,12).ToLowerInvariant())
    } finally { $sha.Dispose() }
}
$row | ConvertTo-Json -Compress
