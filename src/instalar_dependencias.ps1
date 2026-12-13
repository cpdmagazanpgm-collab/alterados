# Windows PowerShell 5.1. Executado por INICIAR.bat.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$appRoot = Split-Path -Parent $PSScriptRoot
$taskTranscript = $false
$taskResult = 1

function Invoke-Checked {
    param([string]$Executable, [string[]]$NativeArguments, [string]$Etapa)
    Write-Host "`n$Etapa" -ForegroundColor Cyan
    $taskOldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $Executable @NativeArguments 2>&1 | ForEach-Object { Write-Host $_ }
        $taskExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $taskOldPreference
    }
    if ($taskExit -ne 0) { throw "$Etapa - falhou com codigo $taskExit." }
}

function Test-Python {
    param([string]$Executable, [string[]]$PrefixArguments = @())
    $taskOldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $taskProbe = "import sys, struct, ssl, venv, ensurepip, tkinter; assert (3, 10) <= sys.version_info[:2] < (3, 15); assert struct.calcsize('P') == 8; print(sys.executable)"
        $taskOutput = @(& $Executable @PrefixArguments -I -c $taskProbe 2>$null)
        if ($LASTEXITCODE -eq 0 -and $taskOutput.Count -gt 0) {
            $taskPath = [string]$taskOutput[-1]
            if (Test-Path -LiteralPath $taskPath -PathType Leaf) { return $taskPath }
        }
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $taskOldPreference
    }
    return $null
}

function Find-Python {
    $taskLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($taskLauncher) {
        foreach ($taskVersion in @('-3.13', '-3.12', '-3.14', '-3.11', '-3.10', '-3')) {
            $taskFound = Test-Python -Executable $taskLauncher.Source -PrefixArguments @($taskVersion)
            if ($taskFound) { return $taskFound }
        }
    }
    foreach ($taskCommandName in @('python.exe', 'python3.exe')) {
        $taskCommand = Get-Command $taskCommandName -ErrorAction SilentlyContinue
        if ($taskCommand -and $taskCommand.Source -notmatch '\\WindowsApps\\') {
            $taskFound = Test-Python -Executable $taskCommand.Source
            if ($taskFound) { return $taskFound }
        }
    }
    $taskBases = @()
    if ($env:LOCALAPPDATA) { $taskBases += (Join-Path $env:LOCALAPPDATA 'Programs\Python') }
    if ($env:ProgramFiles) { $taskBases += $env:ProgramFiles }
    foreach ($taskBase in $taskBases) {
        if (-not (Test-Path -LiteralPath $taskBase -PathType Container)) { continue }
        $taskFolders = Get-ChildItem -LiteralPath $taskBase -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '^Python3(10|11|12|13|14)$' } |
            Sort-Object Name -Descending
        foreach ($taskFolder in $taskFolders) {
            $taskCandidate = Join-Path $taskFolder.FullName 'python.exe'
            if (Test-Path -LiteralPath $taskCandidate -PathType Leaf) {
                $taskFound = Test-Python -Executable $taskCandidate
                if ($taskFound) { return $taskFound }
            }
        }
    }
    return $null
}

function Install-CppRuntime {
    Write-Host 'Foi detectada uma falha de DLL. Preparando o Microsoft Visual C++ x64 oficial.'
    $taskDownload = Join-Path ([System.IO.Path]::GetTempPath()) ('alterados_vcredist_' + [guid]::NewGuid().ToString('N') + '.exe')
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri 'https://aka.ms/vc14/vc_redist.x64.exe' -OutFile $taskDownload
        $taskSignature = Get-AuthenticodeSignature -LiteralPath $taskDownload
        if ($taskSignature.Status -ne 'Valid' -or $taskSignature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
            throw 'Nao foi possivel validar a assinatura Microsoft do instalador Visual C++.'
        }
        $taskProcess = Start-Process -FilePath $taskDownload -ArgumentList @('/install', '/passive', '/norestart') -Verb RunAs -Wait -PassThru
        if ($taskProcess.ExitCode -notin @(0, 1638, 3010)) {
            throw "O instalador Visual C++ retornou codigo $($taskProcess.ExitCode)."
        }
        if ($taskProcess.ExitCode -eq 3010) {
            Write-Host 'O Windows informou que uma reinicializacao pode ser necessaria.' -ForegroundColor Yellow
        }
    } finally {
        if (Test-Path -LiteralPath $taskDownload) { Remove-Item -LiteralPath $taskDownload -Force -ErrorAction SilentlyContinue }
    }
}

