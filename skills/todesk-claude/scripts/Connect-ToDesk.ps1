[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[0-9]{6,16}$')][string]$DeviceId,
    [Parameter(Mandatory)][string]$CliPath,
    [switch]$Open
)
$ErrorActionPreference = 'Stop'
if ($CliPath -notmatch '^[a-zA-Z]:[\\/]' -or
    [IO.Path]::GetFileName($CliPath) -ine 'todesk-cli.exe' -or
    !(Test-Path -LiteralPath $CliPath -PathType Leaf)) {
    throw 'ToDesk CLI path required.'
}

function Get-ToDeskData {
    param([string[]]$Parts)
    $json = & $CliPath @Parts --json
    if ($LASTEXITCODE -ne 0) { throw 'ToDesk CLI failed.' }
    $result = ($json -join ' ') | ConvertFrom-Json -ErrorAction Stop
    if ($result.success -isnot [bool] -or !$result.success) { throw 'ToDesk request failed.' }
    return $result.data
}

# Only a device the user already authorized in the official client can be selected.
$status = Get-ToDeskData -Parts @('status')
if ($status.service_status -ne 'running' -or $status.network_status -ne 'connected' -or
    $status.is_logged_in -isnot [bool] -or !$status.is_logged_in) {
    throw 'Sign in to ToDesk and check the local service.'
}
$self = [string](Get-ToDeskData -Parts @('device', 'id')).device_id -replace '\s', ''
if ($self -notmatch '^[0-9]+$' -or $self -eq $DeviceId) { throw 'A different device is required.' }
$devices = Get-ToDeskData -Parts @('device', 'list')
$targets = @($devices.items | Where-Object { ([string]$_.device_id -replace '\s', '') -eq $DeviceId })
if ($targets.Count -ne 1 -or $targets[0].is_online -isnot [bool] -or !$targets[0].is_online) {
    throw 'The selected device must have one online entry.'
}
if (!$Open) {
    Write-Output 'ToDesk device available.'
    return
}
if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
    throw 'This operation requires an interactive terminal.'
}
$session = 'cxclaude-' + [Guid]::NewGuid().ToString('N').Substring(0, 10)
Write-Host "Opening $session."
& $CliPath term -d $DeviceId new $session
if ($LASTEXITCODE -ne 0) { throw 'ToDesk session failed.' }
