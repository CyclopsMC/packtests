## Cyclops Pack Tests

[![CI](https://github.com/CyclopsMC/packtests/actions/workflows/gametests.yml/badge.svg)](https://github.com/CyclopsMC/packtests/actions/workflows/gametests.yml)

Repo for testing all Cyclops mods in a production client and server environment.


### Motivation

While mods are always tested in isolation within their own development environment,
development environments can always differ a bit compared to production environments,
especially when combined with other mods.

As such, this repo aims to test real-world environments to ensure everything works as intended.

### Modpacks

This defines several modpacks (see `modpacks/`) for different mod loaders at different minecraft versions.
These packs are defined in their own `pom.xml` file, which defines their precise version.
Not all packs may be defined for all loaders and minecraft versions.

- `cyclops-all`: All mods developed under the Cyclops organization.
- `cyclops-all-deps`: All mods developed under the Cyclops organization, including their optional dependencies.
- `cyclops-id`: All Integrated Dynamics-related mods developed under the Cyclops organization.

Packs for superseded Minecraft versions are kept for reference, but are no longer tested in CI
and are excluded from automatic dependency updates.

### Testing

All packs are started in both a client and server environment, using the [mc-runtime-test](https://github.com/headlesshq/mc-runtime-test) and [mc-server-test](https://github.com/headlesshq/mc-server-test) GitHub actions.
Additionally, [game tests](https://minecraft.wiki/w/GameTest) are executed.

On NeoForge, each Cyclops mod of `cyclops-all-deps` is also started in a server on its own,
together with only the mods it declares as required dependencies (`.github/scripts/minimal-pack.py`).
This catches mods that use other mods without declaring them as required.
On 1.21.1, these servers also load all game test classes, because NeoForge 21.1 does so in every development environment.

### Test results

Each server job parses its log (`.github/scripts/gametest-results.py`), and annotates every failed game test with its error.
The `Test report` job combines the results of all jobs in one report on the workflow run page:
which tests failed in which configurations, which configurations did not complete their game tests, and which jobs failed at which step.
Failures are marked as new or as also failing in the latest master run.
The report also lists the loader versions the clients used.
On pull requests from this repo, the report is also posted as a comment once something fails, and that comment is updated on every later run.
Other jobs only write a summary when something fails (e.g. the failing mods of the minimal packs), so the report stays near the top of the run page.

### Caching

Mod jars are cached per modpack `pom.xml` hash.
The client Minecraft installation (`~/.minecraft`) is cached per Minecraft version, loader, and latest loader build
(resolved by `.github/scripts/resolve-loader-version.sh`), so a new loader release automatically invalidates it.
To force a reset, bump the `hmc-v1` prefix of the cache key in `.github/workflows/gametests.yml`.
Servers are reinstalled on every run and are not cached.

### Automatic dependency updates

Using [Renovate](https://www.mend.io/renovate/), versions of all mods are always automatically updated to their latest version.
This allows us to detect breaking changes immediately.

### Modpack downloads

The mod jars of all modpacks are made available as downloads.
To access these, you open [the latest workflow run](https://github.com/CyclopsMC/packtests/actions/workflows/gametests.yml?query=branch%3Amaster),
and download the artifact you are interested in (e.g. `cyclops-all-1.21.1-neoforge-mods`).

### License
All code is licenced under the [MIT License](https://github.com/CyclopsMC/packtests/blob/master/LICENSE.txt)
