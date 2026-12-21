[CmdletBinding()]
param(
    [string]$DesignerPython = "C:\Program Files\Adobe\Adobe Substance 3D Designer\plugins\pythonsdk\python.exe",
    [string]$Cargo = "$env:USERPROFILE\.cargo\bin\cargo.exe"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $DesignerPython)) {
    throw "Designer Python was not found: $DesignerPython"
}

if (-not (Test-Path -LiteralPath $Cargo)) {
    throw "Cargo was not found: $Cargo"
}

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$nativeDirectory = Join-Path $repositoryRoot "native"
$artifact = Join-Path $nativeDirectory "target\release\dsl_compiler.dll"
$pluginDirectory = Join-Path $repositoryRoot "designer_plugin\DSL\DSL\native"
$destination = Join-Path $pluginDirectory "dsl_compiler.pyd"
$pluginManifest = Join-Path $repositoryRoot "designer_plugin\DSL\pluginInfo.json"
$integrityManifest = Join-Path $pluginDirectory "native_manifest.json"

if (-not (Test-Path -LiteralPath $pluginManifest)) {
    throw "Plugin manifest was not found: $pluginManifest"
}

$env:PYO3_PYTHON = $DesignerPython
Push-Location $nativeDirectory
try {
    & $Cargo build --release --locked -p dsl_compiler
    if ($LASTEXITCODE -ne 0) {
        throw "Native compiler build failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}

try {
    Copy-Item -LiteralPath $artifact -Destination $destination -Force
}
catch {
    throw "Unable to stage dsl_compiler.pyd because Designer may be using it. Close Designer, then run this script again."
}

# Verify the staged binary through the same compiler entry used by Designer.
$compilerProbe = @'
import sys

sys.path.insert(0, sys.argv[1])
import dsl_compiler

if not dsl_compiler.get_language_metadata().get('compiler_limits'):
    raise RuntimeError('Missing compiler resource limits in native metadata.')
expression = 'sin(' * 40 + '0.5' + ')' * 40
result = dsl_compiler.compile(f'return {expression};', {})
if not result['success'] or len(result['graph_ir']['nodes']) != 42:
    raise RuntimeError(f'Unexpected compiler result: {result["diagnostics"]}')
'@
& $DesignerPython -c $compilerProbe $pluginDirectory
if ($LASTEXITCODE -ne 0) {
    throw "The staged native compiler failed verification."
}

$pluginMetadata = Get-Content -Raw $pluginManifest | ConvertFrom-Json
$nativeHash = Get-FileHash -Algorithm SHA256 -LiteralPath $destination
$pythonVersion = & $DesignerPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) {
    throw "Unable to read the Designer Python version."
}
$cargoVersion = (& $Cargo --version).Trim()
$rustc = Join-Path (Split-Path -Parent $Cargo) "rustc.exe"
if (-not (Test-Path -LiteralPath $rustc)) {
    throw "Rust compiler was not found next to Cargo: $rustc"
}
$rustcVersion = (& $rustc --version).Trim()
$rustHost = ((& $rustc -vV | Where-Object { $_ -like "host:*" }) -replace '^host:\s*', '').Trim()
$integrityJson = @{
    module = "dsl_compiler.pyd"
    sha256 = $nativeHash.Hash
    plugin_version = $pluginMetadata.version
    python_version = $pythonVersion.Trim()
    cargo_version = $cargoVersion
    rustc_version = $rustcVersion
    target = $rustHost
    native_api_version = 1
    built_at_utc = [DateTime]::UtcNow.ToString("o")
} | ConvertTo-Json
# Write BOM-less UTF-8: Windows PowerShell 5.1 "-Encoding utf8" would emit a BOM.
[System.IO.File]::WriteAllText($integrityManifest, $integrityJson + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
$nativeHash
