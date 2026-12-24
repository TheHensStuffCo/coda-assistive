# Code Signing Policy

Coda Assistive is an accessibility input tool for Windows and Linux.
**Windows builds are unsigned.** The Windows program has no Windows code signature: no
code-signing certificate is used. Separately, each release file has a build record signed through
GitHub and Sigstore (a GitHub artifact attestation). The build record is a record of how
the file was built; it is not a Windows code signature.

## What is unsigned

- Windows release artifacts (`CodaAssistive.exe` and the Windows zip) built from a tagged
  release commit of this repository in CI have no Windows code signature. Windows will
  still show its "Unknown publisher" warning.
- The project does not sign the Windows program with a code-signing key. Each release
  file has a build record signed through GitHub and Sigstore, which is separate from
  Windows code signing. No Linux packages are published by this project at present, so
  there is no package signing to claim; if Linux packages are published later, this
  policy will say exactly what is and is not signed.

## How builds happen

- All release builds run in the public CI workflow (`.github/workflows/release.yml`) on
  **GitHub-hosted runners** from a tagged commit. No artifact is built outside CI.
- The workflow and CI pin every GitHub Action to a full commit ID.
- The `build` job installs build packages and has read-only permissions. A separate
  `release` job, only for `v*` tags, installs nothing; it checks the checksums, records a
  GitHub artifact attestation for each release file, verifies the record, and creates a
  draft release.
- Releases are created as **drafts**; a maintainer reviews the draft and publishes it by
  hand.
- Sources: this repository. Reproducible build instructions are in `README.md`.
- There are no signing secrets, no HSM keys and no private keys in this repository.

## What the build record is

- Each release file has a build record (GitHub artifact attestation) signed through
  GitHub and Sigstore. It proves which repository, commit and workflow built the file.
- It does not prove that the program is free of bugs, and it does not mean Windows will
  trust the file: Windows still shows its "Unknown publisher" warning because the
  program has no Windows code signature.
- The record is stored in a permanent public log and holds the repository, account,
  commit and build run, with no email address.
- Build records start with v0.8.1. Releases v0.8.0 and earlier have no build record; for
  those, use `SHA256SUMS.txt` to check the download.

## What this means for users

- Windows will show an "Unknown publisher" warning when a downloaded `CodaAssistive.exe`
  is first opened. That is expected for an unsigned build.
- Verify the download against the `SHA256SUMS.txt` attached to the GitHub Release before
  running it. For releases with a build record, you can also check the record (see
  Verification).

## Verification

- Published SHA-256 hashes of each release artifact are attached to the GitHub Release
  as `SHA256SUMS.txt`. Compare with `Get-FileHash <file> -Algorithm SHA256` on Windows or
  `sha256sum <file>` on Linux.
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
