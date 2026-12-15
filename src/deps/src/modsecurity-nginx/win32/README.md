# ModSecurity-nginx Windows build information <!-- omit from toc -->

## Contents <!-- omit from toc -->

- [References](#references)
- [Prerequisites](#prerequisites)
- [The two windows of the build](#the-two-windows-of-the-build)
- [First build](#first-build)
- [Tests](#tests)
- [Rebuild](#rebuild)
- [Docker container](#docker-container)
- [Miscellaneous](#miscellaneous)

## References

 * [Building nginx on the Win32 platform with Visual C](https://nginx.org/en/docs/howto_build_on_win32.html)
 * [libModSecurity Windows build information](https://github.com/owasp-modsecurity/ModSecurity/blob/v3/master/build/win32/README.md)
 * [ModSecurity-nginx - Compilation](https://github.com/owasp-modsecurity/ModSecurity-nginx#compilation)

## Prerequisites

Install these once:

 * [Build Tools for Visual Studio 2022](https://aka.ms/vs/17/release/vs_buildtools.exe)
   * Install *Desktop development with C++* workload, which includes:
     * MSVC C++ compiler
     * Windows SDK
     * CMake
   * NOTE: Use Visual Studio 2022: libModSecurity's `vcbuild.bat` uses the `Visual Studio 17 2022` CMake generator.
 * [MSYS2](https://github.com/msys2/msys2-installer/releases/latest)
   * For nginx build on Windows
   * NOTE: The build steps assume this has been installed in `C:\msys64`.
 * [Conan package manager 2.35.0](https://github.com/conan-io/conan/releases/download/2.35.0/conan-2.35.0-windows-x86_64-installer.exe)
   * Required to build libModSecurity v3 on Windows. Step 2 of the [first build](#first-build) creates its default profile.
 * [Git for Windows 2.56.1](https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe)
   * NOTE: Git for Windows checks out text files with CRLF line endings by default (`core.autocrlf=true`). Current MSYS2 bash (5.3) runs nginx's `auto/configure`, the module's `config` and the scripts in `.github/scripts` with CRLF line endings too, but other shells do not: bash on Linux or in WSL stops with `$'\r': command not found`. As a precaution, the build steps clone nginx and ModSecurity-nginx with `-c core.autocrlf=false`, so the scripts keep the LF line endings they have in the repositories. The Docker image installs Git with LF checkout (see `docker/git.inf`), and `docker/.gitattributes` keeps LF in `build-nginx.sh`.
 * [Strawberry Perl for Windows 5.42.3.1](https://github.com/StrawberryPerl/Perl-Dist-Strawberry/releases/download/SP_54231_64bit/strawberry-perl-5.42.3.1-64bit.msi)
   * nginx build on Windows requires a native Perl build. The one included in MSYS2 triggers the following error:
        ```
        This perl implementation doesn't produce Windows like paths (with backward slash directory separators).  Please use an implementation that matches your building platform.
        ```
   * NOTE: The build steps assume this has been installed in `C:\Strawberry\perl`.

## The two windows of the build

The build runs commands in two kinds of windows. Each step below names its window in the title, and its commands only work there:

| Window | What it is | How to tell | Paths |
|---|---|---|---|
| **Command prompt** | `cmd.exe` with the MSVC compiler environment | the prompt ends in `>`, e.g. `C:\src>` | backslashes: `objs\lib` |
| **MSYS2 shell** | the bash shell of MSYS2 (UCRT64), started from the command prompt in step 1 | `UCRT64` in the line above the `$` prompt | forward slashes: `objs/lib` |

Both see the same folders: `C:\src\nginx` in the command prompt is `/c/src/nginx` in the MSYS2 shell. Step 1 starts the MSYS2 shell in the same window, and `exit` in the MSYS2 shell returns to the command prompt.

A command in the wrong window fails: `mkdir -p objs/lib` in the command prompt is a syntax error, and `copy` in the MSYS2 shell is "command not found".

## First build

These steps build nginx with ModSecurity-nginx in `C:\src\nginx`, once after you installed the [prerequisites](#prerequisites). To build somewhere else, change `C:\src` and `/c/src` in all steps.

### 1. Command prompt: start the MSYS2 shell

Open *x64 Native Tools Command Prompt for VS 2022* from the Start menu: a command prompt with the MSVC compiler environment. Alternatively open a command prompt (`cmd`) and run `C:\BuildTools\VC\Auxiliary\Build\vcvars64.bat`, the path for Build Tools installed in `C:\BuildTools`.

```bat
if not exist C:\src mkdir C:\src
cd /d C:\src
C:\msys64\msys2_shell.cmd -ucrt64 -defterm -no-start -here -use-full-path
```

The last line starts the MSYS2 shell in this window, in `C:\src` (`/c/src`). `-use-full-path` keeps the Windows `PATH` and the compiler environment: without it (or `MSYS2_PATH_TYPE=inherit`), MSYS2 replaces `PATH` with the Windows system directories, and the shell finds neither `cl` and `nmake` nor `git` and `conan`.

### 2. MSYS2 shell: check the tools and create the Conan profile

```bash
which cl nmake git conan
conan profile detect --force
```

`which` must print a path for each of the four tools. If one is missing, type `exit`, close the window and start again with step 1.

`conan profile detect` creates the default Conan profile for the MSVC compiler, which the libModSecurity build in step 5 uses. Without it, step 5 stops with `The default build profile ... doesn't exist`.

### 3. MSYS2 shell: get nginx and ModSecurity-nginx

```bash
git clone -c advice.detachedHead=false -c core.autocrlf=false --depth 1 https://github.com/nginx/nginx.git
cd nginx

mkdir -p objs/lib
git clone -c advice.detachedHead=false -c core.autocrlf=false --depth 1 https://github.com/owasp-modsecurity/ModSecurity-nginx.git objs/lib/ModSecurity-nginx
```

The following steps run in `/c/src/nginx`.

### 4. MSYS2 shell: download PCRE2, zlib and OpenSSL

The CI scripts of ModSecurity-nginx pick the PCRE2, zlib and OpenSSL versions that the Windows CI jobs use (OpenSSL 4, or OpenSSL 3.5 LTS for nginx older than 1.29.8), download them from their GitHub releases and check their SHA-256 sums. `resolve-nginx-ref.sh` writes the versions to `objs/lib/versions.env`, the file named by `GITHUB_ENV`, and the `set -a` line loads them into the shell for step 6.

```bash
export NGINX_VERSION=release-$(sed -n 's/^#define NGINX_VERSION *"\([0-9.]*\)".*/\1/p' src/core/nginx.h)
export GITHUB_OUTPUT=/dev/null
export GITHUB_ENV=objs/lib/versions.env

bash objs/lib/ModSecurity-nginx/.github/scripts/resolve-nginx-ref.sh
set -a; . $GITHUB_ENV; set +a

bash objs/lib/ModSecurity-nginx/.github/scripts/fetch-nginx-libs.sh objs/lib
```

Each download ends with a line like `pcre2-10.49.tar.gz: OK`.

### 5. MSYS2 shell: build libModSecurity

For more information on libModSecurity v3 build options, see [libModSecurity Windows build information](https://github.com/owasp-modsecurity/ModSecurity/blob/v3/master/build/win32/README.md). The first build takes a while (about half an hour), because Conan builds some of libModSecurity's dependencies from source.

```bash
cd objs/lib

git clone -c advice.detachedHead=false --depth 1 https://github.com/owasp-modsecurity/ModSecurity.git

cd ModSecurity

# recursively: the build needs mbedtls' own tf-psa-crypto submodule
git submodule update --init --recursive

# vcbuild.bat is a cmd script, and bash does not search the current directory
cmd //c vcbuild.bat

cd ../../..
ls objs/lib/ModSecurity/build/win32/build/Release/libModSecurity.dll
```

The last line shows the path of the DLL if the build worked.

### 6. MSYS2 shell: build nginx

```bash
# remove (or move) /usr/bin/link conflicting with MSVC link.exe
rm -f /usr/bin/link

# nginx build on windows requires a native perl build (see prerequisites)
export PATH=/c/Strawberry/perl/bin:$PATH
# avoid perl 'Setting locale failed.' warnings
export LC_ALL=C

# provide location of libModsecurity headers & libraries for
# the ModSecurity-nginx module build
export MODSECURITY_INC=objs/lib/ModSecurity/headers
export MODSECURITY_LIB=objs/lib/ModSecurity/build/win32/build/Release

auto/configure \
    --with-cc=cl \
    --with-debug \
    --prefix= \
    --conf-path=conf/nginx.conf \
    --pid-path=logs/nginx.pid \
    --http-log-path=logs/access.log \
    --error-log-path=logs/error.log \
    --sbin-path=nginx.exe \
    --http-client-body-temp-path=temp/client_body_temp \
    --http-proxy-temp-path=temp/proxy_temp \
    --http-fastcgi-temp-path=temp/fastcgi_temp \
    --http-scgi-temp-path=temp/scgi_temp \
    --http-uwsgi-temp-path=temp/uwsgi_temp \
    --with-cc-opt=-DFD_SETSIZE=1024 \
    --with-pcre=objs/lib/pcre2-${PCRE2_VERSION} \
    --with-zlib=objs/lib/zlib-${ZLIB_VERSION} \
    --with-openssl=objs/lib/openssl-${OPENSSL_VERSION} \
    --with-openssl-opt=no-asm \
    --with-http_ssl_module \
    --with-http_v2_module \
    --with-http_auth_request_module \
    --add-module=objs/lib/ModSecurity-nginx

nmake
```

### 7. MSYS2 shell: check nginx

`nginx.exe` starts only with `libModSecurity.dll` next to it, so copy the DLL to `objs` first:

```bash
cp objs/lib/ModSecurity/build/win32/build/Release/libModSecurity.dll objs/
objs/nginx.exe -V
```

The output lists `built with OpenSSL` and the version from step 4, and `--add-module=objs/lib/ModSecurity-nginx`.

Type `exit` to return to the command prompt, and continue with the [tests](#tests).

If you closed the MSYS2 shell between steps 4 and 6, the variables of step 4 are lost. Start the MSYS2 shell again (step 1), then load them again before you continue:

```bash
cd /c/src/nginx
set -a; . objs/lib/versions.env; set +a
```

## Tests

The tests run in the **command prompt**, after `exit` from the MSYS2 shell or in a new command prompt. They are the nginx test suite (nginx-tests) with the tests of ModSecurity-nginx copied in.

```bat
cd /d C:\src\nginx
git clone -c advice.detachedHead=false --depth 1 https://github.com/nginx/nginx-tests.git test
cd test
copy ..\objs\lib\ModSecurity-nginx\tests\*.*
if not exist C:\TEMP mkdir C:\TEMP
set TEMP=C:\TEMP
set TEST_NGINX_BINARY=..\objs\nginx.exe
prove modsecurity*.t
```

The run ends with `All tests successful.`

NOTES

 * `prove` comes with Strawberry Perl. If the command prompt does not find it, run `set PATH=C:\Strawberry\perl\bin;%PATH%` first.
 * `TEST_NGINX_BINARY` requires path with backslashes. nginx won't work with path with slashes.
 * The tests generate nginx configuration and associated files (such as log files) on the temp directory indicated by the `TEMP` environment variable. nginx won't work if the path contains spaces or short path names with the `~` character, which is why the steps set `TEMP` to `C:\TEMP`.
 * On Windows the test run sometimes hangs, in the suites that use `run_daemon()`. Stop it with Ctrl+C.

To run the tests again later, for example after a [rebuild](#rebuild), skip the `git clone` line:

```bat
cd /d C:\src\nginx\test
copy ..\objs\lib\ModSecurity-nginx\tests\*.*
set TEMP=C:\TEMP
set TEST_NGINX_BINARY=..\objs\nginx.exe
prove modsecurity*.t
```

## Rebuild

To build again after the first build, start the MSYS2 shell as in [step 1](#1-command-prompt-start-the-msys2-shell) and go to the nginx directory:

```bash
cd /c/src/nginx
```

Then follow the case that fits. The steps of the first build that are not listed here do not need to run again.

**After a change to ModSecurity-nginx**, for example after editing its sources in `objs/lib/ModSecurity-nginx` or after `git -C objs/lib/ModSecurity-nginx pull`. In the **MSYS2 shell**:

```bash
rm -f /usr/bin/link
export PATH=/c/Strawberry/perl/bin:$PATH
nmake
```

`nmake` compiles the changed files and links `objs/nginx.exe` again. `rm -f /usr/bin/link` is there because an MSYS2 update can bring the file back. If the change touched the `config` file of ModSecurity-nginx (for example new source files), run `set -a; . objs/lib/versions.env; set +a` and then all of [step 6](#6-msys2-shell-build-nginx) instead.

**After an update of libModSecurity.** In the **MSYS2 shell**:

```bash
cd objs/lib/ModSecurity
git pull
git submodule update --init --recursive
cmd //c vcbuild.bat
cd ../../..
cp objs/lib/ModSecurity/build/win32/build/Release/libModSecurity.dll objs/
```

Then build nginx as after a change to ModSecurity-nginx.

**For a newer nginx, or other PCRE2, zlib or OpenSSL versions**, start again in a new nginx directory. Deleting the old one also deletes the ModSecurity-nginx clone of step 3 in it (`objs/lib/ModSecurity-nginx`), with any local changes. Commit and push your changes first, or move the clone out of the way, for example with `mv /c/src/nginx/objs/lib/ModSecurity-nginx /c/src/`. Then, in the **MSYS2 shell**, delete the old directory:

```bash
cd /c/src
rm -rf nginx
```

Then run steps 3 to 7 of the [first build](#first-build). If you moved the ModSecurity-nginx clone, move it back to `objs/lib/ModSecurity-nginx` in step 3 instead of cloning it. Step 2 is only needed again after you installed another Visual Studio version, and the libModSecurity build is faster this time, because Conan keeps its packages.

After each rebuild, run the [tests](#tests) again in the **command prompt**.

## Docker container

A `Dockerfile` configuration file is provided in the `docker` subdir that creates a Windows container image which installs the [prerequisites](#prerequisites) and builds libModSecurity v3 and nginx w/ModSecurity-nginx.

NOTE: Windows containers are supported in Docker Desktop for Windows, using the *Switch to Windows containers...* option on the context menu of the system tray icon.

To build the docker image, execute the following command (from the `win32\docker` directory):

 * `docker build -t modsecurity_nginx:latest -m 4GB .`

The build runs the ModSecurity-nginx tests. These build arguments (`--build-arg NAME=value`) change what it builds:

 * `MOD_SECURITY_TAG`: the libModSecurity branch or tag (default `v3/master`).
 * `MOD_SECURITY_NGINX_REPO`: the ModSecurity-nginx repository (default `https://github.com/owasp-modsecurity/ModSecurity-nginx.git`).
 * `MOD_SECURITY_NGINX_TAG`: a branch, tag or commit SHA of that repository (default `master`).
 * `RUN_TESTS=0`: skips the tests, to run them in a container of the image instead.

NOTE: On Windows the test run sometimes hangs, in the suites that use `run_daemon()`, and then the `docker build` does not finish. To run the tests with a time limit of your own, build with `--build-arg RUN_TESTS=0` and run them in a container of the image:

 * `docker run --rm -w C:\src\nginx\test -e TEST_NGINX_BINARY=..\objs\nginx.exe --entrypoint cmd modsecurity_nginx:latest /S /C prove modsecurity*.t`

NOTE: `build-nginx.sh` fetches PCRE2, zlib and OpenSSL with the `.github/scripts` of the ModSecurity-nginx checkout, so `MOD_SECURITY_NGINX_TAG` must name a version that has `.github/scripts/fetch-nginx-libs.sh` (v1.0.4 and older do not).

The `win32-docker` workflow (`.github/workflows/win32-docker.yml`) builds this image and tests it, and the `win32-readme` workflow (`.github/workflows/win32-readme.yml`) follows the [first build](#first-build) and [tests](#tests) steps of this README on a Windows Server 2022 runner. Each runs for changes to its own files and once a week.

Once the image is generated, the built binaries are located in the `C:\src\nginx\objs` directory.

To extract the built binaries from the image, you can execute the following commands:

 * `docker container create --name [container_name] modsecurity_nginx`
 * `docker cp [container_name]:C:\src\nginx\objs\nginx.exe .`
 * `docker cp [container_name]:C:\src\nginx\objs\libModSecurity.dll .`

Additionally, the image can be used interactively for additional development work by executing:

 * `docker run -it modsecurity_nginx`

## Miscellaneous

The ModSecurity-nginx connector is built as a static nginx module. It looks as if there's currently no support for dynamic modules on nginx for Windows using MSVC.

It may be possible to cross-compile for Windows using gcc/clang, which may enable building using dynamic modules too.
