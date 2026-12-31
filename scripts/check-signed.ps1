# SPDX-License-Identifier: AGPL-3.0-only
# Used by the release workflows. Stops unless the signed file has a valid, timestamped
# signature from the maintainer's certificate and is otherwise the file GitHub built.

param(
    [Parameter(Mandatory)][string]$Unsigned,
    [Parameter(Mandatory)][string]$Signed
)

$ErrorActionPreference = 'Stop'
# The maintainer's Certum certificate. Also change it in sign-release.ps1.
$thumbprint = 'C41748A01A674AD3DF72CE25CCB7E6B34FCED1C9'

$signature = Get-AuthenticodeSignature $Signed
if ($signature.Status -ne 'Valid') { throw "$Signed signature status: $($signature.Status)" }
if ($signature.SignerCertificate.Thumbprint -ne $thumbprint) { throw "$Signed is signed with another certificate." }
if (-not $signature.TimeStamperCertificate) { throw "The signature of $Signed has no timestamp." }

python -I "$PSScriptRoot\check_signed_exe.py" $Unsigned $Signed
if ($LASTEXITCODE -ne 0) { throw "$Signed is not the file GitHub built." }
