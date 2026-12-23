"""A lease the CrowdSec spec waits to see in the database must outlive one `sync-bans` pass.

`sync-bans` copies the leases alive at its pass, once a minute. With a 30 s lease the passes can all land in the last
seconds of one for as long as the script waits, so it failed or passed on the phase between the two clocks.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = (ROOT / "tests/core/crowdsec.yml").read_text(encoding="utf-8")
# "every minute" plus what the scheduler loop and the dispatch add to it.
SYNC_PERIOD = 62


def test_every_spec_lease_outlives_a_sync_bans_pass():
    jobs = json.loads((ROOT / "src/common/core/jobs/plugin.json").read_text(encoding="utf-8"))["jobs"]
    assert next(job for job in jobs if job["name"] == "sync-bans")["every"] == "minute"

    leases = [int(value) for value in re.findall(r'CROWDSEC_BAN_REFRESH: "(\d+)s"', SPEC)]
    # The time a lease must have left when the script matches it with the database row.
    needed = int(re.search(r'found\[0\]\["exp"\] >= (\d+) and', SPEC).group(1))

    assert leases and all(lease - SYNC_PERIOD >= needed for lease in leases), (leases, needed)
