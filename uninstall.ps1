# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
# Takes Kernice away from Windows with one command in PowerShell, as if it had never been here:
#   irm https://raw.githubusercontent.com/qhero256/kernice/main/uninstall.ps1 | iex
# First Kernice puts back everything it changed, and then it goes away with everything it brought. Windows asks for your permission.
& {
    $ErrorActionPreference = 'Stop'
    $spanish = (Get-UICulture).TwoLetterISOLanguageName -eq 'es'
    function Say($en, $es) { Write-Host $(if ($spanish) { $es } else { $en }) }
    $at = Join-Path $(if ($env:ProgramW6432) { $env:ProgramW6432 } else { $env:ProgramFiles }) 'Kernice'
    $python = Join-Path $at 'python\python.exe'
    function Kernice { & $python -I -B (Join-Path $at 'app\kernice.py') @args }
    function Test-Opens {
        $ErrorActionPreference = 'SilentlyContinue'
        if (-not (Test-Path (Join-Path $at 'unins*.exe'))) { return $false }
        try { Kernice version 2>&1 | Out-Null; $LASTEXITCODE -eq 0 } catch { $false }
    }
    try {
        if (-not (Test-Opens)) {
            # its program, or the notes of what it changed, that «--keep» leaves
            if (-not ((Test-Path $at) -or (Test-Path (Join-Path $env:LOCALAPPDATA 'Kernice')))) { Say 'Kernice is not in this Windows: there is nothing to remove.' 'Kernice no está en este Windows: no hay nada que quitar.'; return }
            Say 'Kernice does not open, but it left something here. First it is put back whole, because only it knows how to return what it changed.' 'Kernice no abre, pero dejó algo aquí. Primero se vuelve a poner entero, porque solo él sabe devolver lo que cambió.'
            $near = if ($PSScriptRoot) { Join-Path $PSScriptRoot 'install.ps1' }
            $script = if ($near -and (Test-Path -LiteralPath $near)) { Get-Content -Raw -Encoding UTF8 -LiteralPath $near } else { Invoke-RestMethod 'https://raw.githubusercontent.com/qhero256/kernice/main/install.ps1' }
            Invoke-Expression $script
            if (-not (Test-Opens)) { Say 'It could not be put back. Nothing was removed.' 'No se pudo volver a poner. No se quitó nada.'; return }
        }
        Kernice uninstall --yes
        if ($LASTEXITCODE) { return }      # it has already said why
        # what deletes the files waits for Kernice to close, and goes on by itself
        for ($i = 0; $i -lt 180 -and (Test-Path (Join-Path $at 'unins*.exe')); $i++) { Start-Sleep 1 }
        if (Test-Path (Join-Path $at 'app')) { Say "Something of it is still in $at. Restart the PC and run this again." "Todavía queda algo en $at. Reinicia el PC y vuelve a ejecutar esto." }
        else { Say 'Done: nothing of Kernice is left.' 'Hecho: no queda nada de Kernice.' }
    } catch {
        Say "Kernice could not be removed: $_" "No se pudo quitar Kernice: $_"
    }
}
