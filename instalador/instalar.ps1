# Installs Finanças for the current Windows user, no administrator rights needed:
# Python (via winget when missing), app files, virtual environment, shortcuts and an entry
# in "Apps instalados" with an uninstaller. Running it again updates the app and keeps the data.
# The parameters exist for automated tests; a normal install uses the defaults.
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\Financas'),
    [string]$VenvDir = (Join-Path $env:LOCALAPPDATA 'ControleFinanceiro\.venv'),
    [string]$DesktopDir = [Environment]::GetFolderPath('Desktop'),
    [string]$StartMenuDir = [Environment]::GetFolderPath('Programs'),
    [switch]$NoRegistry,
    [switch]$NoLaunch,
    [switch]$Unattended
)

$ErrorActionPreference = 'Stop'
$AppName = 'Finanças'
$Version = '1.2.0'
$Source = Split-Path -Parent $PSScriptRoot
$UninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ControleFinanceiro'

function Write-Step([string]$text) { Write-Host ''; Write-Host "  >> $text" -ForegroundColor Magenta }
function Write-Ok([string]$text) { Write-Host "     $text" -ForegroundColor Green }

function Show-Message([string]$text, [string]$icon = 'Information') {
    if ($Unattended) { Write-Host $text; return }
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($text, $AppName, 'OK', $icon)
}

function Test-Python([string]$exe, [string[]]$prefix = @()) {
    try {
        & $exe @prefix -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Python {
    if ((Get-Command py -ErrorAction SilentlyContinue) -and (Test-Python 'py' @('-3'))) {
        return @{ Exe = 'py'; Prefix = @('-3') }
    }
    $candidates = @((Get-Command python -ErrorAction SilentlyContinue).Source)
    $candidates += Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Filter python.exe -Recurse -Depth 1 -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | ForEach-Object FullName
    foreach ($exe in $candidates | Where-Object { $_ -and $_ -notlike '*WindowsApps*' }) {
        if (Test-Python $exe) { return @{ Exe = $exe; Prefix = @() } }
    }
    return $null
}

function Install-Python {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Start-Process 'https://www.python.org/downloads/'
        throw ('Não consegui instalar o Python automaticamente neste computador. ' +
               'Abri a página de download: instale o Python, marque "Add python.exe to PATH" ' +
               'na primeira tela e rode o instalador do Finanças de novo.')
    }
    Write-Ok 'Baixando e instalando o Python (pode levar alguns minutos)...'
    & winget install --exact --id Python.Python.3.13 --scope user --silent `
        --accept-package-agreements --accept-source-agreements | Out-Host
    $found = Find-Python
    if (-not $found) { throw 'O Python foi instalado, mas não foi encontrado. Reinicie o computador e rode o instalador de novo.' }
    return $found
}

function Copy-App {
    New-Item -ItemType Directory -Force $InstallDir | Out-Null
    if ((Resolve-Path $Source).Path -eq (Resolve-Path $InstallDir).Path) { return }
    $items = @('Aplicativo', 'exemplos', 'instalador', 'docs', 'README.md', 'Abrir Financas.bat')
    foreach ($item in $items) {
        $from = Join-Path $Source $item
        if (-not (Test-Path $from)) { continue }
        if ((Get-Item $from).PSIsContainer) {
            # /XD keeps the user's data and caches; the data folder is never overwritten.
            & robocopy $from (Join-Path $InstallDir $item) /E /NFL /NDL /NJH /NJS /NP `
                /XD data __pycache__ .pytest_cache .ruff_cache | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Falha ao copiar $item (robocopy $LASTEXITCODE)" }
        } else {
            Copy-Item $from $InstallDir -Force
        }
    }
    $global:LASTEXITCODE = 0
}

