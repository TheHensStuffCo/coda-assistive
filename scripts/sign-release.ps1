# SPDX-License-Identifier: AGPL-3.0-only
# Steps 2 and 4 of 5 of a release (see CODE_SIGNING_POLICY.md). The maintainer runs this by
# hand, after connecting SimplySign Desktop. It signs the program and the uninstaller, waits
# while GitHub builds the installer around them (step 3), signs the installer and starts
# step 5. Before signing a file it checks that GitHub built it from the tag.
#
#   powershell -ExecutionPolicy Bypass -File scripts\sign-release.ps1 -Tag v0.9.0

# Programs on this PC may be able to use the certificate while SimplySign is connected.
# Name the ones to close first with -MustBeClosed.

param(
    [Parameter(Mandatory)][ValidatePattern('^v\d+\.\d+\.\d+$')][string]$Tag,
    [string]$MustBeClosed
)

$ErrorActionPreference = 'Stop'
$repo = 'TheHensStuffCo/coda-assistive'
# The maintainer's Certum certificate. Also change it in check-signed.ps1.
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

function Get-BuiltFile([string]$name, [string]$workflow) {
    & $gh release download $Tag --repo $repo --pattern $name --dir $folder
    Assert-Success "Could not download $name."
    & $gh attestation verify (Join-Path $folder $name) --repo $repo --signer-workflow "$repo/.github/workflows/$workflow" --source-ref "refs/tags/$Tag" --source-digest $commit
    Assert-Success "GitHub did not build $name from the tag. Do not sign it."
}

# Signs NAME-unsigned.exe as NAME-signed.exe and adds it to the draft.
function Add-SignedFile([string]$name) {
    $signed = Join-Path $folder "$name-signed.exe"
    Copy-Item (Join-Path $folder "$name-unsigned.exe") $signed
    & $signtool sign /sha1 $thumbprint /fd SHA256 /tr http://time.certum.pl /td SHA256 /d 'Coda Assistive' $signed
    Assert-Success "Signing $name failed."

    $signature = Get-AuthenticodeSignature $signed
    if ($signature.Status -ne 'Valid') { throw "Signature status: $($signature.Status)" }
    if ($signature.SignerCertificate.Thumbprint -ne $thumbprint) { throw 'Signed with another certificate.' }
    if (-not $signature.TimeStamperCertificate) { throw 'The signature has no timestamp.' }

    & $gh release upload $Tag $signed --clobber --repo $repo
    Assert-Success "Could not upload $name."
}

function Get-InstallerRun {
    $id = & $gh run list --workflow build-installer.yml --event workflow_dispatch --commit $commit --limit 1 --repo $repo --json databaseId --jq '.[].databaseId'
    Assert-Success 'Could not read the GitHub runs.'
    $id
}

New-Item -ItemType Directory $folder | Out-Null
try {
    Get-BuiltFile 'CodaAssistive-unsigned.exe' 'release.yml'
    Get-BuiltFile 'Uninstall-unsigned.exe' 'release.yml'

    Write-Host ''
    Write-Host "Coda Assistive $Tag, built by GitHub from commit $commit"
    Write-Host 'This signs the program and the uninstaller, waits a few minutes for GitHub to build'
    Write-Host 'the installer, then signs the installer. Keep SimplySign connected until the end.'
    if ((Read-Host 'Type SIGN to sign them') -cne 'SIGN') { throw 'Stopped. Nothing was signed.' }

    Add-SignedFile 'CodaAssistive'
    Add-SignedFile 'Uninstall'

    $before = Get-InstallerRun
    & $gh workflow run build-installer.yml --ref $Tag --repo $repo
    Assert-Success 'The signed files are uploaded, but GitHub did not start building the installer.'
    Write-Host 'GitHub is building the installer. Please wait.'
    $run = $before
    for ($try = 0; $run -eq $before; $try++) {
        if ($try -ge 24) { throw 'GitHub did not start building the installer.' }
        Start-Sleep -Seconds 5
        $run = Get-InstallerRun
    }
    & $gh run watch $run --exit-status --interval 15 --repo $repo | Out-Null
    Assert-Success "GitHub could not build the installer. See https://github.com/$repo/actions/runs/$run"

    Get-BuiltFile 'CodaAssistive-setup-unsigned.exe' 'build-installer.yml'
    Add-SignedFile 'CodaAssistive-setup'
    & $gh workflow run finish-signed-release.yml --ref $Tag --repo $repo
    Assert-Success 'The signed files are uploaded, but the last step did not start.'
}
finally {
    Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host 'Signed and uploaded. GitHub is now finishing the draft. Nothing is published.' -ForegroundColor Green
Write-Host 'Disconnect SimplySign Desktop now.'
