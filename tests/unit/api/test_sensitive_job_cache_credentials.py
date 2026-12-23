"""The job cache of the Let's Encrypt, ACME and Prometheus exporter plugins holds credentials: administrators only.

certbot-new.py writes the DNS credentials file, the provider sidecar files and the archive of the whole certbot state under
the job name `certbot-renew`. The PRO acme and prometheus_exporter plugins cache account keys and a private key under names
that cannot be renamed. A caller holding only a cache read permission must not get any of them.
"""

from pathlib import Path

import pytest
from common_utils import is_sensitive_job_cache_file  # type: ignore

CERTBOT_NEW = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"


@pytest.mark.parametrize("job", ["certbot-new", "certbot-renew"])
@pytest.mark.parametrize(
    "name",
    ["credentials_0123456789ab.ini", "cloudflare_0123456789ab.json", "folder:/var/cache/bunkerweb/letsencrypt/etc.tgz"],
)
def test_certbot_credentials_and_state_are_sensitive(job, name):
    assert is_sensitive_job_cache_file(name, "letsencrypt", job)


@pytest.mark.parametrize("job", ["certbot-new", "certbot-renew"])
def test_the_public_suffix_list_stays_readable(job):
    assert not is_sensitive_job_cache_file("public_suffix_list.dat", "letsencrypt", job)


def test_certbot_names_are_not_sensitive_for_another_plugin():
    assert not is_sensitive_job_cache_file("credentials_0123456789ab.ini", "other", "certbot-renew")


@pytest.mark.parametrize("job", ["acme-renew", "acme-new"])
def test_the_acme_state_archive_is_sensitive(job):
    assert is_sensitive_job_cache_file("folder:/var/cache/bunkerweb/acme/etc.tgz", "acme", job)


@pytest.mark.parametrize("name", ["monitor.json", "ct-monitor.json"])
def test_the_acme_monitoring_files_stay_readable(name):
    assert not is_sensitive_job_cache_file(name, "acme", "acme-monitor")


def test_the_prometheus_exporter_key_pair_is_sensitive():
    assert is_sensitive_job_cache_file("pair.pem", "prometheus_exporter", "prometheus-exporter-cert")
    assert not is_sensitive_job_cache_file("pair.pem", "other", "prometheus-exporter-cert")


def test_the_crowdsec_client_key_is_sensitive():
    assert is_sensitive_job_cache_file("client.key", "crowdsec", "crowdsec-conf")
    assert not is_sensitive_job_cache_file("client.crt", "crowdsec", "crowdsec-conf")


def test_certbot_new_caches_everything_under_the_renew_job_name():
    """The mapping lists both names because certbot-new.py builds its Job from the renew name."""
    assert '__file__.replace("new", "renew")' in CERTBOT_NEW.read_text()
