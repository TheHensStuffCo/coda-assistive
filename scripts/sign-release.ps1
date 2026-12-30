# SPDX-License-Identifier: AGPL-3.0-only
# Step 2 of 3 of a release (see CODE_SIGNING_POLICY.md). The maintainer runs this by hand,
# after connecting SimplySign Desktop. It downloads the unsigned program from the draft,
# checks that GitHub built it from the tag, signs it, uploads it and starts step 3.
#
#   powershell -ExecutionPolicy Bypass -File scripts\sign-release.ps1 -Tag v0.8.2

# Programs on this PC may be able to use the certificate while SimplySign is connected.
# Name the ones to close first with -MustBeClosed.

param(
    [Parameter(Mandatory)][ValidatePattern('^v\d+\.\d+\.\d+$')][string]$Tag,
    [string]$MustBeClosed
)

$ErrorActionPreference = 'Stop'
$repo = 'TheHensStuffCo/coda-assistive'
# The maintainer's Certum certificate. Also change it in finish-signed-release.yml.
$thumbprint = 'C41748A01A674AD3DF72CE25CCB7E6B34FCED1C9'

function Assert-Success([string]$message) {
    if ($LASTEXITCODE -ne 0) { throw $message }
}

if ($MustBeClosed -and (Get-Process -Name "$MustBeClosed*" -ErrorAction SilentlyContinue)) {
    throw "Close $MustBeClosed first."
}

# Use the GitHub CLI sign-in, not a token left in this window.
Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
$gh = Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe'
$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" |
    Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1 -ExpandProperty FullName
if (-not (Test-Path $gh)) { throw 'The GitHub CLI is not installed.' }
if (-not $signtool) { throw 'signtool.exe is not installed.' }

$certificate = Get-Item "Cert:\CurrentUser\My\$thumbprint" -ErrorAction SilentlyContinue
if (-not $certificate) { throw 'The certificate is not available. Connect SimplySign Desktop, then try again.' }
if ($certificate.NotAfter -lt (Get-Date)) { throw 'The certificate has expired.' }

$draft = & $gh release view $Tag --repo $repo --json isDraft --jq .isDraft
Assert-Success "There is no release $Tag."
if ($draft -ne 'true') { throw "$Tag is already published. Only a draft can be signed." }

$commit = & $gh api "repos/$repo/commits/$Tag" --jq .sha
Assert-Success "Could not read the commit of $Tag."

$folder = Join-Path ([IO.Path]::GetTempPath()) "coda-sign-$([guid]::NewGuid())"
New-Item -ItemType Directory $folder | Out-Null
try {
    $unsigned = Join-Path $folder 'CodaAssistive-unsigned.exe'
    $signed = Join-Path $folder 'CodaAssistive-signed.exe'

    & $gh release download $Tag --repo $repo --pattern 'CodaAssistive-unsigned.exe' --dir $folder
    Assert-Success 'The download failed.'
    & $gh attestation verify $unsigned --repo $repo --signer-workflow "$repo/.github/workflows/release.yml" --source-ref "refs/tags/$Tag" --source-digest $commit
    Assert-Success 'GitHub did not build this file from the tag. Do not sign it.'

    Write-Host ''
    Write-Host "Coda Assistive $Tag, built by GitHub from commit $commit"
    if ((Read-Host 'Type SIGN to sign it') -cne 'SIGN') { throw 'Stopped. Nothing was signed.' }

    Copy-Item $unsigned $signed
    & $signtool sign /sha1 $thumbprint /fd SHA256 /tr http://time.certum.pl /td SHA256 /d 'Coda Assistive' $signed
    Assert-Success 'Signing failed.'

    $signature = Get-AuthenticodeSignature $signed
    if ($signature.Status -ne 'Valid') { throw "Signature status: $($signature.Status)" }
    if ($signature.SignerCertificate.Thumbprint -ne $thumbprint) { throw 'Signed with another certificate.' }
    if (-not $signature.TimeStamperCertificate) { throw 'The signature has no timestamp.' }

    & $gh release upload $Tag $signed --clobber --repo $repo
    Assert-Success 'The upload failed.'
    & $gh workflow run finish-signed-release.yml --ref $Tag --repo $repo
    Assert-Success 'The signed file is uploaded, but step 3 did not start.'
}
finally {
    Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host 'Signed and uploaded. GitHub is now finishing the draft. Nothing is published.' -ForegroundColor Green
Write-Host 'Disconnect SimplySign Desktop now.'
