# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# Kernice for Windows, with one command in PowerShell:
#   irm https://raw.githubusercontent.com/qhero256/kernice/main/install.ps1 | iex
# To remove it, as if it had never been here:
#   irm https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.ps1 | iex
# It downloads the installer, checks it and opens it; Windows asks for your permission.
& {
    $ErrorActionPreference = 'Stop'
    $from = if ($env:KERNICE_FROM) { $env:KERNICE_FROM } else { 'https://github.com/qhero256/kernice/releases/latest/download' }
    $spanish = (Get-UICulture).TwoLetterISOLanguageName -eq 'es'
    function Say($en, $es) { Write-Host $(if ($spanish) { $es } else { $en }) }
    if ([Environment]::OSVersion.Version.Major -lt 10) { Say 'Kernice needs Windows 10 or 11.' 'Kernice necesita Windows 10 u 11.'; return }
    $ProgressPreference = 'SilentlyContinue'      # with its bar, PowerShell 5 downloads many times slower
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $folder = Join-Path ([IO.Path]::GetTempPath()) ('kernice-' + [guid]::NewGuid())
    New-Item -ItemType Directory $folder | Out-Null
    try {
        function Get-One($name) {
            $to = Join-Path $folder $name
            if (Test-Path -LiteralPath $from) { Copy-Item (Join-Path $from $name) $to } else { Invoke-WebRequest "$from/$name" -OutFile $to -UseBasicParsing }
            $to
        }
        $sum, $name = (Get-Content (Get-One 'SHA256SUMS') | Where-Object { $_ -match '^[0-9a-f]{64} [ *][\w.-]+-setup\.exe$' } | Select-Object -First 1) -split ' [ *]'
        if (-not $name) { throw 'SHA256SUMS' }
        Say "Downloading $name" "Descargando $name"
        $exe = Get-One $name
        if ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -ne $sum) { Say 'What was downloaded is not whole. Nothing was installed: run this again.' 'Lo descargado no llegó entero. No se instaló nada: vuelve a ejecutar esto.'; return }
        Say 'Installing. Windows will ask for your permission.' 'Instalando. Windows te pedirá permiso.'
        $done = Start-Process $exe '/SILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
        if ($done.ExitCode) { Say "Kernice was not installed ($($done.ExitCode))." "Kernice no se instaló ($($done.ExitCode))."; return }
        Say 'Kernice is ready: you have it in the start menu and on the desktop.' 'Kernice está listo: lo tienes en el menú de inicio y en el escritorio.'
    } catch {
        Say "Kernice could not be downloaded or installed: $_" "No se pudo descargar o instalar Kernice: $_"
    } finally {
        Remove-Item -Recurse -Force $folder -ErrorAction SilentlyContinue
    }
}
