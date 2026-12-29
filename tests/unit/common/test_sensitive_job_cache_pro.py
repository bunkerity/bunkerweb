"""Key material that PRO plugins cache under names the `.secret` convention does not cover stays administrator-only.

The names are the ones the PRO writers store (they live in a repository this suite cannot read, so they are pinned here):

- `acme`: `acme-new.py` builds its `Job` from its own path with `new` replaced by `renew`, and `acme-renew.py` from its own
  file, so `JOB.cache_dir(/var/cache/bunkerweb/acme/etc)` stores `folder:/var/cache/bunkerweb/acme/etc.tgz` (account keys,
  certificate private keys, DNS credentials) under the job name `acme-renew`. `acme-new` is listed for the same drift
  reason as Let's Encrypt.
- `prometheus_exporter`: `prometheus-exporter-cert.py` caches `pair.pem` (certificate chain plus private key) under the job
  name `prometheus-exporter-cert`.

PRO versions released before they adopt the `.secret` naming keep these names, so the table has to class them.
"""

import pytest

from common_utils import is_sensitive_job_cache_file  # type: ignore

ACME_ARCHIVE = "folder:/var/cache/bunkerweb/acme/etc.tgz"


@pytest.mark.parametrize("job", ["acme-renew", "acme-new"])
def test_acme_archive_is_sensitive(job):
    assert is_sensitive_job_cache_file(ACME_ARCHIVE, "acme", job) is True


@pytest.mark.parametrize("job", ["acme-renew", "acme-new", "acme-monitor", "acme-ct-monitor"])
def test_acme_public_siblings_stay_readable(job):
    for name in (
        "public_suffix_list.dat",
        "monitor.json",
        "ct-monitor.json",
        "pending_action_renew_0123abcd.json",
        "folder:/var/cache/bunkerweb/acme/other.tgz",
    ):
        assert is_sensitive_job_cache_file(name, "acme", job) is False
    assert is_sensitive_job_cache_file(ACME_ARCHIVE, "other", job) is False


def test_exporter_key_pair_is_sensitive():
    assert is_sensitive_job_cache_file("pair.pem", "prometheus_exporter", "prometheus-exporter-cert") is True


def test_exporter_siblings_and_other_plugins_stay_readable():
    assert is_sensitive_job_cache_file("pair.pem.bak", "prometheus_exporter", "prometheus-exporter-cert") is False
    assert is_sensitive_job_cache_file("ca.pem", "prometheus_exporter", "prometheus-exporter-cert") is False
    assert is_sensitive_job_cache_file("pair.pem", "prometheus_exporter", "other-job") is False
    assert is_sensitive_job_cache_file("pair.pem", "other", "prometheus-exporter-cert") is False
