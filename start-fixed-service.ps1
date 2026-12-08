param()

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$envFile = Join-Path $project '.env.fixed'
$tokenFile = Join-Path $project '.cloudflared-token'
$tunnelExe = Join-Path $project 'bin/cloudflared.exe'
$pythonExe = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
$logDir = Join-Path $project '.runtime'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

foreach ($required in @($envFile, $tokenFile, $tunnelExe, $pythonExe)) {
    if (-not (Test-Path -LiteralPath $required)) {
        Add-Content -LiteralPath (Join-Path $logDir 'startup.log') -Value "$(Get-Date -Format o) Missing: $required"
        exit 1
    }
}

foreach ($line in Get-Content -LiteralPath $envFile) {
    if ($line -match '^([A-Z_]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$env:ARCHIVE_BIND = '127.0.0.1'
$env:ARCHIVE_DUAL_LOOPBACK = '1'
$env:ARCHIVE_DATA = Join-Path $project 'data'
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
$localPackages = Join-Path $logDir 'python-packages'
if (Test-Path -LiteralPath $localPackages) {
    $env:PYTHONPATH = if ($env:PYTHONPATH) { "$localPackages;$env:PYTHONPATH" } else { $localPackages }
}
$wordPackages = Join-Path $logDir 'word-python'
if (Test-Path -LiteralPath $wordPackages) {
    $env:PYTHONPATH = if ($env:PYTHONPATH) { "$wordPackages;$env:PYTHONPATH" } else { $wordPackages }
}

$serverReady = netstat -ano -p tcp | Select-String '^\s*TCP\s+127\.0\.0\.1:8765\s+\S+\s+LISTENING\s+\d+\s*$'
if (-not $serverReady) {
    Start-Process -FilePath $pythonExe -ArgumentList '-m backend.server' -WorkingDirectory $project -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'server.out.log') -RedirectStandardError (Join-Path $logDir 'server.err.log')
}

$tunnelRunning = Get-Process -Name 'cloudflared','cloudflared-codex' -ErrorAction SilentlyContinue
if (-not $tunnelRunning) {
    $quotedTokenFile = '"' + $tokenFile + '"'
    Start-Process -FilePath $tunnelExe -ArgumentList @('tunnel', 'run', '--token-file', $quotedTokenFile) -WorkingDirectory $project -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'tunnel.out.log') -RedirectStandardError (Join-Path $logDir 'tunnel.err.log')
}

Add-Content -LiteralPath (Join-Path $logDir 'startup.log') -Value "$(Get-Date -Format o) Startup check complete"