try {
    Set-Location -LiteralPath $appRoot
    $taskLogDir = Join-Path $appRoot 'logs'
    New-Item -ItemType Directory -Path $taskLogDir -Force | Out-Null
    Start-Transcript -LiteralPath (Join-Path $taskLogDir 'instalacao.log') -Append | Out-Null
    $taskTranscript = $true
    Write-Host 'INSTALACAO DO ALTERADOS PDF (somente na primeira vez)' -ForegroundColor Cyan
    Write-Host 'Verificando Python, Tkinter, pip e o componente de PDF.'
    foreach ($taskFile in @(
        'requirements.txt',
        'src\separar_departamentos.py',
        'src\verificar_ambiente.py',
        'src\capa_ods.py',
        'src\interface_grafica.py',
        'assets\CAPA_DE_ALTERACAO.ods'
    )) {
        if (-not (Test-Path -LiteralPath (Join-Path $appRoot $taskFile) -PathType Leaf)) {
            throw "Arquivo ausente: $taskFile. Extraia todos os arquivos do ZIP para a mesma pasta."
        }
    }
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw 'Este pacote foi preparado para Windows 10 ou 11 de 64 bits.'
    }
    $taskVenv = Join-Path $appRoot '.venv'
    $taskVenvPython = Join-Path $taskVenv 'Scripts\python.exe'
    $taskVenvOk = $null
    if (Test-Path -LiteralPath $taskVenvPython -PathType Leaf) {
        $taskVenvOk = Test-Python -Executable $taskVenvPython
    }
    if (-not $taskVenvOk) {
        $taskPython = Find-Python
        if (-not $taskPython) {
            $taskWinget = Get-Command winget.exe -ErrorAction SilentlyContinue
            if (-not $taskWinget) {
                throw ('Python compativel e WinGet nao foram encontrados. Instale o Python 3.13 x64 completo em ' +
                    'https://www.python.org/downloads/windows/ com pip e Tcl/Tk, e abra este BAT novamente.')
            }
            Invoke-Checked -Executable $taskWinget.Source -NativeArguments @(
                'install', '--id', 'Python.Python.3.13', '--exact', '--source', 'winget',
                '--scope', 'user', '--architecture', 'x64', '--silent',
                '--accept-package-agreements', '--accept-source-agreements'
            ) -Etapa 'Instalando o Python 3.13 x64 oficial para este usuario...'
            $taskPython = Find-Python
            if (-not $taskPython) {
                throw 'O Python foi instalado, mas pip/Tkinter ainda nao foram encontrados. Consulte logs\instalacao.log e repare a instalacao completa do Python.'
            }
        }
        if (Test-Path -LiteralPath $taskVenv) {
            $taskBackup = '.venv_anterior_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N').Substring(0, 6)
            Rename-Item -LiteralPath $taskVenv -NewName $taskBackup
            Write-Host "O ambiente anterior foi preservado em $taskBackup."
        }
        Invoke-Checked -Executable $taskPython -NativeArguments @('-I', '-m', 'venv', $taskVenv) -Etapa 'Criando o ambiente do aplicativo...'
    }
    Invoke-Checked -Executable $taskVenvPython -NativeArguments @('-I', '-m', 'ensurepip', '--upgrade') -Etapa 'Conferindo o instalador pip...'
    Invoke-Checked -Executable $taskVenvPython -NativeArguments @('-I', '-m', 'pip', '--disable-pip-version-check',
        'install', '--upgrade', '--only-binary=:all:', '--retries', '3', '--timeout', '30', 'pip') -Etapa 'Atualizando o pip...'
    Invoke-Checked -Executable $taskVenvPython -NativeArguments @('-I', '-m', 'pip', '--disable-pip-version-check',
        'install', '--only-binary=:all:', '--retries', '3', '--timeout', '30',
        '-r', (Join-Path $appRoot 'requirements.txt')) -Etapa 'Instalando o componente PDF usado nos testes...'

    $taskOldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $taskImportOutput = @(& $taskVenvPython -I -c 'import pymupdf' 2>&1)
        $taskImportExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $taskOldPreference
    }
    if ($taskImportExit -ne 0 -and (($taskImportOutput | Out-String) -match 'DLL|MSVCP|VCRUNTIME')) {
        Install-CppRuntime
    }
    Invoke-Checked -Executable $taskVenvPython -NativeArguments @('-I', '-m', 'pip', 'check') -Etapa 'Verificando consistencia das dependencias...'
    Invoke-Checked -Executable $taskVenvPython -NativeArguments @('-I', (Join-Path $appRoot 'src\verificar_ambiente.py')) -Etapa 'Testando as duas abas e a leitura/geracao de PDF...'
    try {
        $taskShortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
            (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Alterados PDF.lnk'))
        $taskShortcut.TargetPath = Join-Path $appRoot 'INICIAR.bat'
        $taskShortcut.WorkingDirectory = $appRoot
        $taskShortcut.WindowStyle = 7
        $taskShortcut.IconLocation = (Join-Path $appRoot 'assets\icone.ico') + ',0'
        $taskShortcut.Save()
        Write-Host 'Atalho "Alterados PDF" criado na area de trabalho.'
    } catch {
        Write-Host 'Nao foi possivel criar o atalho; use o INICIAR.bat.' -ForegroundColor Yellow
    }
    Write-Host "`nINSTALACAO CONCLUIDA E VERIFICADA." -ForegroundColor Green
    $taskResult = 0
} catch {
    Write-Host "`nA INSTALACAO NAO FOI CONCLUIDA." -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    Write-Host 'Confira a internet e a permissao para gravar nesta pasta. Os detalhes ficam em logs\instalacao.log.'
} finally {
    if ($taskTranscript) { Stop-Transcript | Out-Null }
}
exit $taskResult
