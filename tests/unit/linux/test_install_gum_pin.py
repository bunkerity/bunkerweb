"""The pinned gum release and the way the installer verifies its checksums (dev ef49fb234).

gum 2 signs checksums.txt with a sigstore bundle and no longer ships the .sig and .pem files.
"""

import re

from _installer_single import installer_text
from _t7_helpers import function

# From https://github.com/charmbracelet/gum/releases/download/v2.0.2/checksums.txt
GUM_2_0_2 = {
    "GUM_SHA256_LINUX_X86_64": "d842e06d93dbed90af48cb8dd10698db6f22e331fc40346bb37bbc753109edc2",
    "GUM_SHA256_LINUX_ARM64": "8ebf8b54ec1e8c81f2bb58b59ff9b70998186a4d11375f0cf357b80e0ccfa1d5",
}


def test_gum_is_pinned_to_2_0_2_with_its_published_hashes():
    text = installer_text()
    assert re.search(r'^readonly GUM_VERSION="2\.0\.2"$', text, re.M)
    for name, digest in GUM_2_0_2.items():
        assert re.search(rf'^readonly {name}="{digest}"$', text, re.M), name


def test_cosign_checks_the_sigstore_bundle_against_the_charm_workflow_identity():
    body = function(installer_text(), "install_gum_silent")
    assert "checksums.txt.sigstore.json" in body and "--bundle checksums.txt.sigstore.json" in body
    assert "--certificate-identity 'https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main'" in body
    assert "--certificate-github-workflow-repository charmbracelet/gum" in body
    assert "checksums.txt.sig" not in body.replace("checksums.txt.sigstore.json", "") and "checksums.txt.pem" not in body
