<#
.SYNOPSIS
    Restore a Kulakan PostgreSQL custom-format backup into an ISOLATED target database.
.DESCRIPTION
    Safety Guardrails:
    - Verifies SHA-256 checksum if `<BackupFile>.sha256` exists.
    - STRICTLY BLOCKS restoring into production unless `-AllowProductionRestore` is explicitly passed
      AND interactive confirmation is entered.
    - Never drops or modifies production automatically.
.EXAMPLE
    $env:RESTORE_TARGET_URL = "postgresql://postgres:<pw>@localhost:5432/kulakan_restore_test"
    .\infra\deployment\restore-postgres.ps1 -BackupFile .\backups\kulakan_staging_20261205T080000Z.dump
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,

    [Parameter(Mandatory = $false)]
    [string]$TargetDatabaseUrl = $env:RESTORE_TARGET_URL,

    [Parameter(Mandatory = $false)]
    [switch]$AllowProductionRestore
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Get-Command pg_restore -ErrorAction SilentlyContinue)) {
    Write-Error "pg_restore is not installed or not on PATH. Install PostgreSQL client tools first."
    exit 1
}

if (-not (Test-Path $BackupFile)) {
    Write-Error "Backup file not found: $BackupFile"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($TargetDatabaseUrl)) {
    Write-Error "Provide -TargetDatabaseUrl or set RESTORE_TARGET_URL pointing to an isolated restore database."
    exit 1
}

if (($TargetDatabaseUrl -match "prod") -and (-not $AllowProductionRestore)) {
    Write-Error "SAFETY BLOCK: Target database appears to be production. Restore to an isolated recovery DB first, or pass -AllowProductionRestore with written approval."
    exit 2
}

$ChecksumFile = "${BackupFile}.sha256"
if (Test-Path $ChecksumFile) {
    $Expected = ((Get-Content $ChecksumFile -TotalCount 1).Trim().Split(" "))[0]
    $Actual = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash
    if ($Actual -ne $Expected) {
        Write-Error "Checksum verification FAILED! Expected $Expected, got $Actual."
        exit 3
    }
    Write-Host "Checksum verified (SHA-256 OK)."
}

if ($AllowProductionRestore) {
    $Confirm = Read-Host "Type RESTORE-CONFIRMED to continue against target database"
    if ($Confirm -ne "RESTORE-CONFIRMED") {
        Write-Error "Restore aborted by operator."
        exit 4
    }
}

$PgUri = $TargetDatabaseUrl -replace "^postgresql\+psycopg://", "postgresql://"

Write-Host "Restoring $BackupFile into target database..."
& pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$PgUri" "$BackupFile"
if ($LASTEXITCODE -ne 0) {
    Write-Error "pg_restore exited with code $LASTEXITCODE"
    exit $LASTEXITCODE
}

Write-Host "Restore completed. Next steps: run 'alembic current', verify row counts & financial reconciliation."
