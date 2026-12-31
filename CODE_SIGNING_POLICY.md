# Code Signing Policy

Coda Assistive is an accessibility input tool for Windows and Linux.
**The Windows program is signed from v0.8.2, and the installer from v0.9.0.** v0.8.1 and earlier are unsigned.

## What is signed

- The signed files are the Windows installer
  (`coda-assistive-<version>-windows-x64-setup.exe`), the uninstaller it adds, and the
  program `CodaAssistive.exe`. The installer and the Windows zip
  (`coda-assistive-<version>-windows-x64.zip`) hold the same program.
- The Windows zip, the wheel and the source archive have no Windows signature, but each
  release file has a build record (a GitHub artifact attestation) signed through GitHub
  and Sigstore. A build record is a record of how the file was built; it is not a
  Windows code signature.
- The certificate is an Open Source Code Signing certificate from Certum. Windows shows
  the publisher as "Open Source Developer" followed by the name of the maintainer
  credited in `README.md`.
- The signing key stays with Certum's cloud service (SimplySign). No private key or
  signing password is in this repository or in GitHub.
- No Linux packages are published by this project at present, so there is no package
  signing to claim; if Linux packages are published later, this policy will say exactly
  what is and is not signed.

## How builds and signing happen

Releases use five steps:
1. A version tag makes the public GitHub workflow (`.github/workflows/release.yml`) on
   GitHub-hosted runners build the wheel, the source archive, `CodaAssistive.exe` and the
   uninstaller, and create a draft release holding the unsigned files. Builds are made
   only on GitHub. The workflows and CI pin every GitHub Action to a full commit ID.
2. The maintainer runs `scripts/sign-release.ps1` on their own laptop. It checks with
   GitHub that the program and the uninstaller were built by the release workflow from
   that tag, asks for confirmation, signs them, uploads them to the draft and starts step 3.
3. A second GitHub workflow (`.github/workflows/build-installer.yml`) checks both
   signatures, checks that only the signatures were added, and builds the installer.
4. The same script waits for the installer, checks that GitHub built it from that tag,
   signs it, uploads it and starts step 5. Signing is the only work done outside GitHub.
5. A third GitHub workflow (`.github/workflows/finish-signed-release.yml`) checks the
   signatures and certificate, checks that only the signature was added to the files
   GitHub built, packs the zip, makes the checksums and build records, and updates the
   draft. A maintainer reviews the draft and publishes it by hand.
- Sources: this repository. Reproducible build instructions are in `README.md`.

## What the signature proves

- The Windows signature proves who signed the file and that the file has not changed
  since it was signed. It does not prove that the program is free of bugs.
- Windows may still show a SmartScreen warning at first, until the program becomes known.

## What the build record is

- Each release file has a build record (GitHub artifact attestation) signed through
  GitHub and Sigstore. It proves which repository, commit and workflow built the file.
- It does not prove that the program is free of bugs. The record is stored in a
  permanent public log and holds the repository, account, commit and build run, with no
  email address.
- Build records start with v0.8.1. Releases v0.8.0 and earlier have no build record;
  for those, use `SHA256SUMS.txt` to check the download.

## What this means for users

- For v0.8.2 and later, you can check the Windows signature: right-click the installer or
  `CodaAssistive.exe`, choose Properties, then Digital Signatures.
- Verify the download against the `SHA256SUMS.txt` attached to the GitHub Release before
  running it. For releases with a build record, you can also check the record (see
  Verification).
- The `CodaAssistive.exe` in releases v0.8.1 and earlier are unsigned; Windows may show
  an "Unknown publisher" warning for those older releases. That is expected for an
  unsigned build.

## Verification

- Published SHA-256 hashes of each release artifact are attached to the GitHub Release
  as `SHA256SUMS.txt`. Compare with `Get-FileHash <file> -Algorithm SHA256` on Windows or
  `sha256sum <file>` on Linux.
- Signature check in Windows: right-click the installer or `CodaAssistive.exe`, choose Properties, then
  Digital Signatures. For v0.8.2 and later it should show a signature from the Certum
  Open Source Code Signing certificate, with the publisher shown as "Open Source
  Developer" followed by the name of the maintainer credited in `README.md`.
- Build record check: this needs the GitHub CLI (`gh`) and a GitHub sign-in. Run:

  ```
  gh attestation verify <file> --repo TheHensStuffCo/coda-assistive
  ```

  This checks the file's GitHub artifact attestation against this repository. Build
  records start with v0.8.1; releases v0.8.0 and earlier have no build record, so use
  `SHA256SUMS.txt` for those.
- The build does not modify anything outside its own directory. **Network:** Coda's own
  code makes no network connections; on first use of speech recognition
  (`coda-assistive listen`) `faster-whisper` downloads the chosen speech model from the
  Hugging Face Hub (`huggingface.co`, repositories `Systran/faster-whisper-<name>`, e.g.
  `Systran/faster-whisper-base.en` for the default `base.en`) into the local Hugging Face
  cache. It is loaded from the local cache first (`local_files_only=True`); Coda only
  goes online when the model is not cached yet. Coda sets `HF_HUB_DISABLE_TELEMETRY=1`
  before loading. No audio, field text,
  transcripts, settings or usage data are sent; after the model is cached, speech
  recognition runs offline. See `docs/THREAT_MODEL.md` and `docs/DATA_MAP.md`.

## Privacy statement

- Coda Assistive runs locally and has no telemetry. The only network access is the
  first-use speech-model download from the Hugging Face Hub described above; it stores
  no personal data outside the user's machine. See `docs/DATA_MAP.md`.

## Changes

- Any change to this policy is made in a pull request and mentioned in the release notes.
