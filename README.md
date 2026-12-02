# Tech Systems releases

Windows installers and release packages for BANS, CCURE Check-In, Restream and Replay.

<!-- releases -->
| Product | Latest release |
| --- | --- |
| BANS | [v1.4.17](https://github.com/techsystemsinc/releases-public/releases/tag/bans-v1.4.17) |
| CCURE Check-In | [v1.1.5](https://github.com/techsystemsinc/releases-public/releases/tag/ccure-checkin-v1.1.5) |
| Restream | [v1.1.0](https://github.com/techsystemsinc/releases-public/releases/tag/restream-v1.1.0) |
| Replay | [v0.3.0](https://github.com/techsystemsinc/releases-public/releases/tag/replay-v0.3.0) |
<!-- /releases -->

[Download index (JSON)](downloads.json)

Each product's release workflow uploads its stable release attachments here and verifies their SHA-256 checksums before updating the download links. Earlier versions remain available on the [releases page](https://github.com/techsystemsinc/releases-public/releases).

## Publisher setup

The four source repositories call the publishing action in this repository. Each uses its own GitHub Actions token to read its latest stable release. The `PUBLIC_RELEASES_TOKEN` Actions secret grants Contents write access to `techsystemsinc/releases-public`. Store it in the source repositories, or share an organization secret with those four repositories.

To retry a publication, run **Publish public release** in the source repository. It reuses verified attachments and updates that product's entry in the index.
