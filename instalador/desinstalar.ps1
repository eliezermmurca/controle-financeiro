# Removes Finanças for the current user. The user's data is kept (moved to Documents)
# unless they explicitly choose to delete it. The parameters exist for automated tests.
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\Financas'),
    [string]$VenvDir = (Join-Path $env:LOCALAPPDATA 'ControleFinanceiro\.venv'),
    [string]$DesktopDir = [Environment]::GetFolderPath('Desktop'),
    [string]$StartMenuDir = [Environment]::GetFolderPath('Programs'),
    [string]$KeepDataIn = [Environment]::GetFolderPath('MyDocuments'),
    [switch]$NoRegistry,
    [ValidateSet('ask', 'keep', 'delete')][string]$Data = 'ask',
    [switch]$Unattended
)

$ErrorActionPreference = 'Stop'
$AppName = 'Finanças'
$UninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ControleFinanceiro'
Set-Location $env:TEMP  # the install folder is about to be removed
Add-Type -AssemblyName System.Windows.Forms

function Ask([string]$text, [string]$buttons = 'YesNo', [string]$icon = 'Question') {
    return [System.Windows.Forms.MessageBox]::Show($text, "Desinstalar $AppName", $buttons, $icon)
}

if ($Data -eq 'ask') {
    $sure = Ask "Desinstalar o $AppName deste computador?" 'YesNo'
    if ($sure -ne 'Yes') { exit 0 }
    $erase = Ask ("Apagar também os seus dados (lançamentos, investimentos, metas)?`n`n" +
                  "Sim: apaga tudo.`nNão: guarda uma cópia em Documentos.") 'YesNo' 'Warning'
    $Data = if ($erase -eq 'Yes') { 'delete' } else { 'keep' }
}

# Stop the app if it is running in the background.
$venvRoot = (Resolve-Path $VenvDir -ErrorAction SilentlyContinue).Path
if ($venvRoot) {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
        Where-Object { $_.ExecutablePath -like "$venvRoot*" -and $_.CommandLine -like '*financas*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 500
}

$dataDir = Join-Path $InstallDir 'Aplicativo\data'
$kept = $null
if ((Test-Path $dataDir) -and $Data -eq 'keep') {
    $kept = Join-Path $KeepDataIn ("$AppName - dados " + (Get-Date -Format 'yyyy-MM-dd_HHmm'))
    New-Item -ItemType Directory -Force $KeepDataIn | Out-Null
    Copy-Item $dataDir $kept -Recurse  # copy first: the original is removed only with the app

}

foreach ($dir in @($DesktopDir, $StartMenuDir)) {
    Remove-Item (Join-Path $dir "$AppName.lnk") -Force -ErrorAction SilentlyContinue
}
Remove-Item $VenvDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
if (-not $NoRegistry) { Remove-Item $UninstallKey -Recurse -Force -ErrorAction SilentlyContinue }

$done = "O $AppName foi desinstalado."
if ($kept) { $done += "`n`nSeus dados foram guardados em:`n$kept`n`nPara voltar a usá-los, reinstale e copie essa pasta para Aplicativo\data." }
if ($Unattended) { Write-Host $done } else { [void](Ask $done 'OK' 'Information') }
exit 0
