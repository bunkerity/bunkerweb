# escape=`

# References
#
#  * Building nginx on the Win32 platform with Visual C
#    * https://nginx.org/en/docs/howto_build_on_win32.html
#  * libModSecurity Windows build information
#    * https://github.com/owasp-modsecurity/ModSecurity/blob/v3/master/build/win32/README.md
#  * ModSecurity-nginx - Compilation
#    * https://github.com/owasp-modsecurity/ModSecurity-nginx#compilation

ARG FROM_IMAGE=mcr.microsoft.com/windows/servercore:ltsc2022
FROM ${FROM_IMAGE}

# reset the shell.
SHELL ["cmd", "/S", "/C"]

# set up environment to collect install errors.
COPY InstallBuildTools.cmd C:\TEMP\
ADD https://aka.ms/vscollect.exe C:\TEMP\collect.exe

# download channel for fixed install.
ARG CHANNEL_URL=https://aka.ms/vs/17/release/channel
ADD ${CHANNEL_URL} C:\TEMP\VisualStudio.chman

# download and install Build Tools for Visual Studio 2022 for native desktop workload.
# (libModSecurity's vcbuild.bat uses the "Visual Studio 17 2022" CMake generator)
# The aka.ms links always serve the current VS 2022 release, so they have no
# fixed SHA-256; the Visual Studio Installer checks the packages it downloads.
ADD https://aka.ms/vs/17/release/vs_buildtools.exe C:\TEMP\vs_buildtools.exe
RUN C:\TEMP\InstallBuildTools.cmd C:\TEMP\vs_buildtools.exe --quiet --wait --norestart --nocache `
    --channelUri C:\TEMP\VisualStudio.chman `
    --installChannelUri C:\TEMP\VisualStudio.chman `
    --add Microsoft.VisualStudio.Workload.VCTools  `
    --includeRecommended `
    --installPath C:\BuildTools

# download & install git
# (the installer of a .windows.N release with N > 1 is named Git-<version>.N-64-bit.exe)
ARG GIT_TAG=v2.56.1.windows.2
ARG GIT_BINARY=Git-2.56.1.2-64-bit.exe
ARG GIT_URL=https://github.com/git-for-windows/git/releases/download/${GIT_TAG}/${GIT_BINARY}
# the "digest" GitHub shows for the release asset
ARG GIT_SHA256=4666c08263a3d9e2b2631cc27a4b4b4fac67ce9815470b8fe10219dc09bd8b1f

COPY git.inf C:\TEMP\
ARG INSTALLER=C:\TEMP\${GIT_BINARY}
ADD ${GIT_URL} ${INSTALLER}
RUN powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 $env:INSTALLER).Hash `
        -ne $env:GIT_SHA256) { throw ('SHA-256 mismatch: ' + $env:INSTALLER) }" && `
    %INSTALLER% /SP- /VERYSILENT /SUPPRESSMSGBOXES /NOCANCEL `
    /NORESTART /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS /LOADINF=git.inf

# download & setup conan (for libModSecurity build)
ARG CONAN_VERSION=2.35.0
ARG CONAN_BINARY=conan-${CONAN_VERSION}-windows-x86_64-installer.exe
ARG CONAN_URL=https://github.com/conan-io/conan/releases/download/${CONAN_VERSION}/${CONAN_BINARY}
ARG CONAN_SHA256=427d1c6d7e2027766df56956a0d3904529d232dc55cb59be3ffb228027e5b421

ARG INSTALLER=C:\TEMP\${CONAN_BINARY}
ADD ${CONAN_URL} ${INSTALLER}
RUN powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 $env:INSTALLER).Hash `
        -ne $env:CONAN_SHA256) { throw ('SHA-256 mismatch: ' + $env:INSTALLER) }" && `
    %INSTALLER% /SP- /VERYSILENT /SUPPRESSMSGBOXES

# download & setup Strawberry Perl (nginx requires a native Windows perl version to build)
ARG PERL_VERSION=5.42.3.1
ARG PERL_TAG=SP_54231_64bit
ARG PERL_BINARY=strawberry-perl-${PERL_VERSION}-64bit.msi
ARG PERL_URL=https://github.com/StrawberryPerl/Perl-Dist-Strawberry/releases/download/${PERL_TAG}/${PERL_BINARY}
ARG PERL_SHA256=b0adbd4f1b3fc0a91b96cdff647cabcb6d3dd4bf05d9ee6f4f4fb76913ac57cd

ARG INSTALLER=C:\TEMP\${PERL_BINARY}
ADD ${PERL_URL} ${INSTALLER}
RUN powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 $env:INSTALLER).Hash `
        -ne $env:PERL_SHA256) { throw ('SHA-256 mismatch: ' + $env:INSTALLER) }" && `
    msiexec /i %INSTALLER% /quiet /qn /norestart

# msys2 (to build nginx)
#
# References
#
#  * Using MSYS2 in CI
#    * https://www.msys2.org/docs/ci/
#
# A dated msys2-installer release, which has a fixed SHA-256 (the nightly
# build changes every day); pacman then updates it.
ARG MSYS2_TAG=2026-11-20
ARG MSYS2_BINARY=msys2-base-x86_64-20261120.sfx.exe
ARG MSYS2_SHA256=4f6dadfdb2c9be5fc1938e30b635cb72bb4344c35e8b6fd225bc3250fcab5897

