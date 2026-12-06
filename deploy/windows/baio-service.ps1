<#
.SYNOPSIS
    The BAIO as a Windows service: a task that brings the compose stack up when the server
    starts (as SYSTEM, without anyone logged in) and restarts it if it fails.

.DESCRIPTION
    The Windows counterpart of deploy/systemd/baio.service. Needs Docker Desktop (or Docker
    Engine) with docker compose, the repository at -Root and deploy\.env filled in.

      powershell -ExecutionPolicy Bypass -File deploy\windows\baio-service.ps1 install [-Root C:\baio] [-Llm vllm|ollama]
      powershell -ExecutionPolicy Bypass -File deploy\windows\baio-service.ps1 status
      powershell -ExecutionPolicy Bypass -File deploy\windows\baio-service.ps1 uninstall
#>

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('install', 'uninstall', 'status')]
    [string] $Command = 'status',
    [string] $Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
    [ValidateSet('', 'vllm', 'ollama')]
    [string] $Llm = ''
)

$ErrorActionPreference = 'Stop'
$TaskName = 'BAIO'

function Assert-Admin {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Abre o PowerShell como administrador.'
    }
}

switch ($Command) {
    'install' {
        Assert-Admin
        $compose = Join-Path $Root 'deploy\docker-compose.yml'
        $envFile = Join-Path $Root 'deploy\.env'
        if (-not (Test-Path $compose)) { throw "Não encontrei $compose (usa -Root)." }
        if (-not (Test-Path $envFile)) { throw "Falta $envFile: copia deploy\.env.example e preenche-o." }
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'O Docker não está instalado.' }
        $profileArgs = if ($Llm) { "--profile $Llm " } else { '' }
        $dockerArgs = "compose -f `"$compose`" ${profileArgs}up -d --build --remove-orphans"
        $action = New-ScheduledTaskAction -Execute 'docker' -Argument $dockerArgs -WorkingDirectory $Root
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 2) `
            -ExecutionTimeLimit (New-TimeSpan -Hours 1) -StartWhenAvailable
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest -LogonType ServiceAccount
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
            -Principal $principal -Description 'BAIO (assistente do Banco BAI): docker compose up' -Force | Out-Null
        Start-ScheduledTask -TaskName $TaskName
        Write-Host "[ok] BAIO instalado: arranca com o servidor ($Root)." -ForegroundColor Green
    }
    'uninstall' {
        Assert-Admin
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        }
        docker compose -f (Join-Path $Root 'deploy\docker-compose.yml') down
        Write-Host '[ok] BAIO removido (os dados ficam nos volumes do Docker).' -ForegroundColor Green
    }
    'status' {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if (-not $task) { Write-Host 'BAIO: não instalado.'; break }
        $info = Get-ScheduledTaskInfo -TaskName $TaskName
        Write-Host "BAIO: $($task.State), última execução $($info.LastRunTime) (resultado $($info.LastTaskResult))"
        docker compose -f (Join-Path $Root 'deploy\docker-compose.yml') ps
    }
}
