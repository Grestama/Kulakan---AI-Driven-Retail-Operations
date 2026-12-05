<#
.SYNOPSIS
    Non-AI deployment health & smoke probe for Kulakan Backend and Frontend.
.DESCRIPTION
    Verifies liveness, database readiness, security headers, CORS response, and frontend reachability
    WITHOUT invoking any AI inference, model loading, or paid API.
.EXAMPLE
    .\infra\monitoring\health-probe.ps1 -BackendUrl http://localhost:8000 -FrontendUrl http://localhost:3000
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$BackendUrl = "http://localhost:8000",

    [Parameter(Mandatory = $false)]
    [string]$FrontendUrl = "http://localhost:3000",

    [Parameter(Mandatory = $false)]
    [int]$TimeoutSeconds = 10
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$BackendBase = $BackendUrl.TrimEnd("/")
$FrontendBase = $FrontendUrl.TrimEnd("/")
$Failures = 0

function Invoke-Probe {
    param([string]$Name, [string]$Url, [hashtable]$Headers = @{})
    try {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $resp = Invoke-WebRequest -Uri $Url -Method Get -Headers $Headers -TimeoutSec $TimeoutSeconds -UseBasicParsing
        $sw.Stop()
        Write-Host "[PASS] $Name -> HTTP $($resp.StatusCode) ($($sw.ElapsedMilliseconds) ms)"
        return $resp
    } catch {
        Write-Warning "[FAIL] $Name ($Url) -> $($_.Exception.Message)"
        $script:Failures++
        return $null
    }
}

Write-Host "=== Kulakan Non-AI Deployment Health Probe ==="
$rootResp = Invoke-Probe -Name "Backend Root (/)" -Url "$BackendBase/"
$liveAlias = Invoke-Probe -Name "Backend Liveness Alias (/health)" -Url "$BackendBase/health"
$liveApi = Invoke-Probe -Name "Backend API Liveness (/api/v1/health/live)" -Url "$BackendBase/api/v1/health/live"
$readyAlias = Invoke-Probe -Name "Backend Readiness Alias (/ready)" -Url "$BackendBase/ready"
$readyApi = Invoke-Probe -Name "Backend API Readiness (/api/v1/health/ready)" -Url "$BackendBase/api/v1/health/ready"
$corsProbe = Invoke-Probe -Name "Backend CORS Check" -Url "$BackendBase/api/v1/health/live" -Headers @{ Origin = $FrontendBase }
$feLogin = Invoke-Probe -Name "Frontend Login Page (/login)" -Url "$FrontendBase/login"

if ($liveApi) {
    $xcto = $liveApi.Headers["X-Content-Type-Options"]
    $xfo = $liveApi.Headers["X-Frame-Options"]
    $rid = $liveApi.Headers["X-Request-ID"]
    Write-Host "  Headers -> X-Content-Type-Options=$xcto | X-Frame-Options=$xfo | X-Request-ID=$rid"
}

if ($corsProbe) {
    $acao = $corsProbe.Headers["Access-Control-Allow-Origin"]
    Write-Host "  CORS    -> Access-Control-Allow-Origin=$acao"
}

if ($readyApi) {
    Write-Host "  Ready   -> $($readyApi.Content)"
}

if ($Failures -gt 0) {
    Write-Error "Health probe completed with $Failures failure(s)."
    exit 1
}

Write-Host "All non-AI deployment health probes PASSED."
exit 0
