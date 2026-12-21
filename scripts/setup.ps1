$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root '.env'
if (Test-Path -LiteralPath $target) {
    Write-Host 'Kept existing .env'
    exit 0
}
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$password = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
$template = Get-Content -Raw -LiteralPath (Join-Path $root '.env.example')
$contents = $template.Replace('POSTGRES_PASSWORD=', "POSTGRES_PASSWORD=$password")
New-Item -Path $target -ItemType File -Value $contents -ErrorAction Stop | Out-Null
Write-Host 'Created local .env'
