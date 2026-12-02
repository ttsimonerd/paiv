[CmdletBinding()]
param(
    [string]$Bundle = "dist\paiv"
)

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $root
try {
    $exe = Join-Path $Bundle "paiv.exe"
    if (-not (Test-Path $exe)) { throw "paiv.exe was not found at $exe" }

    # Force the code page that made 0.1.0 crash when output was redirected.
    $env:PYTHONIOENCODING = "cp1252"

    $doctor = & $exe doctor 2>&1 | Out-String
    $doctorExit = $LASTEXITCODE
    Write-Host $doctor
    if ($doctor -match "Traceback|UnicodeEncodeError|Failed to execute script") {
        throw "paiv doctor crashed with a traceback"
    }
    Write-Host "doctor exit: $doctorExit (non-zero is expected when Ollama/daemon is absent)"

    $setup = & $exe setup --yes 2>&1 | Out-String
    $setupExit = $LASTEXITCODE
    Write-Host $setup
    if ($setup -match "Traceback|UnicodeEncodeError|Failed to execute script") {
        throw "paiv setup crashed with a traceback"
    }
    Write-Host "setup exit: $setupExit (expected to stop before Ollama is installed)"

    & $exe --version
    if ($LASTEXITCODE -ne 0) { throw "paiv --version failed" }

    $zip = Get-ChildItem "dist\*-windows-x64.zip" | Select-Object -First 1
    if (-not $zip) { throw "portable zip was not built" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip.FullName)
    try { $names = @($archive.Entries.FullName) } finally { $archive.Dispose() }
    foreach ($required in @("paiv.exe", "paivw.exe", "Setup paiv.bat", "Start paiv.bat", "Diagnose paiv.bat")) {
        if ($names -notcontains $required) { throw "portable zip is missing $required" }
    }
}
finally {
    Pop-Location
}
