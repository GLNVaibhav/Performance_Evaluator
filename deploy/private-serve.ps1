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

# Verify TLS and the expected host even when the laptop opts out of tailnet DNS.
$ipv4 = @($device.TailscaleIPs | Where-Object { $_ -match '^100\.\d{1,3}\.\d{1,3}\.\d{1,3}$' }) | Select-Object -First 1
if (!$ipv4) { throw 'The device lacks an active tailnet IPv4 address.' }
$curl = Join-Path $env:SystemRoot 'System32/curl.exe'
function Get-PrivateStatus([string]$Path) {
    $metadata = & $curl --noproxy '*' --resolve "${authority}:${ipv4}" --silent --show-error --max-time 15 --output NUL --write-out '%{http_code} %{ssl_verify_result}' "$privateUrl$Path"
    if ($LASTEXITCODE -ne 0 -or $metadata -notmatch '^([0-9]{3}) 0$') {
        throw 'The local private HTTPS certificate or route could not be verified.'
    }
    return [int]$Matches[1]
}

$landing = Get-PrivateStatus '/'
$anonymous = Get-PrivateStatus '/api/v1/targets/external'
if ($landing -ne 200 -or $anonymous -ne 401) {
    throw 'Private frontend and anonymous-rejection checks did not return 200 and 401.'
}
[pscustomobject]@{ Url = $privateUrl; Frontend = $landing; AnonymousApi = $anonymous }
