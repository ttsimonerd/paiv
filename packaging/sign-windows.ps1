[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string[]]$Files,
    [Parameter(Mandatory = $true)][string]$CertificatePath,
    [Parameter(Mandatory = $true)][string]$CertificatePassword
)

$ErrorActionPreference = "Stop"

$signtool = (Get-Command "signtool.exe" -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    $kitRoot = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
    $signtool = Get-ChildItem -Path $kitRoot -Filter "signtool.exe" -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\signtool\.exe$' } |
        Sort-Object FullName -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $signtool) {
    throw "signtool.exe was not found. Install the Windows SDK."
}
if (-not (Test-Path $CertificatePath)) {
    throw "The code-signing certificate was not found: $CertificatePath"
}

foreach ($file in $Files) {
    if (-not (Test-Path $file)) {
        throw "Cannot sign a missing file: $file"
    }
    Write-Host "Signing $(Split-Path $file -Leaf)"
    & $signtool sign /fd SHA256 /f $CertificatePath /p $CertificatePassword `
        /tr "http://timestamp.digicert.com" /td SHA256 $file
    if ($LASTEXITCODE -ne 0) {
        throw "signtool failed for $file"
    }

    & $signtool verify /pa /v $file
    if ($LASTEXITCODE -ne 0) {
        throw "Signature verification failed for $file"
    }
}
