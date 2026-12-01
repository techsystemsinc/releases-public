# Tech Systems releases

Windows installers and release packages for BANS, CCURE Check-In, Restream and Replay.

<!-- releases -->
| Product | Latest release |
| --- | --- |
| BANS | [v1.4.17](https://github.com/techsystemsinc/releases-public/releases/tag/bans-v1.4.17) |
| CCURE Check-In | [v1.1.5](https://github.com/techsystemsinc/releases-public/releases/tag/ccure-checkin-v1.1.5) |
| Restream | [v1.1.0](https://github.com/techsystemsinc/releases-public/releases/tag/restream-v1.1.0) |
| Replay | [v0.2.3](https://github.com/techsystemsinc/releases-public/releases/tag/replay-v0.2.3) |
<!-- /releases -->

[Download index (JSON)](downloads.json)

GitHub Actions checks for new stable releases every hour. A new download appears here after all of its files pass SHA-256 verification. Earlier public versions remain available on the [releases page](https://github.com/techsystemsinc/releases-public/releases).

## Publisher setup

The [Publish releases workflow](https://github.com/techsystemsinc/releases-public/actions/workflows/publish.yml) runs hourly and supports manual runs. Set the repository Actions secret `RELEASE_SOURCE_TOKEN` to a token with read-only Contents access to the four source repositories. The workflow uses its own GitHub token to publish verified files and update this index.
