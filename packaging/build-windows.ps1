[CmdletBinding()]
param(
    [string]$Version = "0.1.4",
    [string]$CertificatePath = "",
    [string]$CertificatePassword = ""
)

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))

$python = if ($env:PYTHON) { $env:PYTHON } else { "python" }
& $python -m pip install --upgrade --disable-pip-version-check pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }

$env:PYINSTALLER_CONFIG_DIR = Join-Path (Get-Location) ".pyinstaller"
& $python -m PyInstaller --noconfirm --clean packaging/paiv.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if ($CertificatePath) {
    & (Join-Path $PSScriptRoot "sign-windows.ps1") `
        -Files @("dist\paiv\paiv.exe", "dist\paiv\paivw.exe") `
        -CertificatePath $CertificatePath `
        -CertificatePassword $CertificatePassword
} else {
    Write-Warning "No Windows certificate supplied; building an unsigned installer."
}

$isccCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Get-Command "iscc.exe" -ErrorAction SilentlyContinue).Source
) | Where-Object { $_ -and (Test-Path $_) }

$iscc = $isccCandidates | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup 6 was not found. Install it with: choco install innosetup -y"
}

& $iscc "/DMyAppVersion=$Version" "packaging\windows\paiv.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

$installer = "dist\paiv-$Version-windows-x64-setup.exe"
$portableDir = "dist\paiv-$Version-windows-x64"
$portable = "dist\paiv-$Version-windows-x64.zip"
if (-not (Test-Path $installer)) { throw "Installer was not created: $installer" }

if ($CertificatePath) {
    & (Join-Path $PSScriptRoot "sign-windows.ps1") `
        -Files @($installer) `
        -CertificatePath $CertificatePath `
        -CertificatePassword $CertificatePassword
}

if (Test-Path $portableDir) {
    Remove-Item -LiteralPath $portableDir -Recurse -Force
}
New-Item -ItemType Directory -Path $portableDir | Out-Null
Copy-Item -Path "dist\paiv\*" -Destination $portableDir -Recurse -Force
Copy-Item -Path "packaging\windows\*.bat" -Destination $portableDir
Copy-Item -Path "packaging\windows\README-WINDOWS.txt" -Destination $portableDir
Compress-Archive -Path "$portableDir\*" -DestinationPath $portable -Force

foreach ($file in @($installer, $portable)) {
    $hash = (Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $(Split-Path $file -Leaf)" |
        Set-Content -Path "$file.sha256" -Encoding Ascii
}

Write-Host ""
Write-Host "Built:"
Write-Host "  $installer"
Write-Host "  $portable"
Write-Host "  checksums next to each file"
