param([ipaddress]$LocalAddress, [ipaddress]$RemoteAddress)
$ErrorActionPreference = 'Stop'
# Query the route table only. Require the address actually used by the socket.
$found = @(Find-NetRoute -RemoteIPAddress $RemoteAddress.IPAddressToString)
$address = @($found | Where-Object { $_.IPAddress -eq $LocalAddress.IPAddressToString })
$route = @($found | Where-Object { $_.DestinationPrefix })
if ($address.Count -ne 1 -or $route.Count -ne 1 -or $address[0].InterfaceIndex -ne $route[0].InterfaceIndex) {return}
$nic = @(Get-NetAdapter -Physical | Where-Object {
    $_.ifIndex -eq $route[0].InterfaceIndex -and $_.HardwareInterface -and !$_.Virtual })
if ($nic.Count -ne 1) {return}
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes([string]$nic[0].InterfaceGuid))
    'nic-' + ([BitConverter]::ToString($hash).Replace('-','').Substring(0,12).ToLowerInvariant())
} finally { $sha.Dispose() }
