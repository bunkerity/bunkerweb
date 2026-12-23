"""The installer asks each distribution for the NGINX its package is built against, for the release being prepared."""

import re

import pytest
from _t7_helpers import ROOT, bash, block, function, installer_text, source

# Read from the CHANGELOG, not src/VERSION: the next release is named there before the version bump.
RELEASE = re.search(r"^## v(\S+)", source("CHANGELOG.md"), re.M).group(1)


@pytest.mark.parametrize("dockerfile", sorted(ROOT.glob("src/linux/Dockerfile-*")), ids=lambda p: p.name)
def test_installer_nginx_matches_package_build(dockerfile):
    distro, _, release = dockerfile.name.removeprefix("Dockerfile-").partition("-")
    built = re.search(r"^ENV NGINX_VERSION=(\S+)$", dockerfile.read_text(), re.M).group(1)
    text = installer_text()
    tables = block(text, r"^DEFAULT_NGINX_VERSION=.*?^declare -A _NGINX_VERSION_BY_BW_FEDORA_43=\(.*?^\)\n", "NGINX tables")
    # Only Fedora resolves per distribution, and its Dockerfile names carry the release number.
    result = bash(
        f'{tables}{function(text, "resolve_nginx_version")}BUNKERWEB_VERSION=$1 DISTRO_ID=$2 DISTRO_VERSION=$3\nresolve_nginx_version', RELEASE, distro, release
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == built, f"{dockerfile.name} builds against NGINX {built}, the installer resolves {result.stdout} for {RELEASE}"