function New-Venv($python) {
    $venvPython = Join-Path $VenvDir 'Scripts\python.exe'
    if (-not (Test-Path $venvPython)) {
        Write-Ok 'Criando o ambiente do aplicativo...'
        & $python.Exe @($python.Prefix) -m venv $VenvDir
        if ($LASTEXITCODE -ne 0) { throw 'Não consegui criar o ambiente do Python.' }
    }
    $requirements = Join-Path $InstallDir 'Aplicativo\requirements.txt'
    $marker = Join-Path $VenvDir 'requirements.installed'
    $same = (Test-Path $marker) -and ((Get-FileHash $marker).Hash -eq (Get-FileHash $requirements).Hash)
    if (-not $same) {
        Write-Ok 'Instalando os componentes (precisa de internet)...'
        & $venvPython -m pip install --disable-pip-version-check -q -r $requirements
        if ($LASTEXITCODE -ne 0) { throw 'Não consegui instalar os componentes. Confira a internet e tente de novo.' }
        Copy-Item $requirements $marker -Force
    }
    return $venvPython
}

function New-Shortcut([string]$path, [string]$target, [string]$arguments, [string]$workDir, [string]$icon, [string]$description) {
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $shortcut.TargetPath = $target
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $workDir
    $shortcut.IconLocation = $icon
    $shortcut.Description = $description
    $shortcut.Save()
}

function Register-App([string]$icon) {
    if ($NoRegistry) { return }
    $uninstall = Join-Path $InstallDir 'instalador\desinstalar.ps1'
    New-Item -Force $UninstallKey | Out-Null
    $values = @{
        DisplayName = $AppName; DisplayVersion = $Version; Publisher = 'Controle Financeiro'
        DisplayIcon = $icon; InstallLocation = $InstallDir; NoModify = 1; NoRepair = 1
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$uninstall`""
        EstimatedSize = [int]((Get-ChildItem $InstallDir -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
    }
    foreach ($name in $values.Keys) { Set-ItemProperty $UninstallKey -Name $name -Value $values[$name] }
}

try {
    $Host.UI.RawUI.WindowTitle = "Instalador do $AppName"
    Write-Host ''
    Write-Host "  Instalador do $AppName $Version" -ForegroundColor Magenta
    Write-Host '  Tudo fica só neste computador. Não feche esta janela até terminar.'

    Write-Step '1/4  Verificando o Python'
    $python = Find-Python
    if ($python) { Write-Ok 'Python encontrado.' } else { $python = Install-Python; Write-Ok 'Python instalado.' }

    Write-Step "2/4  Copiando o aplicativo para $InstallDir"
    Copy-App
    Write-Ok 'Arquivos copiados (seus dados, se existirem, foram mantidos).'

    Write-Step '3/4  Preparando o ambiente'
    $venvPython = New-Venv $python
    Write-Ok 'Ambiente pronto.'

    Write-Step '4/4  Criando os atalhos'
    $appDir = Join-Path $InstallDir 'Aplicativo'
    $icon = Join-Path $appDir 'financas\web\static\favicon.ico'
    $pythonw = Join-Path $VenvDir 'Scripts\pythonw.exe'
    foreach ($dir in @($DesktopDir, $StartMenuDir)) {
        New-Shortcut (Join-Path $dir "$AppName.lnk") $pythonw '-m financas.launcher' $appDir $icon 'Controle financeiro pessoal'
    }
    Register-App $icon
    Write-Ok 'Atalho "Finanças" criado na área de trabalho e no menu Iniciar.'

    if (-not $NoLaunch) { Start-Process $pythonw -ArgumentList '-m financas.launcher' -WorkingDirectory $appDir }
    Show-Message ("Pronto! O $AppName foi instalado.`n`nEle vai abrir no navegador, já com dados de exemplo para você conhecer. " +
                  "Para usar os seus, vá em Dados > Apagar tudo.`n`nDepois, abra pelo atalho Finanças na área de trabalho.")
    exit 0
} catch {
    Write-Host ''
    Write-Host "  Erro: $($_.Exception.Message)" -ForegroundColor Red
    Show-Message "Não foi possível concluir a instalação.`n`n$($_.Exception.Message)" 'Error'
    exit 1
}
