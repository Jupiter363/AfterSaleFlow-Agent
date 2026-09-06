param(
    [Parameter(Mandatory = $true)][string]$EnvFile,
    [ValidateSet('Validate', 'Storage', 'Start')][string]$Stage = 'Validate',
    [string]$ProjectName = 'order-fulfillment-dispute-system',
    [switch]$UpgradeAfterVerifiedBackup
)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$config = Join-Path $repoRoot 'infra\compose\langfuse.yml'
$envPath = (Resolve-Path -LiteralPath $EnvFile).Path
if ($ProjectName -cnotmatch '^[a-z0-9][a-z0-9_-]+$') { throw 'Invalid Compose project' }
$argsBase = @('compose', '--project-name', $ProjectName, '--env-file', $envPath, '-f', $config)
# Parse in memory only: rendered Compose contains credentials and must never be printed.
$rendered = @(& docker @argsBase config --format json 2>$null)
if ($LASTEXITCODE -ne 0) { throw 'Langfuse configuration invalid; check private environment file' }
$model = ($rendered -join "`n") | ConvertFrom-Json
$expectedServices = @('langfuse', 'langfuse-worker', 'langfuse-postgresql', 'langfuse-clickhouse', 'langfuse-redis', 'langfuse-minio', 'langfuse-minio-init')
if (@(Compare-Object ($model.services.PSObject.Properties.Name | Sort-Object) ($expectedServices | Sort-Object)).Count) {
    throw 'Langfuse-only deployment scope mismatch'
}
$environment = $model.services.langfuse.environment
if ($environment.ENCRYPTION_KEY -cnotmatch '^[0-9a-fA-F]{64}$') { throw 'Langfuse encryption key must be 64 hex digits' }
foreach ($field in @('DATABASE_URL', 'SALT', 'NEXTAUTH_SECRET', 'CLICKHOUSE_PASSWORD', 'REDIS_AUTH', 'LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY', 'LANGFUSE_INIT_PROJECT_PUBLIC_KEY', 'LANGFUSE_INIT_PROJECT_SECRET_KEY', 'LANGFUSE_INIT_USER_PASSWORD')) {
    if ([string]::IsNullOrWhiteSpace($environment.$field) -or $environment.$field.Contains('__GENERATED_BY_CODEX__')) {
        throw "Langfuse secret is missing: $field"
    }
}
if ($Stage -eq 'Validate') { Write-Output 'LANGFUSE_CONFIG_VALID'; exit 0 }
if ($Stage -eq 'Start') {
    $existing = @(& docker @argsBase ps -a -q langfuse)
    if ($LASTEXITCODE -ne 0 -or $existing.Count -gt 1) { throw 'Ambiguous existing Langfuse deployment' }
    if ($existing.Count -eq 1) {
        $current = @(& docker inspect $existing[0] | ConvertFrom-Json)[0]
        if ($LASTEXITCODE -ne 0) { throw 'Cannot verify existing Langfuse image' }
        if ($current.Config.Image -cne $model.services.langfuse.image -and -not $UpgradeAfterVerifiedBackup) {
            throw 'Langfuse image change requires verified backup/restore and explicit -UpgradeAfterVerifiedBackup'
        }
    }
}
$services = if ($Stage -eq 'Storage') {
    @('langfuse-postgresql', 'langfuse-clickhouse', 'langfuse-redis', 'langfuse-minio')
} else { $expectedServices }
# No --remove-orphans, down, volume deletion, pulls, or all-service root deployment.
# For a v2 upgrade, restore and verify the backup after Storage, BEFORE Start.
& docker @argsBase up -d --no-deps --pull never @services
if ($LASTEXITCODE -ne 0) { throw 'Langfuse scoped startup failed' }
