"""Every Let's Encrypt job-cache file that holds a DNS credential or an ACME key is sensitive, whatever the job name.

`certbot-new.py` builds its `Job` with `__file__.replace("new", "renew")`, so the DNS credential files it caches are
stored under the job name `certbot-renew`, not under the name of the script. The table in `common_utils` must class them
for both names. The expected names are read from the writers, not retyped, so a new job name or file type that
ships without a table entry fails here.
"""

import json
import re
from pathlib import Path

import pytest

from common_utils import is_sensitive_job_cache_file  # type: ignore

LE_DIR = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "letsencrypt"
CERTBOT_NEW = (LE_DIR / "jobs" / "certbot-new.py").read_text()
PROVIDERS = (LE_DIR / "jobs" / "letsencrypt_providers.py").read_text()

LE_ARCHIVE = "folder:/var/cache/bunkerweb/letsencrypt/etc.tgz"
PLUGIN_JOB_NAMES = [job["name"] for job in json.loads((LE_DIR / "plugin.json").read_text())["jobs"]]
# Same derivation as `Job.__init__`: the stem of the file the job object is built from.
WRITER_JOB_NAME = Path("certbot-new.py".replace("new", "renew")).stem
CREDENTIAL_TYPES = sorted(set(re.findall(r'def get_file_type\(\) -> Literal\["([a-z]+)"\]', PROVIDERS)))
JOB_NAMES = sorted({WRITER_JOB_NAME, *PLUGIN_JOB_NAMES})


def test_the_name_the_writer_uses_is_the_one_assumed_here():
    assert re.search(r'Job\(LOGGER, __file__\.replace\("new", "renew"\)\)', CERTBOT_NEW)
    assert WRITER_JOB_NAME == "certbot-renew"
    assert {"certbot-new", "certbot-renew"} <= set(JOB_NAMES)
    assert {"ini", "json", "env"} <= set(CREDENTIAL_TYPES)


@pytest.mark.parametrize("job", JOB_NAMES)
@pytest.mark.parametrize("ext", CREDENTIAL_TYPES)
def test_dns_credential_files_are_sensitive_under_every_job_name(job, ext):
    assert is_sensitive_job_cache_file(f"credentials_0123456789ab.{ext}", "letsencrypt", job) is True


@pytest.mark.parametrize("job", JOB_NAMES)
def test_the_account_and_key_archive_is_sensitive_under_every_job_name(job):
    assert is_sensitive_job_cache_file(LE_ARCHIVE, "letsencrypt", job) is True


@pytest.mark.parametrize("job", JOB_NAMES)
def test_public_material_and_other_plugins_stay_readable(job):
    assert is_sensitive_job_cache_file("public_suffix_list.dat", "letsencrypt", job) is False
    assert is_sensitive_job_cache_file("credentials_xyz.ini", "letsencrypt", job) is False
    assert is_sensitive_job_cache_file("credentials_0123456789ab.ini.bak", "letsencrypt", job) is False
    assert is_sensitive_job_cache_file("credentials_0123456789ab.ini", "other", job) is False
    assert is_sensitive_job_cache_file("folder:/var/cache/bunkerweb/letsencrypt/other.tgz", "letsencrypt", job) is False
