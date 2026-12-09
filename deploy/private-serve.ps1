[CmdletBinding()]
param(
    [ValidateSet('Start','Status','Stop')]
    [string]$Action = 'Status'
)

$ErrorActionPreference = 'Stop'
$operatorPort = 8443
$upstream = 'http://127.0.0.1:5175'
$tailscale = (Get-Command tailscale.exe -ErrorAction SilentlyContinue).Source
if (!$tailscale) {
    $tailscale = Join-Path $env:ProgramFiles 'Tailscale/tailscale.exe'
}
if (!(Test-Path -LiteralPath $tailscale -PathType Leaf)) {
    throw 'Tailscale is required on the laptop.'
}

function Read-TailscaleJson([string[]]$Arguments) {
    $response = & $tailscale @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Tailscale query failed with exit code $LASTEXITCODE."
    }
    # An empty Serve configuration can be returned as null or an empty object.
    if ($response) {
        return ($response | ConvertFrom-Json -AsHashtable)
    }
}

$device = Read-TailscaleJson -Arguments @('status', '--json')
if ($device.BackendState -ne 'Running' -or !$device.Self.DNSName) {
    throw 'Sign in to Tailscale and confirm the laptop is connected before using private Serve.'
}

$hostName = $device.Self.DNSName.TrimEnd('.')
$authority = "$($hostName):$operatorPort"
$privateUrl = "https://$authority"
$serve = Read-TailscaleJson -Arguments @('serve', 'status', '--json')
if ($serve.AllowFunnel -and (@($serve.AllowFunnel.Values) -contains $true)) {
    throw 'This device reports an active Funnel permission. Review the configuration before sharing privately.'
}
if ($serve.Foreground -and $serve.Foreground.Count) {
    throw 'A foreground Serve session is active. Review it before changing the laptop route.'
}

$route = if ($serve.Web) { $serve.Web[$authority] }
$listener = if ($serve.TCP) { $serve.TCP["$operatorPort"] }
$ours = $route -and $route.Handlers.Count -eq 1 -and $route.Handlers['/'].Proxy -ceq $upstream -and $listener.HTTPS
if (($route -or $listener) -and !$ours) {
    throw "Tailscale port $operatorPort is already configured for a different route."
}

if ($Action -eq 'Stop') {
    if ($ours) {
        & $tailscale serve "--https=$operatorPort" off
        if ($LASTEXITCODE -ne 0) { throw 'Could not remove the private Serve route.' }
    }
    return
}

if ($Action -eq 'Start') {
    $health = Invoke-RestMethod "$upstream/api/v1/health" -TimeoutSec 5
    if ($health.status -ne 'ok') { throw 'The candidate on port 5175 must be healthy first.' }

    if (!$ours) {
        & $tailscale serve --bg "--https=$operatorPort" $upstream
        if ($LASTEXITCODE -ne 0) { throw 'Could not start private Serve. Check administrator access and tailnet HTTPS.' }
    }
}
elseif (!$ours) {
    Write-Output 'The private route is stopped.'
    return
}

$confirmed = Read-TailscaleJson -Arguments @('serve', 'status', '--json')
if ($confirmed.Web[$authority].Handlers['/'].Proxy -cne $upstream -or
    ($confirmed.AllowFunnel -and (@($confirmed.AllowFunnel.Values) -contains $true))) {
    throw 'The expected private-only Serve route could not be verified.'
}

$landing = Invoke-WebRequest $privateUrl -TimeoutSec 15
$anonymous = Invoke-WebRequest "$privateUrl/api/v1/targets/external" -TimeoutSec 15 -SkipHttpErrorCheck
if ($landing.StatusCode -ne 200 -or $anonymous.StatusCode -ne 401) {
    throw 'Private frontend and anonymous-rejection checks did not return 200 and 401.'
}
[pscustomobject]@{ Url = $privateUrl; Frontend = $landing.StatusCode; AnonymousApi = $anonymous.StatusCode }
