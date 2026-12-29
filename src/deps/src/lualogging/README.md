LuaLogging
==========

[![Test](https://img.shields.io/github/actions/workflow/status/lunarmodules/lualogging/test.yml?label=Test&branch=master&logo=linux)](https://github.com/lunarmodules/lualogging/actions?workflow=Test)
[![Luacheck](https://img.shields.io/github/actions/workflow/status/lunarmodules/lualogging/luacheck.yml?label=Luacheck&logo=Lua&branch=master)](https://github.com/lunarmodules/lualogging/actions?workflow=Luacheck)
[![GitHub tag (latest SemVer)](https://img.shields.io/github/v/tag/lunarmodules/lualogging?logo=semver)](https://github.com/lunarmodules/lualogging/releases)
[![Luarocks](https://img.shields.io/luarocks/v/tieske/lualogging?label=Luarocks&logo=Lua)](https://luarocks.org/modules/tieske/lualogging)

https://lunarmodules.github.io/lualogging/

LuaLogging provides a simple API to use logging features in Lua.
Its design was based on log4j. LuaLogging currently supports,
through the use of appenders, console, file, rolling file, email, socket and sql outputs.

LuaLogging is free software and uses the same license as Lua. It is part of the Kepler Project.

Please see docs at https://lunarmodules.github.io/lualogging/ for more details

Installation
============

With LuaRocks:

```sh
luarocks install lualogging
```

Latest Git revision
-------------------

With LuaRocks:

```sh
luarocks install lualogging --dev
```

With make:

```sh
sudo make
```

Copyright
=========

See [LICENSE file](https://github.com/lunarmodules/lualogging/blob/master/COPYRIGHT)

History and changelog
=====================

For the changelog see the [online documentation](https://lunarmodules.github.io/lualogging/index.html#history).

### Releasing a new version

 - create a release branch, e.g. `release/X.Y.Z`
 - update changelog in `docs/index.html`: finalize the `[unreleased]` entry under the `history`
   section with the version and date, and update the version number in the `status` section
 - update version in `src/logging.lua` (the `_VERSION` field)
 - update copyright years if needed, in:
   - `COPYRIGHT`
   - `docs/license.html`
   - `src/logging.lua` (both the `@copyright` header comment and the `_COPYRIGHT` field)
   - the `@copyright` header comment in each `src/logging/*.lua` module
 - add a new rockspec: copy `lualogging-dev-1.rockspec` to `rockspecs/lualogging-X.Y.Z-1.rockspec`
   and set `package_version` to `X.Y.Z`
 - commit as `release X.Y.Z`
 - open a PR from the release branch and get it merged into `master`
 - tag `master` as `vX.Y.Z` and push the tag
 - the `Deploy` workflow uploads the new rockspec to luarocks automatically once it lands on
   `master` or the tag is pushed
 - test luarocks installation
