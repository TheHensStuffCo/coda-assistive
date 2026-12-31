# SPDX-License-Identifier: AGPL-3.0-only
# Builds the unsigned Windows installer with Inno Setup 6. The uninstaller inside it must be
# signed before the installer is built, so there are two uses:
#
#   Write the unsigned uninstaller to OutputDir\Uninstall-unsigned.exe:
#     packaging\build-installer.ps1 -ProgramExe CodaAssistive.exe -OutputDir out
#   Build OutputDir\CodaAssistive-setup-unsigned.exe with the signed uninstaller:
#     packaging\build-installer.ps1 -ProgramExe CodaAssistive.exe -OutputDir out -SignedUninstaller Uninstall-signed.exe

param(
    [Parameter(Mandatory)][string]$ProgramExe,
    [Parameter(Mandatory)][string]$OutputDir,
    [string]$SignedUninstaller,
    [string]$Compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    [string[]]$Define = @()
)

$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Compiler)) { throw 'Inno Setup 6 is not installed.' }
$root = Split-Path $PSScriptRoot
$version = [regex]::Match((Get-Content "$root\pyproject.toml" -Raw), '(?m)^version = "(\d+\.\d+\.\d+)"').Groups[1].Value
if (-not $version) { throw 'No version in pyproject.toml.' }

New-Item -ItemType Directory $OutputDir -Force | Out-Null
$output = (Resolve-Path $OutputDir).Path
$setup = Join-Path $output 'CodaAssistive-setup-unsigned.exe'
$work = Join-Path $output 'uninstaller'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory $work | Out-Null
$arguments = @(
    '/Qp', "/DAppVersion=$version", "/DProgramExe=$((Resolve-Path $ProgramExe).Path)",
    "/DUninstallerDir=$work", "/DOutputDir=$output"
) + $Define + @("$PSScriptRoot\coda-assistive.iss")

# Without a signed uninstaller, Inno Setup writes the unsigned one and stops with an error.
if (Test-Path $setup) { Remove-Item $setup }
& $Compiler $arguments | Out-Host
$written = @(Get-ChildItem $work -File)
if ($written.Count -ne 1 -or (Test-Path $setup)) { throw 'Inno Setup did not write the uninstaller.' }

if (-not $SignedUninstaller) {
    Move-Item $written[0].FullName (Join-Path $output 'Uninstall-unsigned.exe') -Force
    Remove-Item $work -Recurse -Force
    exit 0
}

# Inno Setup itself also checks that this is the uninstaller it wrote, plus a signature.
Copy-Item $SignedUninstaller $written[0].FullName -Force
& $Compiler $arguments | Out-Host
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $setup)) { throw 'The installer was not built.' }
Remove-Item $work -Recurse -Force
exit 0
