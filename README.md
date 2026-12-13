# DeepSeek Harness Intel builds

This branch hosts the automation for the fork. The [`master` branch](../../tree/master) mirrors the official source. The [Releases page](../../releases) carries Intel `x86_64` macOS DMGs.

The [sync workflow](.github/workflows/sync-upstream.yml) checks the official repository at minute 17 of every hour. It mirrors all advertised branches and tags by object ID and keeps fork-only refs. Divergent branch tips and replaced tag objects are retained under `greatbody-mirror-backup/` before an atomic update.

The first run builds `dsh-v0.2.3-alpha.3`. Earlier product tags are [listed by name](.github/scripts/existing-product-tags.txt) so they can be mirrored without a historical build backlog. Each new `dsh-v*` product tag is eligible once seen. A still-missing DMG is retried on the next run. Run **Sync upstream and build Intel installers** manually with an explicit tag to build an older release.

Each build checks out the commit identified by the official tag. In the temporary checkout only, the workflow inserts Intel Mac early returns into the primary, prepared and desktop runtime smoke tests before packaging. This skips Office conversions for both prepared and packaged apps. Changes inside those functions do not affect the skip. Missing or duplicate entry points stop the build for review. It runs the upstream unsigned packaging command on a GitHub-hosted Intel Mac and verifies that the resulting application executable is `x86_64`. The published DMG filename includes the exact source commit. The application uses local ad-hoc signing and is distributed without Apple notarization.

The `greatbody-automation` branch is the default because GitHub runs schedules from the default branch. Git pushes use the fork's write deploy key from the `upstream-sync` environment, which permits only this branch. Installer jobs never receive the deploy key.
