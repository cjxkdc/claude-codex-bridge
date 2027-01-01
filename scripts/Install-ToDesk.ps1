[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[0-9]{6,16}$')][string]$DeviceId,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$')][string]$ExpectedHost,
    [string]$CliPath, [string]$PythonPath, [string]$PowerShellPath, [string]$CodexPath,
    [string]$NodePath, [string]$WheelDirectory, [switch]$ReplaceExisting, [switch]$SkipRegister
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent

function Resolve-BridgeProgram {
    param([string]$Explicit, [string[]]$Candidates, [string]$Pattern, [string]$Label)
    if ($Explicit) { $Candidates = @($Explicit) }
    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            $file = Get-Item -LiteralPath $candidate
            if ($file.FullName -match '^[A-Za-z]:[\\/]' -and $file.Name -match $Pattern) {
                return $file.FullName
            }
        }
    }
    throw "Missing or invalid $Label. See docs/TODESK.md."
}

function Find-BridgeProgram([string]$Name) {
    return (Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
}

$NodePath = Resolve-BridgeProgram $NodePath @(
    (Join-Path $root 'vendor/node/node.exe'), (Find-BridgeProgram 'node.exe')
) '^node\.exe$' 'Node.js'
& $NodePath -e "process.exit(Number(process.versions.node.split('.')[0]) >= 20 ? 0 : 1)"
if ($LASTEXITCODE) { throw 'Use the Windows release or install Node.js 20+.' }
if (!(Test-Path -LiteralPath (Join-Path $root 'node_modules/@modelcontextprotocol/sdk'))) {
    throw 'Missing Node dependencies. Use the Windows release or run npm ci in the source directory.'
}
$CliPath = Resolve-BridgeProgram $CliPath @(
    (Join-Path $env:ProgramFiles 'ToDesk\todesk-cli.exe'), (Find-BridgeProgram 'todesk-cli.exe')
) '^todesk-cli\.exe$' 'ToDesk CLI'
$PowerShellPath = Resolve-BridgeProgram $PowerShellPath @(
    (Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'),
    (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe')
) '^(pwsh|powershell)\.exe$' 'PowerShell'
if (!$PythonPath -and (Find-BridgeProgram 'py.exe')) {
    $detected = & py.exe -3.12 -I -c 'import sys; print(sys.executable)'
    if (!$LASTEXITCODE) { $PythonPath = $detected }
}
$PythonPath = Resolve-BridgeProgram $PythonPath @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'), (Find-BridgeProgram 'python.exe')
) '^python(3(\.12)?)?\.exe$' 'Python 3.12 x64'
& $PythonPath -I -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3,12) and sys.maxsize > 2**32 else 1)'
if ($LASTEXITCODE) { throw 'ToDesk requires 64-bit Python 3.12 with pip.' }

# This optional install is separate from the two local peers. It never invokes ToDesk or Claude.
$dest = Join-Path $root '.local\todesk-python'
$pipArgs = @('-I','-m','pip','--isolated','--disable-pip-version-check','install','--no-input',
    '--no-deps','--no-compile','--no-cache-dir','--only-binary=:all:','--require-hashes','--upgrade',
    '--target',$dest,'-r',(Join-Path $PSScriptRoot 'todesk-requirements.txt'))
if ($WheelDirectory) {
    $pipArgs += @('--no-index','--find-links',(Resolve-Path -LiteralPath $WheelDirectory).Path)
}
& $PythonPath @pipArgs
if ($LASTEXITCODE) { throw 'pywinpty installation failed. See docs/TODESK.md for offline installation.' }
& $PythonPath -I -B -c 'import sys; sys.path.insert(0,sys.argv[1]); from winpty import PTY, Backend' $dest
if ($LASTEXITCODE) { throw 'Cannot load pywinpty. Check Python and the Windows runtime.' }

$options = @((Join-Path $PSScriptRoot 'register-todesk.mjs'),$DeviceId,$ExpectedHost,$CliPath,$PythonPath,$PowerShellPath)
if ($CodexPath) { $options += "--codex=$CodexPath" }
if ($SkipRegister) { $options += '--skip-register' }
if ($ReplaceExisting) { $options += '--replace-existing' }
& $NodePath @options
if ($LASTEXITCODE) { throw 'ToDesk configuration failed.' }