SHELL ["powershell", "-Command", "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue';"]

RUN [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; `
  Invoke-WebRequest -UseBasicParsing -uri "https://github.com/msys2/msys2-installer/releases/download/$env:MSYS2_TAG/$env:MSYS2_BINARY" -OutFile msys2.exe; `
  if ((Get-FileHash -Algorithm SHA256 msys2.exe).Hash -ne $env:MSYS2_SHA256) { throw 'SHA-256 mismatch: msys2.exe' }; `
  .\msys2.exe -y -oC:\; `
  Remove-Item msys2.exe ; `
  function msys() { C:\msys64\usr\bin\bash.exe @('-lc') + @Args; } `
  msys ' '; `
  msys 'pacman --noconfirm -Syuu'; `
  msys 'pacman --noconfirm -Syuu'; `
  msys 'pacman --noconfirm -Scc';

# revert back to the default shell (cmd.exe)
SHELL ["cmd", "/S", "/C"]

# create src dir
ARG SRC_DIR=C:\src

WORKDIR C:\
RUN cmd.exe /C md %SRC_DIR%

WORKDIR ${SRC_DIR}

# nginx
#

RUN git clone -c advice.detachedHead=false --depth 1 https://github.com/nginx/nginx.git

ARG NGINX_DIR=${SRC_DIR}\nginx
WORKDIR ${NGINX_DIR}

# nginx/tests
RUN git clone -c advice.detachedHead=false --depth 1 https://github.com/nginx/nginx-tests.git test

ARG NGINX_LIBS_DIR=${NGINX_DIR}\objs\lib

# libModSecurity
#

WORKDIR ${NGINX_LIBS_DIR}

ARG MOD_SECURITY_TAG=v3/master
RUN git clone -c advice.detachedHead=false --depth 1 --branch %MOD_SECURITY_TAG% https://github.com/owasp-modsecurity/ModSecurity.git

ARG MOD_SECURITY_DIR=${NGINX_LIBS_DIR}\ModSecurity
WORKDIR ${MOD_SECURITY_DIR}

# fetch submodules (bindings/python, others/libinjection, others/mbedtls,
# test/test-cases/secrules-language-tests), recursively: the build needs
# mbedtls' own tf-psa-crypto submodule; then set up the conan profile for the
# MSVC compiler, build, and copy the DLL to objs.
# Conan builds the dependencies without a prebuilt binary from source. As in
# test.yml, their source downloads retry 10 times, 30 seconds apart, instead
# of Conan's default of 2 retries, 5 seconds apart.
RUN git submodule update --init --recursive && `
    C:\BuildTools\VC\Auxiliary\Build\vcvars64.bat && conan profile detect --force && `
    powershell -NoProfile -Command "$ErrorActionPreference = 'Stop'; `
        $conanHome = conan config home; `
        if ($LASTEXITCODE -or -not $conanHome) { throw 'conan config home failed' }; `
        Add-Content (Join-Path $conanHome 'global.conf') `
            'tools.files.download:retry=10', 'tools.files.download:retry_wait=30'" && `
    vcbuild.bat && `
    copy build\win32\build\Release\libModSecurity.dll ..\..

# ModSecurity-nginx
# (build-nginx.sh fetches PCRE2, zlib & OpenSSL with its .github/scripts)
#

WORKDIR ${NGINX_LIBS_DIR}

# a branch, tag or commit of MOD_SECURITY_NGINX_REPO (fetched by name or SHA)
ARG MOD_SECURITY_NGINX_REPO=https://github.com/owasp-modsecurity/ModSecurity-nginx.git
ARG MOD_SECURITY_NGINX_TAG=master
RUN git init -q ModSecurity-nginx && `
    git -C ModSecurity-nginx fetch -q --depth 1 %MOD_SECURITY_NGINX_REPO% %MOD_SECURITY_NGINX_TAG% && `
    git -C ModSecurity-nginx -c advice.detachedHead=false checkout -q FETCH_HEAD && `
    copy ModSecurity-nginx\tests\*.* ..\..\test

# nginx w/ModSecurity-nginx
#

WORKDIR ${NGINX_DIR}

COPY build-nginx.sh ${NGINX_DIR}
COPY build-nginx-bootstrap.bat ${NGINX_DIR}

RUN cmd.exe /C build-nginx-bootstrap.bat

# execute ModSecurity-nginx tests (RUN_TESTS=0 skips them, to run them in a
# container of the image instead)
WORKDIR ${NGINX_DIR}\test

ARG RUN_TESTS=1
RUN if "%RUN_TESTS%"=="1" (set "TEST_NGINX_BINARY=..\objs\nginx.exe" && prove modsecurity*.t)

# setup container's entrypoint
#

WORKDIR ${NGINX_DIR}

# Use developer command prompt and start PowerShell if no other command specified.
ENTRYPOINT ["C:\\BuildTools\\VC\\Auxiliary\\Build\\vcvars64.bat", "&&", "powershell.exe", "-NoLogo", "-ExecutionPolicy", "Bypass"]
