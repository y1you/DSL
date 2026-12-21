[CmdletBinding()]
param(
    [ValidateSet("Prepare", "Candidate", "Release", "Local")]
    [string]$Mode = "Candidate",
    [switch]$TestBuild,
    [string]$NotesFile,
    [string]$AcceptanceReport,
    [string]$DesignerPython = "C:\Program Files\Adobe\Adobe Substance 3D Designer\plugins\pythonsdk\python.exe",
    [string]$Cargo = "$env:USERPROFILE\.cargo\bin\cargo.exe",
    [string]$OutputDirectory = "dist",
    [switch]$SkipNativeCheck
)

$ErrorActionPreference = "Stop"
$repositoryRoot = Split-Path -Parent $PSScriptRoot
if ($SkipNativeCheck) { throw "不再支持不含原生模块的安装包；请先构建原生模块。" }
if ($Mode -ne "Local") {
    if ($OutputDirectory -ne "dist") { throw "发行产物使用固定 dist/candidates 和 dist/release 目录。" }
    $releaseArgs = @((Join-Path $PSScriptRoot "release_plugin.py"), $Mode.ToLowerInvariant(), "--root", $repositoryRoot,
        "--python", $DesignerPython, "--cargo", $Cargo, "--powershell", (Get-Process -Id $PID).Path)
    if ($TestBuild) { $releaseArgs += "--test" }
    if ($NotesFile) { $releaseArgs += @("--notes", $NotesFile) }
    if ($AcceptanceReport) { $releaseArgs += @("--acceptance", $AcceptanceReport) }
    & $DesignerPython @releaseArgs
    if ($LASTEXITCODE -ne 0) { throw "发行步骤失败，未完成发行归档。" }
    return
}
if ($TestBuild -or $NotesFile -or $AcceptanceReport) { throw "Local 仅用于开发打包，不处理版本和发行参数。" }
Write-Warning "Local 生成当前工作树的开发包。正式归档请使用 Candidate 和 Release。"
$pluginSource = Join-Path $repositoryRoot "designer_plugin\DSL"
$nativeBinary = Join-Path $pluginSource "DSL\native\dsl_compiler.pyd"
$nativeIntegrityManifest = Join-Path $pluginSource "DSL\native\native_manifest.json"
$manifest = Join-Path $pluginSource "pluginInfo.json"

if (-not (Test-Path -LiteralPath $manifest)) { throw "Plugin manifest was not found: $manifest" }
if (-not (Test-Path -LiteralPath $nativeBinary)) {
    throw "Native compiler is not staged. Run scripts/build-native.ps1 first."
}
if (-not (Test-Path -LiteralPath $nativeIntegrityManifest)) {
    throw "Native compiler integrity manifest is missing. Run scripts/build-native.ps1 first."
}

$outputPath = Join-Path $repositoryRoot $OutputDirectory
New-Item -ItemType Directory -Force -Path $outputPath | Out-Null
$metadata = Get-Content -Raw $manifest | ConvertFrom-Json
$version = $metadata.version
$moduleDirectory = Get-ChildItem -LiteralPath $pluginSource -Directory |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "__init__.py") } |
    Select-Object -First 1
if ($null -eq $moduleDirectory) { throw "Could not find the plugin Python module directory." }
$packageName = $moduleDirectory.Name
$expectedPackage = Join-Path $outputPath ($packageName + ".sdplugin")
foreach ($legacyName in @(
    "DSL-plugin-$version.sdplugin",
    "DSL Function Graph Editor.sdplugin",
    "$packageName.zip"
)) {
    $legacyPath = Join-Path $outputPath $legacyName
    if ((Test-Path -LiteralPath $legacyPath) -and ($legacyPath -ne $expectedPackage)) {
        Remove-Item -LiteralPath $legacyPath -Force
    }
}
$staging = Join-Path ([System.IO.Path]::GetTempPath()) ("DSL-package-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $staging | Out-Null
try {
    $packageRoot = Join-Path $staging $packageName
    Copy-Item -LiteralPath $pluginSource -Destination $packageRoot -Recurse
    # The installable package owns one native module location under the Python package.
    $duplicateNative = Join-Path $packageRoot "native"
    if (Test-Path -LiteralPath $duplicateNative) { Remove-Item -LiteralPath $duplicateNative -Recurse -Force }
    Get-ChildItem -LiteralPath $packageRoot -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $packageRoot -Recurse -File | Where-Object { $_.Extension -in ".pyc", ".pyo" } | Remove-Item -Force
    $forbiddenFiles = Get-ChildItem -LiteralPath $packageRoot -Recurse -File | Where-Object {
        $_.Name -eq "SKILL.md" -or $_.Name -eq ".gitignore" -or $_.Name -like ".env*" -or
        $_.Extension -in ".pdb", ".rs", ".toml", ".pem", ".key", ".sqlite", ".db" -or
        $_.Name -like "*private*key*"
    }
    if ($forbiddenFiles) {
        throw "Refusing to package internal or debug files: $($forbiddenFiles.FullName -join ', ')"
    }
    $integrity = Get-Content -Raw $nativeIntegrityManifest | ConvertFrom-Json
    $stagedNativeHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $nativeBinary).Hash
    if ($integrity.module -ne "dsl_compiler.pyd" -or $integrity.sha256 -ne $stagedNativeHash -or $integrity.plugin_version -ne $metadata.version) {
        throw "Native compiler integrity manifest does not match the staged plugin binary or plugin version."
    }
    if ($integrity.native_api_version -ne 1) {
        throw "Native compiler does not match the current plugin API. Run scripts/build-native.ps1 before packaging."
    }
    $packagePath = Join-Path $outputPath ($packageName + ".sdplugin")
    if (Test-Path -LiteralPath $packagePath) { Remove-Item -LiteralPath $packagePath -Force }
    # .sdplugin is a ZIP archive with the extension Designer expects. Use the
    # .NET writer so entries always use '/' as required by Designer's installer.
    $temporaryZip = Join-Path $staging ("DSL-plugin-" + $version + ".zip")
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::Open(
        $temporaryZip,
        [System.IO.Compression.ZipArchiveMode]::Create
    )
    try {
        Get-ChildItem -LiteralPath $packageRoot -Recurse -File | ForEach-Object {
            $relative = $_.FullName.Substring($staging.Length + 1).Replace('\', '/')
            $entry = $archive.CreateEntry($relative, [System.IO.Compression.CompressionLevel]::Optimal)
            $input = [System.IO.File]::OpenRead($_.FullName)
            $output = $entry.Open()
            try { $input.CopyTo($output) }
            finally {
                $output.Dispose()
                $input.Dispose()
            }
        }
    }
    finally {
        $archive.Dispose()
    }
    Move-Item -LiteralPath $temporaryZip -Destination $packagePath
    $hash = Get-FileHash -Algorithm SHA256 -LiteralPath $packagePath
    "$($hash.Hash)  $([System.IO.Path]::GetFileName($packagePath))" | Set-Content -Encoding ascii (Join-Path $outputPath "SHA256SUMS.txt")
    Write-Output $packagePath
}
finally {
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
}
