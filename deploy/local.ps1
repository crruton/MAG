# Локальный запуск одной командой: Docker Desktop, Multica (self-host) и стенд MAG.
#
#   powershell -File deploy/local.ps1 up       # поднять всё и дождаться готовности
#   powershell -File deploy/local.ps1 status   # что запущено
#   powershell -File deploy/local.ps1 down     # остановить, данные сохраняются
#   powershell -File deploy/local.ps1 down -StopDocker   # и выключить Docker Desktop
#
# Каталог Multica (клон github.com/multica-ai/multica с настроенным .env) —
# параметр -MulticaDir или переменная MAG_MULTICA_DIR. Без него поднимается только стенд MAG.
# Пароли стенда MAG генерируются в deploy/.env при первом запуске и не печатаются.

param(
    [ValidateSet('up', 'down', 'status')]
    [string]$Action = 'up',
    [string]$MulticaDir = $env:MAG_MULTICA_DIR,
    [switch]$StopDocker
)

$ErrorActionPreference = 'Stop'
$Deploy = $PSScriptRoot
$Compose = Join-Path $Deploy 'docker-compose.yml'
$EnvFile = Join-Path $Deploy '.env'

function Test-Docker {
    # В Windows PowerShell 5.1 stderr внешней команды при Stop становится исключением:
    # выключенный Docker — нормальный случай, а не ошибка скрипта.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Start-DockerDesktop {
    if (Test-Docker) { return }
    Write-Host 'Запуск Docker Desktop...'
    Start-Process -FilePath (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe')
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-Docker) { Write-Host 'Docker готов.'; return }
        Start-Sleep -Seconds 5
    }
    throw 'Docker Desktop не запустился за 5 минут.'
}

function New-Secret {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ([System.BitConverter]::ToString($bytes) -replace '-', '').ToLower()
}

function Initialize-EnvFile {
    if (Test-Path $EnvFile) { return }
    $text = "MAG_PG_PASSWORD=$(New-Secret)`nMAG_GRAFANA_PASSWORD=$(New-Secret)`n"
    [System.IO.File]::WriteAllText($EnvFile, $text, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Создан $EnvFile с новыми паролями (в git не попадает)."
}

function Sync-Telegram {
    # Канал Telegram включается, только когда в deploy/.env заданы оба значения.
    $target = Join-Path $Deploy 'grafana/provisioning/alerting/telegram.yaml'
    $text = [System.IO.File]::ReadAllText($EnvFile)
    $token = [regex]::Match($text, '(?m)^MAG_TELEGRAM_BOT_TOKEN=(\S+)')
    $chat = [regex]::Match($text, '(?m)^MAG_TELEGRAM_CHAT_ID=(\S+)')
    if ($token.Success -and $chat.Success) {
        # Значения вписываются строкой в кавычках: подстановка окружения Grafana
        # превращает id чата в число, а Telegram-интеграция ждёт строку.
        $quote = { param($v) '"' + ($v.Replace('\', '\\').Replace('"', '\"')) + '"' }
        $yaml = [System.IO.File]::ReadAllText((Join-Path $Deploy 'grafana/optional/telegram.yaml'))
        $yaml = $yaml.Replace('"__MAG_TELEGRAM_BOT_TOKEN__"', (& $quote $token.Groups[1].Value))
        $yaml = $yaml.Replace('"__MAG_TELEGRAM_CHAT_ID__"', (& $quote $chat.Groups[1].Value))
        [System.IO.File]::WriteAllText($target, $yaml, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host 'Оповещения: канал Telegram включён.'
    } elseif (Test-Path $target) {
        Remove-Item $target -Force
        Write-Host 'Оповещения: канал Telegram выключен (нет значений в deploy/.env).'
    }
}

function Wait-Url([string]$Name, [string]$Url) {
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -lt 500) { Write-Host "  $Name готов: $Url"; return }
        } catch { }
        Start-Sleep -Seconds 3
    }
    Write-Warning "$Name не ответил: $Url"
}

function Invoke-Multica([string[]]$Arguments) {
    if (-not $MulticaDir) { return }
    if (-not (Test-Path (Join-Path $MulticaDir 'docker-compose.selfhost.yml'))) {
        throw "В $MulticaDir нет docker-compose.selfhost.yml"
    }
    Push-Location $MulticaDir
    try { docker compose -f docker-compose.selfhost.yml @Arguments } finally { Pop-Location }
}

switch ($Action) {
    'up' {
        Start-DockerDesktop
        Initialize-EnvFile
        Sync-Telegram
        if ($MulticaDir) {
            Write-Host 'Multica...'
            Invoke-Multica @('up', '-d')
        }
        Write-Host 'Стенд MAG...'
        docker compose -f $Compose --env-file $EnvFile up -d
        if ($MulticaDir) {
            Wait-Url 'Multica API' 'http://127.0.0.1:8085/health'
            Wait-Url 'Multica web' 'http://127.0.0.1:4500/'
        }
        Wait-Url 'Grafana' 'http://127.0.0.1:3000/api/health'
        Write-Host ''
        Write-Host 'Для команд mag в этом окне:'
        Write-Host '  $env:MAG_PG_DSN = "postgresql://mag:<MAG_PG_PASSWORD из deploy/.env>@127.0.0.1:5432/mag"'
        Write-Host '  $env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://127.0.0.1:4318"'
        Write-Host '  $env:MAG_S3_ENDPOINT = "http://127.0.0.1:8333"'
        Write-Host 'Grafana: http://127.0.0.1:3000 (admin, пароль MAG_GRAFANA_PASSWORD из deploy/.env)'
    }
    'down' {
        if (-not (Test-Docker)) { Write-Host 'Docker не запущен.'; return }
        docker compose -f $Compose --env-file $EnvFile stop
        if ($MulticaDir) { Invoke-Multica @('stop') }
        if ($StopDocker) { docker desktop stop }
        Write-Host 'Остановлено. Данные сохранены в томах Docker.'
    }
    'status' {
        if (-not (Test-Docker)) { Write-Host 'Docker не запущен.'; return }
        docker compose -f $Compose --env-file $EnvFile ps --format 'table {{.Service}}\t{{.Status}}'
        if ($MulticaDir) { Invoke-Multica @('ps', '--format', 'table {{.Service}}\t{{.Status}}') }
    }
}
