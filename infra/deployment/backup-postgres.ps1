<#
.SYNOPSIS
    Create a compressed PostgreSQL backup (pg_dump custom format) with SHA-256 checksum.
.DESCRIPTION
    Supports Supabase PostgreSQL or standard PostgreSQL. Never logs credentials.
    Requires `pg_dump` (PostgreSQL client tools) installed on the operator host.
.EXAMPLE
    $env:BACKUP_DATABASE_URL = "postgresql://postgres:<pw>@db.<ref>.supabase.co:5432/postgres?sslmode=require"
    .\infra\deployment\backup-postgres.ps1 -Environment staging -OutputDir .\backups
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("development", "staging", "production")]
    [string]$Environment,

    [Parameter(Mandatory = $false)]
    [string]$OutputDir = ".\backups",

    [Parameter(Mandatory = $false)]
    [string]$DatabaseUrl = $env:BACKUP_DATABASE_URL
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Get-Command pg_dump -ErrorAction SilentlyContinue)) {
    Write-Error "pg_dump is not installed or not on PATH. Install PostgreSQL client tools before running backups."
    exit 1
}

if ([string]::IsNullOrWhiteSpace($DatabaseUrl)) {
    Write-Error "Provide -DatabaseUrl or set BACKUP_DATABASE_URL (prefer direct port 5432 URL with sslmode=require)."
    exit 1
}

# Normalize SQLAlchemy dialect prefix if passed from DATABASE_DIRECT_URL
$PgUri = $DatabaseUrl -replace "^postgresql\+psycopg://", "postgresql://"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$BackupFile = Join-Path $OutputDir "kulakan_${Environment}_${Timestamp}.dump"
$ChecksumFile = "${BackupFile}.sha256"

Write-Host "Starting PostgreSQL backup for environment='$Environment' -> $BackupFile"
& pg_dump --format=custom --compress=6 --no-owner --no-privileges --file="$BackupFile" "$PgUri"
if ($LASTEXITCODE -ne 0) {
    Write-Error "pg_dump exited with code $LASTEXITCODE"
    exit $LASTEXITCODE
}

$Hash = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash
"$Hash  $(Split-Path -Leaf $BackupFile)" | Set-Content -Path $ChecksumFile -Encoding UTF8

$SizeKB = [math]::Round((Get-Item $BackupFile).Length / 1KB, 2)
Write-Host "Backup completed successfully: $BackupFile (${SizeKB} KB)"
Write-Host "SHA-256 recorded in: $ChecksumFile"
