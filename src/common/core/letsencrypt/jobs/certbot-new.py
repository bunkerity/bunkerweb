#!/usr/bin/env python3

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from ipaddress import ip_address
from json import dumps, loads
from math import ceil
from os import getenv, scandir, sep
from os.path import join
from pathlib import Path
from re import MULTILINE, finditer, search
from shlex import quote
from subprocess import DEVNULL, PIPE, STDOUT, Popen, run
from sys import executable as sys_executable, exit as sys_exit, path as sys_path
from time import monotonic, sleep, time
from threading import Event, Lock, Thread
from traceback import format_exc
from typing import Dict, Iterable, List, Optional, Set, Tuple, Union, cast
from certbot_concurrency import (
    CertbotPaths,
    ensure_accounts,
    ensure_accounts_for_orphans,
    ensure_zerossl_accounts,
    finalize_certbot_run,
    prepare_certbot_paths,
    select_account_id,
)

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from requests import get

from common_utils import bytes_hash, effective_cpu_count, file_hash, parse_duration_int  # type: ignore
from jobs import Job, can_requeue, job_requeue_count, job_requeue_state, note_deferral, request_requeue  # type: ignore
from logger import getLogger  # type: ignore

from letsencrypt_utils import (
    CERTBOT_BIN,
    DEPS_PATH,
    LETSENCRYPT_CACHE_PATH as CACHE_PATH,
    LETSENCRYPT_DATA_PATH as DATA_PATH,
    LETSENCRYPT_JOBS_PATH as JOBS_PATH,
    LETSENCRYPT_LOGS_DIR as LOGS_DIR,
    LETSENCRYPT_WORK_DIR as WORK_DIR,
    certbot_log_backup_flags,
    ZEROSSL_BOT_SCRIPT,
    build_certbot_env,
    extract_provider,
    is_supported_provider,
    get_expected_acme_directory,
    is_stale_account_line,
    le_cache_write_lock,
    letsencrypt_cache_consistent,
    prepare_logs_dir,
    purge_lineage,
    purge_stale_account,
    resolve_certbot_entrypoint,
    stream_certbot,
    sanitize_and_persist,
)

LOG_LEVEL = getenv("CUSTOM_LOG_LEVEL", getenv("LOG_LEVEL", "INFO")).upper()
LOGGER = getLogger("LETS-ENCRYPT.NEW")
LOGGER_CERTBOT = getLogger("LETS-ENCRYPT.NEW.CERTBOT")

ZEROSSL_API_KEY_HASHES_PATH = DATA_PATH.joinpath("renewal", ".bw-zerossl-api-key-hashes.json")
MERGE_LOCK = Lock()
RUNNING_LOCK = Lock()
RUNNING_CERTBOT = 0
MONITOR_STOP = Event()
MONITOR_THREAD: Optional[Thread] = None

# Set by the main flow when a dispatcher stands behind this run: no order starts after this `monotonic()` time and a failed order is not waited for. The job
# then ends and is queued again for the rest, so that the only slot of its lane, which a configuration push waits for, is free in between.
YIELD_AT = None  # a `monotonic()` time
# The first order of a run always starts, so that every run makes progress.
ORDER_STARTED = Event()
# The orders each service already made in the earlier runs of this chain.
TRIES = {}
# ACME accounts this chain retired: the next run restores the database copy, which can still hold them.
PURGED_ACCOUNTS = set()


def hook_command(script: str) -> str:
    # certbot runs a hook through a shell, so the shebang would pick the system python3 (3.9 on RHEL 9), which cannot import the bundled deps
    return f"{quote(sys_executable)} {quote(JOBS_PATH.joinpath(script).as_posix())}"


def _monitor_certbot_progress() -> None:
    while not MONITOR_STOP.wait(10):
        with RUNNING_LOCK:
            running = RUNNING_CERTBOT
        if running > 0:
            LOGGER.info("⏳ Still generating certificate(s)...")


def retained_credential_files(data_path: Path, cache_path: Path) -> Optional[Set[str]]:
    """Names of the files in `cache_path` that a lineage still in `data_path/renewal` needs to renew.

    A renewal conf points at its credentials file (`dns_multi_credentials`), and that file names the provider's sidecars (the google service-account JSON) by their
    path in `cache_path`. This is the truth about what a surviving certificate renews with: it does not depend on whether this run issued anything, so a failed
    renewal or SAN expansion (previous certificate still served) keeps its files. Returns None when anything it must read cannot be read (the `renewal` directory, a
    conf, a credentials file, the cache directory): an unreadable source hides what it references, so the caller must not delete anything on that basis. The
    directories are listed with `scandir`, not `glob`: `glob` swallows the `PermissionError` of an unreadable directory and answers "empty". Only a `renewal`
    directory that does not exist (a fresh install, no lineage yet) is an empty answer.
    """
    kept: Set[str] = set()
    try:
        with scandir(data_path.joinpath("renewal")) as entries:
            confs = sorted(entry.name for entry in entries if entry.name.endswith(".conf"))
    except FileNotFoundError:
        return kept
    except OSError:
        return None
    sidecars: Optional[Set[str]] = None
    for conf_name in confs:
        try:
            content = data_path.joinpath("renewal", conf_name).read_text()
        except (OSError, UnicodeDecodeError):
            return None
        for match in finditer(r"^dns_\w+_credentials\s*=\s*(\S+)$", content, MULTILINE):
            credentials = Path(match.group(1))
            if credentials.parent != cache_path:
                continue
            kept.add(credentials.name)
            try:
                body = credentials.read_text()
            except FileNotFoundError:
                continue
            except (OSError, UnicodeDecodeError):
                return None
            if sidecars is None:
                try:
                    with scandir(cache_path) as entries:
                        sidecars = {entry.name for entry in entries if entry.name.endswith(".json")}
                except OSError:
                    return None
            kept.update(name for name in sidecars if cache_path.joinpath(name).as_posix() in body)
    return kept


def start_progress_monitor() -> None:
    global MONITOR_THREAD
    if MONITOR_THREAD and MONITOR_THREAD.is_alive():
        return
    MONITOR_STOP.clear()
    MONITOR_THREAD = Thread(target=_monitor_certbot_progress, daemon=True)
    MONITOR_THREAD.start()


def stop_progress_monitor() -> None:
    global MONITOR_THREAD
    MONITOR_STOP.set()
    if MONITOR_THREAD:
        MONITOR_THREAD.join(timeout=2)
        MONITOR_THREAD = None


IS_MULTISITE = getenv("MULTISITE", "no") == "yes"
CHALLENGE_TYPES = ("http", "dns")
PROFILE_TYPES = ("classic", "tlsserver", "shortlived")
# Names per certificate that Let's Encrypt accepts for each profile (letsencrypt.org/docs/profiles).
PROFILE_NAME_LIMITS = {"classic": 100, "tlsserver": 25, "shortlived": 25}
ACME_SERVER_TYPES = ("letsencrypt", "zerossl")
DNS_PROPAGATION_DEFAULT = "default"
CERTBOT_TIMEOUT = 900  # 15 minutes max for a single certbot invocation

# Set from certbot_new(), which can run in a thread pool, so the recovery below the generation loop
# knows a purge happened without threading a return value back through the executor.
STALE_ACCOUNT_PURGED = Event()


def normalize_server_names(server_names: str) -> Set[str]:
    """Return a normalized set of server names split on comma/space, lowercased and trimmed."""
    return {part.strip().lower() for part in server_names.replace(",", " ").split() if part.strip()}


def warn_profile_name_limit(service: str, config: Dict[str, Union[str, bool, int, Dict[str, str]]]) -> None:
    """Warn when a Let's Encrypt order carries more names than its profile allows. The order is still sent."""
    if config.get("acme_server") != "letsencrypt":
        return
    profile = str(config.get("profile") or "")
    max_names = PROFILE_NAME_LIMITS.get(profile)
    if max_names is None:
        return
    names_count = len(normalize_server_names(str(config.get("server_names") or "")))
    if names_count > max_names:
        LOGGER.warning(
            f"[Service: {service}] Let's Encrypt profile '{profile}' supports at most {max_names} names, but {names_count} were requested; continuing."
        )


def unissuable_names(names: List[str]) -> List[str]:
    """Return the names no public ACME CA can issue for: IPv6, non-public IPv4 and single-label hosts.

    Nothing else rejects them, so they reach certbot, fail on every run and keep the whole job
    red even when every other service got its certificate. Public IPv4 addresses are issuable
    depending on the service settings, see `ip_requirement_problems`.
    """
    unissuable = []
    for name in names:
        candidate = name.strip().lower().removeprefix("*.")
        try:
            ip = ip_address(candidate)
        except ValueError:
            if "." not in candidate.rstrip("."):
                unissuable.append(name)
        else:
            # is_global already rejects loopback, link-local, unspecified, reserved and broadcast, but not multicast.
            if ip.version != 4 or not ip.is_global or ip.is_multicast or name.strip().startswith("*."):
                unissuable.append(name)
    return unissuable


def split_ip_names(names: Iterable[str]) -> Tuple[List[str], List[str]]:
    """Split server names into (hostnames, IP literals)."""
    hostnames: List[str] = []
    ips: List[str] = []
    for name in names:
        try:
            ip_address(name.strip())
        except ValueError:
            hostnames.append(name)
        else:
            ips.append(name)
    return hostnames, ips


def ip_requirement_problems(acme_server: str, challenge: str, profile: str) -> List[str]:
    """Return the settings that keep a service from getting a certificate for an IP address."""
    problems = []
    if acme_server != "letsencrypt":
        problems.append("LETS_ENCRYPT_SERVER=letsencrypt (only Let's Encrypt issues IP certificates)")
    if challenge != "http":
        problems.append("LETS_ENCRYPT_CHALLENGE=http (an IP address cannot be validated with the dns challenge)")
    if profile != "shortlived":
        problems.append("LETS_ENCRYPT_PROFILE=shortlived (Let's Encrypt only issues IP certificates with that profile)")
    return problems


def certbot_name_args(server_names: str) -> List[str]:
    """Return the certbot arguments for the names: hostnames go to a single -d, each IP to its own --ip-address."""
    hostnames, ips = split_ip_names(name for name in server_names.split(",") if name)
    args = ["-d", ",".join(hostnames)] if hostnames else []
    for ip in ips:
        args.extend(["--ip-address", ip])
    return args


def names_only_added(config_names: Set[str], existing_names: Set[str]) -> bool:
    """Return True when the configured names are the existing ones plus added names and no removal."""
    return bool(existing_names) and existing_names < config_names


def warn_strict_sni_for_ips(services: Dict[str, Dict[str, Union[str, bool, int, Dict[str, str]]]]) -> None:
    """Warn once when strict SNI would refuse the clients that connect to an IP certificate by address."""
    if getenv("DISABLE_DEFAULT_SERVER_STRICT_SNI", "no").lower() != "yes":
        return
    if any(config["activated"] and split_ip_names(normalize_server_names(str(config["server_names"])))[1] for config in services.values()):
        LOGGER.warning(
            "DISABLE_DEFAULT_SERVER_STRICT_SNI=yes refuses TLS connections without SNI, and clients that connect to an IP address send none, "
            "so they will not be able to reach the IP certificate(s)."
        )


def filter_wildcard_names(names: Set[str]) -> Set[str]:
    """Drop wildcard entries (e.g. '*.example.com') from a set of server names."""
    return {name for name in names if not name.startswith("*.")}


def format_server_names(names: Set[str]) -> str:
    """Return a deterministic, certbot-friendly server names string."""
    return ",".join(sorted(names, key=lambda value: (0 if value.startswith("*.") else 1, value)))


def parse_certbot_domains(certificate_block: str) -> str:
    match = search(r"^\s*(Domains|Identifiers):\s+(.+)$", certificate_block, MULTILINE)
    if not match:
        return ""
    return " ".join(match.group(2).split()).replace(" ", ",")


def normalize_server_url(url: str) -> str:
    return url.strip().rstrip("/")


def load_zerossl_api_key_hashes() -> Dict[str, str]:
    if not ZEROSSL_API_KEY_HASHES_PATH.is_file():
        return {}

    try:
        data = loads(ZEROSSL_API_KEY_HASHES_PATH.read_text())
        if not isinstance(data, dict):
            return {}
        return {str(key): str(value) for key, value in data.items()}
    except BaseException as e:
        LOGGER.warning(f"Failed to read ZeroSSL API key hash file {ZEROSSL_API_KEY_HASHES_PATH}: {e}")
        return {}


def save_zerossl_api_key_hashes(hashes: Dict[str, str]) -> None:
    try:
        ZEROSSL_API_KEY_HASHES_PATH.parent.mkdir(parents=True, exist_ok=True)
        if not hashes:
            ZEROSSL_API_KEY_HASHES_PATH.unlink(missing_ok=True)
            return
        ZEROSSL_API_KEY_HASHES_PATH.write_text(dumps(hashes, sort_keys=True))
    except BaseException as e:
        LOGGER.warning(f"Failed to persist ZeroSSL API key hashes to {ZEROSSL_API_KEY_HASHES_PATH}: {e}")


status = 0

# --- Readiness gate (F-SCHED-3) -------------------------------------------------------------
# The change flags `push-configs` acknowledges once it has delivered to the instances
# (`core/jobs/jobs/push-configs.py`, `acknowledge_changes`). One list, so this gate cannot end up
# waiting on a flag nobody clears.
PUSH_CONFIGS_ACK_KEYS = ("custom_configs", "external_plugins", "pro_plugins", "instances")
# How long to leave a push in flight before looking again, and how many times. The product is the
# worst-case delay before issuance starts anyway, and it stays under the scheduler's own 300s
# APPLY_RETRY_INTERVAL re-arm so the two do not fight.
DEFER_SECONDS = 10
MAX_DEFERRALS = 20
# How long a run keeps starting orders before it hands the rest to a new run.
YIELD_AFTER_SECONDS = 60


def pending_configuration_changes(db) -> List[str]:
    """Which of push-configs' change flags are still raised; empty means it has nothing left to ship.

    This is the deferred-acknowledgement contract, not a new mechanism: since 1.7 those flags are
    cleared by the run that actually pushed, compare-and-set against the watermark it read
    (`Database.clear_applied_changes`), so all-clear genuinely means delivered.

    Fails OPEN. A metadata read that raises returns "nothing pending", because a database hiccup
    must not become a reason to withhold certificates.
    """
    try:
        metadata = db.get_metadata()
    except BaseException as e:
        LOGGER.warning(f"Could not read the configuration change flags, not deferring: {e}")
        return []
    pending = [key for key in PUSH_CONFIGS_ACK_KEYS if metadata.get(f"{key}_changed")]
    # Shaped {plugin_id: last_config_change} rather than a bool -- a settings change raises one
    # entry per affected plugin and push-configs clears them one by one.
    if metadata.get("plugins_config_changed"):
        pending.append("plugins_config")
    return pending


def defer_until_configuration_is_delivered(db) -> bool:
    """True when this run deferred and the caller must exit without issuing anything.

    certbot-new and push-configs are dispatched in the same batch and share the heavy lane (one slot
    by default, more where one worker serves every queue), so an HTTP-01 validation can start before
    push-configs has delivered the challenge location (`confs/server-http/lets-encrypt.conf`) and the service's own server block. The
    validation then hits an instance that does not serve the name yet; with
    LETS_ENCRYPT_MAX_RETRIES defaulting to 0 the whole run is two attempts 30s apart, so a slow
    push costs every service its certificate for that boot. Raising that setting is NOT the fix --
    it trades a readiness race for ACME rate-limit exposure, per service.

    Deferring is a re-dispatch through the broker, never a sleep: waiting here would hold the slot
    of the heavy lane against the very push it is waiting for.

    The budget is deliberately finite and running anyway is deliberately the fallback. An instance
    that stays down keeps these flags raised forever, and a gate that can never open would be a
    new way to never get a certificate -- strictly worse than the race it closes. Once the budget
    is spent this run behaves exactly as it did before the gate existed.
    """
    pending = pending_configuration_changes(db)
    if not pending:
        return False

    reason = "the configuration has not reached the instances yet (pending: " + ", ".join(pending) + ")"
    deferrals = job_requeue_count()

    if not can_requeue():
        LOGGER.warning(f"{reason}; nothing can re-dispatch this run, so proceeding -- validation may fail if an instance is not serving the challenge yet")
        return False

    if deferrals >= MAX_DEFERRALS:
        LOGGER.error(
            f"{reason}, and it still has not after {deferrals} deferrals ({deferrals * DEFER_SECONDS}s). "
            "Proceeding anyway; an instance that never converges must not block certificate issuance forever. "
            "Check that every registered instance is up and that push-configs is completing."
        )
        return False

    request_requeue(DEFER_SECONDS, reason, LOGGER)
    # A run that only waits must not read as a successful issuance.
    note_deferral(reason)
    return True


def retry_delay(tries: int) -> int:
    """Seconds to wait after the `tries`-th failed order of a service: 30, 60, 120... capped at 5 minutes."""
    return min(30 * (2 ** (tries - 1)), 300)


def order_fingerprint(config: Dict[str, Union[str, bool, int, Dict[str, str]]]) -> str:
    """What an order was for: its names and every setting that changes the certificate."""
    return bytes_hash(repr((config["server_names"], certificate_fingerprint(config))).encode("utf-8"), algorithm="sha256")[:16]


def lineage_hash(service: str) -> str:
    """The certificate the tree of this run holds for `service`, empty without one."""
    certificate = DATA_PATH.joinpath("live", service, "fullchain.pem")
    return file_hash(certificate, algorithm="sha256")[:16] if certificate.is_file() else ""


def next_run_entries(services: Dict, ordered: List[str], chain: Dict[str, List]) -> Dict[str, List]:
    """`[fingerprint, orders made, not before, certificate issued and saved]` of every service the chain has to remember after this run's orders.

    `config["exists"]` of an ordered service is True (issued and saved), False (failed, or issued and not saved) or None (not started, the run had held its
    slot long enough).
    """
    entries = {}
    for service, config in services.items():
        if not config["activated"]:
            continue
        previous = chain.get(service)
        if service in ordered:
            tries = TRIES.get(service, 0)
            if config["exists"]:
                entries[service] = [order_fingerprint(config), tries + 1, 0, lineage_hash(service)]
            elif config["exists"] is None:
                entries[service] = [order_fingerprint(config), tries, 0, ""]
            else:
                entries[service] = [order_fingerprint(config), tries + 1, time() + retry_delay(tries + 1), ""]
        elif previous and (previous[3] or not config["exists"]):
            entries[service] = previous
    return entries


PSL_URL = "https://publicsuffix.org/list/public_suffix_list.dat"
PSL_STATIC_FILE = "public_suffix_list.dat"
psl_lines = None
psl_rules = None


def load_public_suffix_list(job):
    job_cache = job.get_cache(PSL_STATIC_FILE, with_info=True, with_data=True)
    if (
        isinstance(job_cache, dict)
        and job_cache.get("last_update")
        and job_cache["last_update"] > (datetime.now().astimezone() - timedelta(days=1)).timestamp()
    ):
        return job_cache["data"].decode("utf-8").splitlines()

    try:
        resp = get(PSL_URL, timeout=8)
        resp.raise_for_status()
        content = resp.text
        cached, err = job.cache_file(PSL_STATIC_FILE, content.encode("utf-8"))
        if not cached:
            LOGGER.error(f"Error while saving public suffix list to cache : {err}")
        return content.splitlines()
    except BaseException as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Error while downloading public suffix list: {e}")
        if isinstance(job_cache, dict):
            return job_cache.get("data", b"").decode("utf-8").splitlines()
        return []


def parse_psl(psl_lines):
    # Parse PSL lines into rules and exceptions sets
    rules = set()
    exceptions = set()
    for line in psl_lines:
        line = line.strip()
        if not line or line.startswith("//"):
            continue  # Ignore empty lines and comments
        if line.startswith("!"):
            exceptions.add(line[1:])  # Exception rule
            continue
        rules.add(line)  # Normal or wildcard rule
    return {"rules": rules, "exceptions": exceptions}


def is_domain_blacklisted(domain, psl):
    # Returns True if the domain is forbidden by PSL rules
    domain = domain.lower().strip(".")
    labels = domain.split(".")
    for i in range(len(labels)):
        candidate = ".".join(labels[i:])
        # Allow if candidate is an exception
        if candidate in psl["exceptions"]:
            return False
        # Block if candidate matches a PSL rule
        if candidate in psl["rules"]:
            if i == 0:
                return True  # Block exact match
            if i == 0 and domain.startswith("*."):
                return True  # Block wildcard for the rule itself
            if i == 0 or (i == 1 and labels[0] == "*"):
                return True  # Block *.domain.tld
            if len(labels[i:]) == len(labels):
                return True  # Block domain.tld
            # Allow subdomains
        # Block if candidate matches a PSL wildcard rule
        if f"*.{candidate}" in psl["rules"]:
            if i == 1 or (i == 2 and labels[0] == "*"):
                return True  # Block foo.bar and *.foo.bar
    return False


def check_psl_blacklist(domains: List[str], psl_rules: Dict, service_name: str) -> bool:
    """Check if any domains are blacklisted by PSL rules."""
    for domain in domains:
        if is_domain_blacklisted(domain, psl_rules):
            LOGGER.error(f"Domain {domain} is blacklisted by Public Suffix List, refusing certificate request for {service_name}.")
            return True
    return False


def build_service_config(service: str) -> Tuple[List[str], Dict[str, Union[str, bool, int, Dict[str, str]]]]:
    def env(key: str, default: Optional[str] = None) -> str:
        if IS_MULTISITE:
            return getenv(f"{service}_{key}", default)
        return getenv(key, default)

    authenticator = env("LETS_ENCRYPT_DNS_PROVIDER", "").lower()
    acme_server = env("LETS_ENCRYPT_SERVER", "letsencrypt").lower()
    zerossl_api_key = env("LETS_ENCRYPT_ZEROSSL_API_KEY", "").strip()
    zerossl_api_retry_val = env("LETS_ENCRYPT_ZEROSSL_API_RETRY", "3").strip()
    zerossl_api_retry_delay_val = env("LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY", "2").strip()
    zerossl_api_connect_timeout_val = env("LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT", "5").strip()
    zerossl_api_max_time_val = env("LETS_ENCRYPT_ZEROSSL_API_MAX_TIME", "20").strip()
    zerossl_api_key_hash = bytes_hash(zerossl_api_key.encode("utf-8"), algorithm="sha256") if zerossl_api_key else ""
    server_names_val = env("SERVER_NAME", "www.example.com").strip() if IS_MULTISITE else getenv("SERVER_NAME", "www.example.com").strip()
    email_val = env("EMAIL_LETS_ENCRYPT", "").strip()
    retries_val = env("LETS_ENCRYPT_MAX_RETRIES", "0")
    challenge_val = env("LETS_ENCRYPT_CHALLENGE", "http").lower()
    profile_val = env("LETS_ENCRYPT_PROFILE", "classic").lower()
    custom_profile = env("LETS_ENCRYPT_CUSTOM_PROFILE", "").lower()
    # not lowercased: the unit is case sensitive (m is a minute, M a month)
    dns_propagation_val = env("LETS_ENCRYPT_DNS_PROPAGATION", DNS_PROPAGATION_DEFAULT).strip()
    if dns_propagation_val.lower() == DNS_PROPAGATION_DEFAULT:
        dns_propagation_val = DNS_PROPAGATION_DEFAULT
    decode_base64 = env("LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64", "yes").lower() == "yes"
    wildcard = env("USE_LETS_ENCRYPT_WILDCARD", "no").lower() == "yes"
    activated = env("AUTO_LETS_ENCRYPT", "no").lower() == "yes" and env("LETS_ENCRYPT_PASSTHROUGH", "no").lower() == "no"
    staging = env("USE_LETS_ENCRYPT_STAGING", "no").lower() == "yes"

    if acme_server not in ACME_SERVER_TYPES:
        if activated:
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_SERVER '{acme_server}' is invalid. Defaulting to 'letsencrypt'.")
        acme_server = "letsencrypt"

    # User-friendly checks
    if activated and not server_names_val:
        LOGGER.warning(f"[Service: {service}] SERVER_NAME is empty. Please set a valid server name, skipping generation.")
        activated = False

    if email_val:
        if "@" not in email_val:
            if activated:
                LOGGER.warning(f"[Service: {service}] EMAIL_LETS_ENCRYPT is invalid. Ignoring the provided value and proceeding without a contact email.")
            email_val = ""
    elif activated:
        LOGGER.warning(f"[Service: {service}] EMAIL_LETS_ENCRYPT is not set. Proceeding without a contact email.")

    if acme_server == "zerossl" and not email_val and not zerossl_api_key and activated:
        LOGGER.warning(f"[Service: {service}] ZeroSSL requires EMAIL_LETS_ENCRYPT or LETS_ENCRYPT_ZEROSSL_API_KEY. Skipping generation.")
        activated = False

    if acme_server == "zerossl" and staging:
        if activated:
            LOGGER.warning(f"[Service: {service}] USE_LETS_ENCRYPT_STAGING is ignored when LETS_ENCRYPT_SERVER is set to 'zerossl'.")
        staging = False

    try:
        retries_int = int(retries_val)
        if retries_int < 0:
            if activated:
                LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_MAX_RETRIES is negative. Defaulting to 0.")
            retries_int = 0
    except Exception:
        if activated:
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_MAX_RETRIES is not a valid integer. Defaulting to 0.")
        retries_int = 0

    try:
        zerossl_api_retry_int = int(zerossl_api_retry_val)
        if zerossl_api_retry_int < 0:
            raise ValueError("negative")
    except Exception:
        if activated and acme_server == "zerossl":
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_ZEROSSL_API_RETRY must be >= 0. Defaulting to 3.")
        zerossl_api_retry_int = 3

    try:
        zerossl_api_retry_delay_int = parse_duration_int(zerossl_api_retry_delay_val, "s")
        if zerossl_api_retry_delay_int < 0:
            raise ValueError("negative")
    except Exception:
        if activated and acme_server == "zerossl":
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY must be >= 0. Defaulting to 2.")
        zerossl_api_retry_delay_int = 2

    try:
        zerossl_api_connect_timeout_int = parse_duration_int(zerossl_api_connect_timeout_val, "s")
        if zerossl_api_connect_timeout_int <= 0:
            raise ValueError("non-positive")
    except Exception:
        if activated and acme_server == "zerossl":
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT must be > 0. Defaulting to 5.")
        zerossl_api_connect_timeout_int = 5

    try:
        zerossl_api_max_time_int = parse_duration_int(zerossl_api_max_time_val, "s")
        if zerossl_api_max_time_int <= 0:
            raise ValueError("non-positive")
    except Exception:
        if activated and acme_server == "zerossl":
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_ZEROSSL_API_MAX_TIME must be > 0. Defaulting to 20.")
        zerossl_api_max_time_int = 20

    if activated and challenge_val not in CHALLENGE_TYPES:
        LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_CHALLENGE '{challenge_val}' is invalid. Must be one of {CHALLENGE_TYPES!r}, skipping generation.")
        activated = False

    if custom_profile:
        profile_val = custom_profile
    elif profile_val not in PROFILE_TYPES:
        if activated:
            LOGGER.warning(f"[Service: {service}] LETS_ENCRYPT_PROFILE '{profile_val}' is invalid. Must be one of {PROFILE_TYPES!r}. Defaulting to 'classic'.")
        profile_val = "classic"

    # Validate dns_propagation
    if dns_propagation_val != DNS_PROPAGATION_DEFAULT:
        try:
            dns_propagation_int = parse_duration_int(dns_propagation_val, "s")
            if dns_propagation_int <= 0:
                if activated:
                    LOGGER.warning(
                        f"[Service: {service}] LETS_ENCRYPT_DNS_PROPAGATION must be a positive duration or '{DNS_PROPAGATION_DEFAULT}'. Defaulting to '{DNS_PROPAGATION_DEFAULT}'."
                    )
                dns_propagation_val = DNS_PROPAGATION_DEFAULT
            else:
                dns_propagation_val = str(dns_propagation_int)
        except Exception:
            if activated:
                LOGGER.warning(
                    f"[Service: {service}] LETS_ENCRYPT_DNS_PROPAGATION is not a valid duration or '{DNS_PROPAGATION_DEFAULT}'. Defaulting to '{DNS_PROPAGATION_DEFAULT}'."
                )
            dns_propagation_val = DNS_PROPAGATION_DEFAULT

    provider = None
    credentials_refused = False
    dns_provider = ""  # operator-facing provider name (LETS_ENCRYPT_DNS_PROVIDER); "" for HTTP-01
    if challenge_val == "dns":
        if not authenticator:
            if activated:
                LOGGER.warning(f"[Service: {service}] DNS challenge selected but no DNS provider is configured, skipping generation.")
            activated = False
        elif not is_supported_provider(authenticator):
            if activated:
                LOGGER.warning(f"[Service: {service}] DNS provider '{authenticator}' is not supported by certbot-dns-multi (lego), skipping generation.")
            activated = False
        else:
            dns_provider = authenticator
            credential_key = f"{service}_LETS_ENCRYPT_DNS_CREDENTIAL_ITEM" if IS_MULTISITE else "LETS_ENCRYPT_DNS_CREDENTIAL_ITEM"
            provider = extract_provider(service, credential_key, authenticator, decode_base64, LOGGER)
            if not provider:
                credentials_refused = activated
                activated = False
    elif wildcard:
        LOGGER.debug(f"[Service: {service}] Wildcard domains are not supported for HTTP challenges, deactivating wildcard support.")
        wildcard = False

    server_names = server_names_val.split()

    unissuable = unissuable_names(server_names)
    issuable = [name for name in server_names if name not in unissuable]
    ip_problems = ip_requirement_problems(acme_server, challenge_val, profile_val)
    skipped_ips = split_ip_names(issuable)[1] if ip_problems else []
    if unissuable or skipped_ips:
        issuable = [name for name in issuable if name not in skipped_ips]
        if env("AUTO_LETS_ENCRYPT", "no").lower() == "yes":
            outcome = ", requesting one for the remaining server names." if issuable else ", skipping generation."
            ipv6_names = [name for name in unissuable if ":" in name]
            other_names = [name for name in unissuable if ":" not in name]
            if other_names:
                LOGGER.warning(f"[Service: {service}] No public CA issues certificates for {', '.join(other_names)}" + outcome)
            if ipv6_names:
                LOGGER.warning(f"[Service: {service}] Certificates for IPv6 addresses are not supported yet: {', '.join(ipv6_names)}" + outcome)
            for ip in skipped_ips:
                for problem in ip_problems:
                    LOGGER.warning(f"[Service: {service}] {ip} needs {problem}, skipping it.")
        server_names = issuable
        if not issuable:
            activated = False

    return server_names, {
        "server_names": "",
        "activated": activated,
        "acme_server": acme_server,
        "acme_server_url": get_expected_acme_directory(acme_server, staging),
        "zerossl_api_key": zerossl_api_key,
        "zerossl_api_key_hash": zerossl_api_key_hash,
        "zerossl_api_retry": zerossl_api_retry_int,
        "zerossl_api_retry_delay": zerossl_api_retry_delay_int,
        "zerossl_api_connect_timeout": zerossl_api_connect_timeout_int,
        "zerossl_api_max_time": zerossl_api_max_time_int,
        "email": email_val,
        "challenge": challenge_val,
        # certbot authenticator name persisted in renewal/*.conf: "multi" for DNS-01 via
        # certbot-dns-multi, "manual" for HTTP-01. The existing-cert parser strips the "dns-"
        # prefix, so a legacy "dns-cloudflare" cert reads back as "cloudflare" and mismatches
        # "multi" -> one-time re-issue migration onto certbot-dns-multi.
        "authenticator": "multi" if challenge_val == "dns" else "manual",
        "dns_provider": dns_provider,
        "dns_propagation": dns_propagation_val,
        "provider": provider,
        "credentials_refused": credentials_refused,
        "wildcard": wildcard,
        "staging": staging,
        "profile": profile_val,
        # LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES=yes (recommended default) blocks
        # certificate requests for domains on the Public Suffix List.
        "block_public_suffixes": env("LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES", "yes").lower() == "yes",
        "retries": retries_int,
        "exists": False,
        "force_renew": False,
        "expand_names": False,
    }


def extract_wildcard_groups(domains: List[str], service: str, rejected: Optional[Set[str]] = None) -> Dict[str, List[str]]:
    cleaned_labels: List[Tuple[List[str], bool]] = []

    for domain in domains:
        domain = domain.strip()
        cleaned = domain.removeprefix("*.").lower()
        if not cleaned:
            continue
        labels = [part for part in cleaned.split(".") if part]
        if labels:
            cleaned_labels.append((labels, domain.startswith("*.")))

    if not cleaned_labels:
        return {}

    # An explicit `*.base` is a scope the operator chose: it is its own group, and the names it
    # already covers are not grouped again (that is what used to collapse `*.a.example.com` +
    # `b.example.com` into a single `example.com` lineage). Keep letsencrypt.lua's
    # build_wildcard_groups in step: it publishes the identifiers of these lineages.
    explicit_bases = {".".join(labels) for labels, explicit in cleaned_labels if explicit}
    groups: Dict[str, Set[str]] = {base: {f"*.{base}", base} for base in explicit_bases}
    grouped: Dict[str, List[List[str]]] = defaultdict(list)
    for labels, explicit in cleaned_labels:
        if explicit or ".".join(labels) in explicit_bases or ".".join(labels[1:]) in explicit_bases:
            continue
        key = ".".join(labels[-2:]) if len(labels) >= 2 else ".".join(labels)
        grouped[key].append(labels)

    for labels_list in grouped.values():
        for base in _determine_wildcard_bases(labels_list, service, rejected):
            base = base.strip(".")
            if not base:
                continue
            groups.setdefault(base, set()).update({f"*.{base}", base})

    return {base: sorted(names, key=lambda value: (0 if value.startswith("*.") else 1, value)) for base, names in groups.items()}


def certificate_fingerprint(config: Dict[str, Union[str, bool, int, Dict[str, str]]]) -> Tuple:
    provider_hash = ""
    if config.get("challenge") == "dns" and config.get("provider"):
        provider_hash = bytes_hash(config["provider"].get_formatted_credentials(), algorithm="sha256")
    return (
        config.get("acme_server"),
        config.get("acme_server_url"),
        config.get("zerossl_api_key_hash"),
        config.get("challenge"),
        config.get("authenticator"),
        config.get("dns_provider"),
        config.get("staging"),
        config.get("profile"),
        config.get("email"),
        config.get("dns_propagation"),
        config.get("wildcard"),
        config.get("block_public_suffixes"),
        provider_hash,
    )


def build_service_entries(service: str, rejected: Optional[Set[str]] = None) -> Dict[str, Dict[str, Union[str, bool, int, Dict[str, str]]]]:
    server_names, base_config = build_service_config(service)
    if not server_names:
        return {}

    # Deduplicate server names to avoid sending duplicate domains to the ACME server
    unique_names = normalize_server_names(",".join(server_names))
    if len(unique_names) < len(server_names):
        LOGGER.debug(f"[Service: {service}] Removed {len(server_names) - len(unique_names)} duplicate server name(s).")

    entries: Dict[str, Dict[str, Union[str, bool, int, Dict[str, str]]]] = {}
    if base_config["wildcard"]:
        # A refused group is a failure of the run only for a service that asked for a certificate.
        wildcard_groups = extract_wildcard_groups(list(unique_names), service, rejected if base_config["activated"] else None)
        if not wildcard_groups and base_config["activated"]:
            LOGGER.warning(f"[Service: {service}] No valid wildcard groups found, skipping generation.")
        for base, names in wildcard_groups.items():
            config = base_config.copy()
            config["server_names"] = ",".join(names)
            entries[base] = config
        return entries

    config = base_config.copy()
    config["server_names"] = format_server_names(unique_names)
    entries[service] = config
    return entries


def load_services(server_names: str, rejected: Optional[Set[str]] = None) -> Dict[str, Dict[str, Union[str, bool, int, Dict[str, str]]]]:
    """Return the certificate lineages to handle, keyed by lineage name, for the SERVER_NAME setting."""
    services: Dict[str, Dict[str, Union[str, bool, int, Dict[str, str]]]] = {}
    entries: List[Tuple[str, Dict[str, Union[str, bool, int, Dict[str, str]]]]] = []
    # Single-site: the other SERVER_NAME entries are aliases of the first, which names the lineage.
    for service in server_names.split() if IS_MULTISITE else server_names.split()[:1]:
        if service.strip():
            entries.extend(build_service_entries(service, rejected).items())

    # A shared lineage follows its best service whatever the SERVER_NAME order: a usable one, then one whose DNS credentials are refused (it keeps the
    # certificate), then a disabled one. The sort is stable: between equals the first still wins.
    for cert_name, config in sorted(entries, key=lambda entry: (not entry[1]["activated"], not entry[1].get("credentials_refused"))):
        if cert_name in services:
            if certificate_fingerprint(services[cert_name]) == certificate_fingerprint(config):
                merged = normalize_server_names(services[cert_name]["server_names"]) | normalize_server_names(config["server_names"])
                services[cert_name]["server_names"] = format_server_names(merged)
                continue
            LOGGER.warning(f"[Service: {cert_name}] Certificate configuration conflict detected, keeping one of them (a usable one first).")
            continue
        services[cert_name] = config
    return services


def _determine_wildcard_bases(labels_list: List[List[str]], service: str, rejected: Optional[Set[str]] = None) -> Set[str]:
    if not labels_list:
        return set()

    if len(labels_list) == 1:
        labels = labels_list[0]
        if len(labels) > 2:
            return {".".join(labels[1:])}
        return {".".join(labels)}

    min_len = min(len(labels) for labels in labels_list)
    common_suffix: List[str] = []

    for idx in range(1, min_len + 1):
        label = labels_list[0][-idx]
        if all(labels[-idx] == label for labels in labels_list):
            common_suffix.insert(0, label)
        else:
            break

    if len(common_suffix) >= 2 and len(common_suffix) >= (min_len - 1):
        base = ".".join(common_suffix)
        # A wildcard matches exactly one label, so *.base plus base cover names of at most
        # len(common_suffix) + 1 labels. Anything deeper would be dropped from the certificate
        # while still being served, so refuse the whole group instead of issuing one that omits it.
        uncovered = sorted(".".join(labels) for labels in labels_list if len(labels) > len(common_suffix) + 1)
        if uncovered:
            covered = sorted(".".join(labels) for labels in labels_list if len(labels) <= len(common_suffix) + 1)
            LOGGER.error(
                f"[Service: {service}] Wildcard group *.{base} cannot cover {', '.join(uncovered)} alongside "
                f"{', '.join(covered)} "
                "(a wildcard matches a single label); skipping this group, nothing is issued for any of those "
                "names until they are split into separate services."
            )
            # Dev threads a `rejected_services` set from here into its `misconfigured_services` report. 1.7 has no `misconfigured`
            # flag, so the refused group goes to the caller's `rejected` set, which the main flow folds into the failure bit.
            if rejected is not None:
                rejected.add(f"*.{base}")
            return set()
        return {base}

    bases: Set[str] = set()
    for labels in labels_list:
        if len(labels) > 2:
            bases.add(".".join(labels[1:]))
        else:
            bases.add(".".join(labels))

    return bases


def certbot_delete(service: str, cmd_env: Dict[str, str] = None) -> int:
    # * Building the certbot command
    command = [
        CERTBOT_BIN,
        "delete",
        "-n",
        "--cert-name",
        service,
        "--config-dir",
        DATA_PATH.as_posix(),
        "--work-dir",
        WORK_DIR,
        "--logs-dir",
        LOGS_DIR,
        *certbot_log_backup_flags(cmd_env),
    ]

    if LOG_LEVEL == "DEBUG":
        command.append("-v")

    if not cmd_env:
        cmd_env = {}

    process = Popen(command, stdin=DEVNULL, stderr=PIPE, universal_newlines=True, env=cmd_env)

    if not stream_certbot(process, LOGGER_CERTBOT, CERTBOT_TIMEOUT):
        LOGGER.error(f"certbot delete for {service} timed out after {CERTBOT_TIMEOUT}s, killing process.")
        return 2

    return process.returncode


def certbot_new(
    service: str,
    config: Dict[str, Union[str, bool, int, Dict[str, str]]],
    cmd_env: Dict[str, str],
    paths: CertbotPaths,
) -> int:
    certbot_entrypoint = resolve_certbot_entrypoint(
        str(config.get("acme_server") or "letsencrypt"),
        CERTBOT_BIN,
        ZEROSSL_BOT_SCRIPT,
        LOGGER,
        cmd_env=cmd_env,
        fallback_to_certbot=False,
    )
    if not certbot_entrypoint:
        return 2

    # * Building the certbot command
    command = certbot_entrypoint + [
        "certonly",
        "-n",
        "--cert-name",
        service,
        *certbot_name_args(str(config["server_names"])),
        "--preferred-profile",
        config["profile"],
        "--agree-tos",
        "--config-dir",
        paths.config_dir.as_posix(),
        "--work-dir",
        paths.work_dir.as_posix(),
        "--logs-dir",
        paths.logs_dir.as_posix(),
        *certbot_log_backup_flags(cmd_env),
        "--break-my-certs",
        "--expand",
    ]

    if config.get("email"):
        command.extend(["--email", config["email"]])
    else:
        command.append("--register-unsafely-without-email")

    # Always scope account lookup to the target ACME server's URL.
    # Without this, an LE account id can be passed as `--account` to a ZeroSSL
    # certbot certonly invocation (and vice versa) — certbot then constructs the
    # account directory from its own --server path and fails with AccountNotFound.
    acme_server_url = str(config.get("acme_server_url") or "")
    account_id = ""

    if config.get("acme_server") == "letsencrypt":
        account_id = select_account_id(
            paths.config_dir.joinpath("accounts"),
            bool(config["staging"]),
            str(config.get("email") or ""),
            server_url=acme_server_url,
        )
        if account_id:
            command.extend(["--account", account_id])
    else:
        cmd_env["LETS_ENCRYPT_ZEROSSL_API_RETRY"] = str(3 if config.get("zerossl_api_retry") in (None, "") else config["zerossl_api_retry"])
        cmd_env["LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY"] = str(2 if config.get("zerossl_api_retry_delay") in (None, "") else config["zerossl_api_retry_delay"])
        cmd_env["LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT"] = str(config.get("zerossl_api_connect_timeout") or 5)
        cmd_env["LETS_ENCRYPT_ZEROSSL_API_MAX_TIME"] = str(config.get("zerossl_api_max_time") or 20)

        # Backward compatible env names consumed by zerossl-bot.
        cmd_env["ZEROSSL_API_RETRY"] = cmd_env["LETS_ENCRYPT_ZEROSSL_API_RETRY"]
        cmd_env["ZEROSSL_API_RETRY_DELAY"] = cmd_env["LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY"]
        cmd_env["ZEROSSL_API_CONNECT_TIMEOUT"] = cmd_env["LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT"]
        cmd_env["ZEROSSL_API_MAX_TIME"] = cmd_env["LETS_ENCRYPT_ZEROSSL_API_MAX_TIME"]

        zerossl_api_key = str(config.get("zerossl_api_key") or "")
        if zerossl_api_key:
            cmd_env["LETS_ENCRYPT_ZEROSSL_API_KEY"] = zerossl_api_key

        account_id = select_account_id(
            paths.config_dir.joinpath("accounts"),
            bool(config["staging"]),
            str(config.get("email") or ""),
            server_url=acme_server_url,
        )
        if account_id:
            command.extend(["--account", account_id])

    if LOG_LEVEL == "DEBUG":
        command.append("-v")

    if config["challenge"] == "dns":
        # * Adding DNS challenge hooks
        command.append("--preferred-challenges=dns")

        # * Adding the propagation time to the command (certbot-dns-multi honors --dns-multi-propagation-seconds)
        if config["dns_propagation"] != DNS_PROPAGATION_DEFAULT:
            command.extend(["--dns-multi-propagation-seconds", str(config["dns_propagation"])])

        provider = config["provider"]

        # * Caching any provider sidecar files (e.g. the google service-account JSON pointed at
        # * by GCE_SERVICE_ACCOUNT_FILE). extract_provider already finalized the env path to
        # * CACHE_PATH/<basename>, so the credentials body below stays stable across runs.
        for sidecar_name, (sidecar_content, _sidecar_env_key) in provider.sidecars.items():
            sidecar_path = CACHE_PATH.joinpath(sidecar_name)
            if not sidecar_path.is_file() or config["force_renew"]:
                JOB.cache_file(sidecar_name, sidecar_content)
            sidecar_path.chmod(0o600)

        # * Caching the credentials file if not already done
        credentials = provider.get_formatted_credentials()
        credentials_file = f"credentials_{bytes_hash(credentials, algorithm='sha256')[:12]}.{provider.get_file_type()}"
        credentials_path = CACHE_PATH.joinpath(credentials_file)
        if not credentials_path.is_file() or config["force_renew"]:
            JOB.cache_file(credentials_file, credentials)
        credentials_path.chmod(0o600)  # Set permissions to read/write for owner only

        # * Adding the credentials to the command — one dns-multi authenticator for every provider
        command.extend(["-a", "dns-multi", "--dns-multi-credentials", credentials_path.as_posix()])
    else:
        # * Adding HTTP challenge hooks
        command.extend(
            [
                "--manual",
                "--preferred-challenges=http",
                "--manual-auth-hook",
                hook_command("certbot-auth.py"),
                "--manual-cleanup-hook",
                hook_command("certbot-cleanup.py"),
            ]
        )

    if config["staging"]:
        command.append("--staging")

    warn_profile_name_limit(service, config)
    process = Popen(command, stdin=DEVNULL, stderr=PIPE, universal_newlines=True, env=cmd_env)

    # Watch certbot output for a stale-account JWS rejection. When the ACME server
    # has pruned the account we hold on disk (common on LE staging), it answers
    # `Unable to validate JWS :: Account "<url>" not found`. certbot does NOT
    # re-register when `--account` is pinned, so every retry would reuse the dead
    # account and fail identically. Detect it, then drop the stale account dir so
    # the next attempt (select_account_id → None) registers a fresh account.
    stale_account = Event()

    def watch_stale_account(line: str) -> None:
        if is_stale_account_line(line):
            stale_account.set()

    if not stream_certbot(process, LOGGER_CERTBOT, CERTBOT_TIMEOUT, watch_stale_account):
        LOGGER.error(f"certbot for {service} timed out after {CERTBOT_TIMEOUT}s, killing process.")
        return 2

    if stale_account.is_set() and account_id:
        # Purge the canonical store, not paths.config_dir: in concurrent mode config_dir is a
        # throwaway scratch (merged only on success), so purging it leaves DATA_PATH untouched
        # and the stale account is restored next run. Non-concurrent: config_dir == DATA_PATH.
        if purge_stale_account(DATA_PATH, account_id, LOGGER):
            STALE_ACCOUNT_PURGED.set()
            PURGED_ACCOUNTS.add(account_id)

    return process.returncode


def generate_certificate(
    service: str, config: Dict[str, Union[str, bool, int, Dict[str, str]]], cmd_env: Dict[str, str], concurrent_requests: Optional[bool] = None
) -> Optional[bool]:
    """True when issued, False when not, None when the run had held its slot too long to start this order."""
    yielding = YIELD_AT is not None
    if yielding:
        if ORDER_STARTED.is_set() and monotonic() >= YIELD_AT:
            return None
        ORDER_STARTED.set()

    LOGGER.info(
        f"Asking{' wildcard' if config['wildcard'] else ''} certificates for domain(s) : {config['server_names']} (email = {config['email'] or 'not provided'}){' using staging' if config['staging'] else ''} with {config['challenge']} challenge, using {config['profile']!r} profile on {config['acme_server']}..."
    )
    debug_config = config.copy()
    if LOG_LEVEL != "TRACE" and debug_config.get("zerossl_api_key"):
        debug_config["zerossl_api_key"] = "***"
    LOGGER.debug(f"Service configuration: {debug_config}")

    if concurrent_requests is None:
        concurrent_requests = getenv("LETS_ENCRYPT_CONCURRENT_REQUESTS", "no").lower() == "yes"
    # A forced renewal orders into a scratch dir like a concurrent run does: the current lineage is
    # replaced only once the order succeeded, instead of being deleted first and lost to a failed order.
    paths, temp_root = prepare_certbot_paths(service, concurrent_requests or config["force_renew"], CACHE_PATH, DATA_PATH, WORK_DIR, LOGS_DIR)
    success = False

    try:
        # A yielding run makes one order and leaves the wait and the next try to a later run; `TRIES` numbers them over the chain.
        first = TRIES.get(service, 0) + 1 if yielding else 1
        for attempts in range(first, (first if yielding else config["retries"] + 1) + 1):
            if attempts > 1:
                LOGGER.warning(f"Certificate generation failed, retrying... (attempt {attempts}/{config['retries'] + 1})")
                if not yielding:
                    # Wait before retrying (exponential backoff: 30s, 60s, 120s...)
                    wait_time = retry_delay(attempts - 1)
                    LOGGER.info(f"Waiting {wait_time} seconds before retry...")
                    sleep(wait_time)

            with RUNNING_LOCK:
                global RUNNING_CERTBOT
                RUNNING_CERTBOT += 1
            try:
                ret = certbot_new(service, config, cmd_env.copy(), paths)
            finally:
                with RUNNING_LOCK:
                    RUNNING_CERTBOT -= 1

            if ret == 0:
                success = True
                break
    finally:
        published = finalize_certbot_run(
            paths, temp_root, success, MERGE_LOCK, DATA_PATH, WORK_DIR, LOGS_DIR, LOGGER, replaced_lineage=service if config["force_renew"] else None
        )

    if success and published:
        LOGGER.info(f"Certificate(s) for {service} generated successfully.")
        return True
    if success:
        LOGGER.error(f"Certificate(s) for {service} were ordered but could not be published, the previous ones are kept.")
        return False

    if yielding and first <= config["retries"]:
        LOGGER.error(f"Failed to generate certificate(s) for {service} (attempt {first}/{config['retries'] + 1}), a later run tries again.")
    else:
        LOGGER.error(f"Failed to generate certificate(s) for {service} after {config['retries'] + 1} attempts.")
    return False


def persist_issued_certificate(service: str) -> bool:
    """Write the Let's Encrypt tree back to the DB cache as soon as a certificate exists on disk.

    The single ``cache_dir`` at the very end of this job used to be the only persist, and
    everything between issuance and it -- the remaining services, the credential cleanup, the
    ZeroSSL hash bookkeeping -- is time during which the freshly issued material exists ONLY on
    the worker's local disk. Delivery is at-least-once (``src/worker/app.py``), so a worker killed
    in that window is redelivered, and ``Job.restore_cache`` rmtrees DATA_PATH and re-extracts the
    *pre-issuance* blob. Certbot then sees no lineage and orders the same SAN set again, spending
    one of Let's Encrypt's five duplicate certificates per week -- a limit that locks the domain
    out for a week once hit, and one this job can burn through in five kills.

    Persisting per service bounds the loss to the one certificate in flight. Same guards as the
    final persist, for the same reason: never overwrite a good DB row with a disk state that a
    failed restore left empty or inconsistent.

    False when it was not saved: the next run would restore a tree without this certificate.
    """
    if not JOB.restore_ok:
        LOGGER.error(f"[Service: {service}] Not persisting the issued certificate: the initial cache restore failed, so disk state is not trustworthy.")
        return False

    consistent, reason = letsencrypt_cache_consistent(DATA_PATH)
    if not consistent:
        LOGGER.error(f"[Service: {service}] Not persisting the issued certificate: Let's Encrypt state is inconsistent ({reason}).")
        return False

    with le_cache_write_lock():
        cached, err = JOB.cache_dir(DATA_PATH)

    if not cached:
        LOGGER.error(f"[Service: {service}] Failed to persist the issued certificate to the db cache: {err}")
    else:
        LOGGER.info(f"[Service: {service}] Persisted the issued certificate to the db cache")
    return bool(cached)


try:
    # ? Load services configuration
    server_names = getenv("SERVER_NAME", "www.example.com").strip()

    if not server_names:
        LOGGER.warning("No services found, exiting...")
        sys_exit(0)

    rejected_groups: Set[str] = set()
    services = load_services(server_names, rejected_groups)

    if not any(service["activated"] for service in services.values()):
        if rejected_groups:
            # Nothing is left to issue, but a refused wildcard group is a failed run, not a run with nothing to do.
            sys_exit(2)
        LOGGER.info("No services uses Let's Encrypt, skipping generation of new certificates...")
        sys_exit(0)

    warn_strict_sni_for_ips(services)
    prepare_logs_dir(LOGS_DIR, LOGGER)

    JOB = Job(LOGGER, __file__.replace("new", "renew"))

    if defer_until_configuration_is_delivered(JOB.db):
        sys_exit(0)

    # ? Fetch existing certificates
    cmd_env = build_certbot_env(JOB, DEPS_PATH)

    chain_state = job_requeue_state()
    chain: Dict[str, List] = chain_state.get("services", {})
    PURGED_ACCOUNTS.update(chain_state.get("purged", []))
    for account_id in PURGED_ACCOUNTS:
        purge_stale_account(DATA_PATH, account_id, LOGGER)

    # Register an account for any CA whose renewal confs are orphaned and that has none left, so
    # the repoint inside sanitize_and_persist always has somewhere to point. Without it a purged
    # last account is terminal: issuance only registers as a side effect of `certbot certonly`,
    # which never runs while every certificate already exists.
    ensure_accounts_for_orphans(DATA_PATH, cmd_env.copy(), CERTBOT_BIN, LOG_LEVEL, WORK_DIR, LOGS_DIR, LOGGER)

    # Quarantine any renewal conf whose lineage name disagrees with its filename (or that has no
    # cert material) BEFORE calling certbot: a single broken conf makes `certbot certificates`
    # exit non-zero, which would otherwise force_renew every service and never persist the fix.
    sanitized_lineages = sanitize_and_persist(JOB, DATA_PATH, LOGGER)

    proc = run(
        [
            CERTBOT_BIN,
            "certificates",
            "-n",
            "--config-dir",
            DATA_PATH.as_posix(),
            "--work-dir",
            WORK_DIR,
            "--logs-dir",
            LOGS_DIR,
            *certbot_log_backup_flags(cmd_env),
        ],
        stdin=DEVNULL,
        stdout=PIPE,
        stderr=STDOUT,
        text=True,
        env=cmd_env,
        check=False,
    )
    stdout = proc.stdout
    existing_certificates = {}

    LOGGER_CERTBOT.debug(f"Certbot output:\n{stdout}")

    # ? Check if the command was successful
    listing_ok = proc.returncode == 0
    if not listing_ok:
        # Failing to list is a diagnostic failure, not proof the certificates are gone. Renewing
        # every service on that basis burns the ACME rate limits and repeats on every start, so
        # trust the lineages on disk instead and only issue for services that have none.
        LOGGER.error(f"Failed to fetch existing certificates, falling back to the certificates found on disk: \n{stdout}")
        for service in services:
            if DATA_PATH.joinpath("live", service, "fullchain.pem").is_file():
                existing_certificates[service] = {"active": False, "unparsed": True}
    else:
        # ? Parse existing certificates
        for certificate_block in stdout.split("Certificate Name: ")[1:]:
            certificate_lines = certificate_block.splitlines()
            if not certificate_lines:
                continue

            service = certificate_lines[0].split()[0].strip()
            domains = parse_certbot_domains(certificate_block)

            # Seed every key the comparison loop below reads unconditionally. They are only filled
            # in from the renewal conf, and a certificate certbot lists whose conf is missing would
            # otherwise raise KeyError there and end the job for every other service too.
            existing_certificates[service] = {
                "active": False,
                "server_names": domains,
                "server_names_set": normalize_server_names(domains),
                "challenge": "",
                "authenticator": "",
                "credentials_hash": "",
                "staging": False,
                "profile": "",
                "acme_server_url": "",
            }

            renewal_file = DATA_PATH.joinpath("renewal", f"{service}.conf")
            renewal_content = ""
            if renewal_file.is_file():
                # An unreadable or non-UTF-8 conf leaves the seeded defaults in place rather than
                # ending the job here, which would take every other service down with it.
                try:
                    renewal_content = renewal_file.read_text()
                except OSError as e:
                    LOGGER.error(f"Could not read the renewal conf for {service}, treating it as unknown: {e}")
                except UnicodeDecodeError:
                    LOGGER.error(f"The renewal conf for {service} is not valid UTF-8, treating it as unknown.")

            if renewal_content:
                match_profile = search(r"^preferred_profile\s*=\s*(\S+)$", renewal_content, MULTILINE)
                profile = match_profile.group(1) if match_profile else ""

                match_challenge = search(r"^pref_challs\s*=\s*(\S+)$", renewal_content, MULTILINE)
                challenge = match_challenge.group(1).split(",")[0].replace("-01", "") if match_challenge else ""

                match_authenticator = search(r"^authenticator\s*=\s*(\S+)$", renewal_content, MULTILINE)
                authenticator = match_authenticator.group(1).replace("dns-", "") if match_authenticator else ""

                match_credentials = search(rf"^dns_{authenticator}_credentials\s*=\s*(\S+)$", renewal_content, MULTILINE)
                credentials_hash = ""
                if match_credentials and match_credentials.group(1):
                    credentials_path = Path(match_credentials.group(1))
                    if credentials_path.is_file():
                        credentials_hash = file_hash(credentials_path, algorithm="sha256")

                match_server = search(r"^server\s*=\s*(\S+)$", renewal_content, MULTILINE)
                server = match_server.group(1) if match_server else ""

                existing_certificates[service].update(
                    {
                        "challenge": challenge,
                        "authenticator": authenticator,
                        "credentials_hash": credentials_hash,
                        "staging": "acme-staging" in server,
                        "profile": profile,
                        "acme_server_url": normalize_server_url(server),
                    }
                )

        LOGGER_CERTBOT.debug(f"Existing certificates: {existing_certificates}")

    zerossl_api_key_hashes = load_zerossl_api_key_hashes()
    LOGGER_CERTBOT.debug(f"Stored ZeroSSL API key hashes: {list(zerossl_api_key_hashes.keys())}")

    # ? Check if the services' certificates already exist
    for server_name, config in services.items():
        # The service still wants a certificate: keep the one it has out of LETS_ENCRYPT_CLEAR_OLD_CERTS.
        if config.get("credentials_refused") and server_name in existing_certificates:
            existing_certificates[server_name]["active"] = True

        if config["force_renew"] or not config["activated"] or server_name not in existing_certificates:
            continue

        existing_cert = existing_certificates[server_name]
        existing_cert["active"] = True

        if existing_cert.get("unparsed"):
            # Nothing to compare the live certificate against, so leave it alone; certbot-renew
            # still picks it up on its daily run once it is close enough to expiry.
            continue

        if config["block_public_suffixes"]:
            if psl_lines is None:
                psl_lines = load_public_suffix_list(JOB)
            if psl_rules is None:
                psl_rules = parse_psl(psl_lines)

            if check_psl_blacklist(list(normalize_server_names(config["server_names"])), psl_rules, server_name):
                config["activated"] = False
                continue

        config_server_names = normalize_server_names(config["server_names"])
        existing_server_names = existing_cert["server_names_set"]
        wildcard_valid = config["wildcard"] and config["challenge"] == "dns"

        if not wildcard_valid:
            config_server_names = filter_wildcard_names(config_server_names)
            existing_server_names = filter_wildcard_names(existing_server_names)

        expand_names = names_only_added(config_server_names, cast(Set[str], existing_server_names))
        if config_server_names != existing_server_names and not expand_names:
            LOGGER.warning(f"[Service: {server_name}] Server names do not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif config["challenge"] != existing_cert["challenge"]:
            LOGGER.warning(f"[Service: {server_name}] Challenge type does not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif config["authenticator"] != existing_cert["authenticator"]:
            if config["challenge"] == "dns" and existing_cert["authenticator"] not in ("multi", "manual"):
                LOGGER.warning(
                    f"[Service: {server_name}] Migrating from legacy certbot-dns-{existing_cert['authenticator']} to certbot-dns-multi, re-issuing certificate."
                )
            else:
                LOGGER.warning(f"[Service: {server_name}] DNS provider does not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif config["staging"] != existing_cert["staging"]:
            LOGGER.warning(f"[Service: {server_name}] Staging environment does not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif config["profile"] != existing_cert["profile"]:
            LOGGER.warning(f"[Service: {server_name}] Profile does not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif normalize_server_url(str(config.get("acme_server_url") or "")) != normalize_server_url(str(existing_cert.get("acme_server_url") or "")):
            LOGGER.warning(f"[Service: {server_name}] ACME server does not match existing certificate, forcing renewal.")
            config["force_renew"] = True
        elif config.get("acme_server") == "zerossl":
            configured_api_key_hash = str(config.get("zerossl_api_key_hash") or "")
            previous_api_key_hash = str(zerossl_api_key_hashes.get(server_name, ""))
            if server_name in zerossl_api_key_hashes and configured_api_key_hash != previous_api_key_hash:
                LOGGER.warning(f"[Service: {server_name}] ZeroSSL API key changed, forcing renewal.")
                config["force_renew"] = True

        if config["challenge"] == "dns" and bytes_hash(config["provider"].get_formatted_credentials(), algorithm="sha256") != existing_cert["credentials_hash"]:
            LOGGER.warning(f"[Service: {server_name}] DNS credentials have changed, forcing renewal.")
            config["force_renew"] = True

        if expand_names and not config["force_renew"]:
            LOGGER.warning(
                f"[Service: {server_name}] Expanding the existing certificate with the added names; the current certificate stays if issuance fails."
            )
            config["expand_names"] = True

    # ? generate new certificates and renew existing ones if needed
    concurrent_requests = getenv("LETS_ENCRYPT_CONCURRENT_REQUESTS", "no").lower() == "yes"
    pending_services: List[Tuple[str, Dict[str, Union[str, bool, int, Dict[str, str]]]]] = []

    for service, config in services.items():
        fingerprint, tries, not_before, issued = chain.get(service) or ("", 0, 0, "")
        same_order = bool(fingerprint) and fingerprint == order_fingerprint(config)
        # An earlier run of this chain issued and saved it, and the restored tree holds that very certificate.
        delivered = same_order and bool(issued) and issued == lineage_hash(service)
        # An order of this chain the restored tree does not answer. A listing that failed compared nothing: a certificate on disk is then no proof.
        if same_order and not delivered and existing_certificates.get(service, {}).get("unparsed"):
            config["force_renew"] = True
        if existing_certificates.get(service, {}).get("active") and not config["force_renew"] and not config["expand_names"]:
            LOGGER.info(f"Certificate(s) for {service} already exist, skipping generation.")
            config["exists"] = True
            continue
        if not config["activated"]:
            continue
        # Never a second order for what this chain already delivered, whatever the comparison above says of it.
        if delivered:
            LOGGER.info(f"Certificate(s) for {service} were issued by an earlier run of this job, skipping generation.")
            config["exists"] = True
            continue
        if issued and not same_order:
            tries = 0
        # Out of tries, or not due yet.
        if tries > config["retries"] or not_before > time():
            continue
        TRIES[service] = tries
        pending_services.append((service, config))

    YIELD_AT = monotonic() + YIELD_AFTER_SECONDS if can_requeue() else None
    if YIELD_AT is not None:
        # Services never ordered go before retries.
        pending_services.sort(key=lambda item: TRIES.get(item[0], 0))

    if pending_services:
        issued_any = failed_any = False
        # A forced renewal orders from a scratch directory that a failed order drops: with its retries in later runs, an account it registered there would be
        # registered again by each of them.
        if concurrent_requests or (YIELD_AT is not None and any(config.get("force_renew") and config.get("retries") for _, config in pending_services)):
            required_accounts: Set[Tuple[bool, str]] = set()
            required_zerossl_accounts: Set[Tuple[bool, str]] = set()
            for _, config in pending_services:
                if config.get("acme_server") == "letsencrypt":
                    required_accounts.add((bool(config.get("staging")), str(config.get("email") or "")))
                else:
                    required_zerossl_accounts.add((bool(config.get("staging")), str(config.get("email") or "")))
            registration_failed = False
            if required_accounts:
                registration_failed = not ensure_accounts(required_accounts, cmd_env.copy(), CERTBOT_BIN, LOG_LEVEL, DATA_PATH, WORK_DIR, LOGS_DIR, LOGGER)
            if required_zerossl_accounts:
                zerossl_env = cmd_env.copy()
                zerossl_env["CERTBOT_BIN"] = CERTBOT_BIN
                # Collect ZeroSSL-specific env vars from any pending ZeroSSL service config
                for _, config in pending_services:
                    if config.get("acme_server") != "letsencrypt":
                        zerossl_api_key = str(config.get("zerossl_api_key") or "")
                        if zerossl_api_key:
                            zerossl_env["LETS_ENCRYPT_ZEROSSL_API_KEY"] = zerossl_api_key
                        zerossl_env["LETS_ENCRYPT_ZEROSSL_API_RETRY"] = str(3 if config.get("zerossl_api_retry") in (None, "") else config["zerossl_api_retry"])
                        zerossl_env["LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY"] = str(
                            2 if config.get("zerossl_api_retry_delay") in (None, "") else config["zerossl_api_retry_delay"]
                        )
                        zerossl_env["LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT"] = str(config.get("zerossl_api_connect_timeout") or 5)
                        zerossl_env["LETS_ENCRYPT_ZEROSSL_API_MAX_TIME"] = str(config.get("zerossl_api_max_time") or 20)
                        break
                if not ensure_zerossl_accounts(
                    required_zerossl_accounts, zerossl_env, ZEROSSL_BOT_SCRIPT.as_posix(), LOG_LEVEL, DATA_PATH, WORK_DIR, LOGS_DIR, LOGGER
                ):
                    registration_failed = True
            if registration_failed:
                # Parallel orders would each register their own account, multiplying new accounts at the CA.
                LOGGER.warning("Account registration failed, falling back to sequential certificate orders for this run to avoid creating several new accounts")
                concurrent_requests = False
        start_progress_monitor()
        try:
            if concurrent_requests and len(pending_services) > 1:
                max_workers = max(1, min(len(pending_services), effective_cpu_count()))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {executor.submit(generate_certificate, service, config, cmd_env.copy()): service for service, config in pending_services}
                    for future in as_completed(futures):
                        service = futures[future]
                        config = services[service]
                        try:
                            success = future.result()
                        except BaseException as e:
                            LOGGER.error(f"Unexpected error while generating certificate(s) for {service}: {e}")
                            success = False
                        config["exists"] = success
                        if success:
                            status = 1 if status == 0 else status
                            issued_any = True
                            # Persist now, not at the end of the job: a redelivery restores the
                            # DB blob over DATA_PATH, so anything not yet in the DB is re-ordered.
                            if not persist_issued_certificate(service):
                                # Not saved, so not done: it counts as a try, and the run as failed.
                                config["exists"] = False
                                failed_any = True
                        elif success is not None:
                            failed_any = True
            else:
                for service, config in pending_services:
                    # Same containment as the concurrent branch above: one service raising must not
                    # end the run for the ones after it, nor skip the cleanup and persist below.
                    try:
                        config["exists"] = generate_certificate(service, config, cmd_env, concurrent_requests)
                    except BaseException as e:
                        LOGGER.error(f"Unexpected error while generating certificate(s) for {service}: {e}")
                        config["exists"] = False
                    if config["exists"]:
                        status = 1 if status == 0 else status
                        issued_any = True
                        if not persist_issued_certificate(service):
                            config["exists"] = False
                            failed_any = True
                    elif config["exists"] is not None:
                        failed_any = True
        finally:
            stop_progress_monitor()
        # Issuance and failure are tracked apart: a service that failed does not hide one that was issued and persisted (exit 2 requests no cache round, so that
        # certificate would never reach the instances). Both: 3, a failure that changed material (recorded failed, still published). Only failures: 2.
        if failed_any:
            status = 3 if issued_any else 2

    if rejected_groups:
        # The refusal was logged where it was decided. Adding the bit keeps an issued certificate published (1 | 2 = 3).
        status |= 2

    if YIELD_AT is not None:
        entries = next_run_entries(services, [service for service, _ in pending_services], chain)
        unsettled = {service: entry for service, entry in entries.items() if not services[service]["exists"]}
        waiting = [entry for service, entry in unsettled.items() if entry[1] <= services[service]["retries"]]
        given_up = [service for service, entry in unsettled.items() if entry[1] > services[service]["retries"]]
        issued = status in (1, 3)
        if waiting:
            delay = max(1, ceil(min(entry[2] for entry in waiting) - time()))
            reason = f"{len(waiting)} certificate order(s) left"
            if given_up:
                reason += f", no attempt left for {', '.join(given_up[:5])}{' ...' if len(given_up) > 5 else ''}"
            request_requeue(delay, reason, LOGGER, state={"services": entries, "purged": sorted(PURGED_ACCOUNTS)}, progress=True)
            note_deferral(f"{reason}; next run in {delay}s")
            # The failures are reported once, by the run that ends the chain. What this run issued is published now.
            status = 1 if issued else 0
        elif given_up:
            status = 3 if issued else 2

    # A purge during the loop above strands every renewal conf naming that account, and the persist
    # at the end refuses an inconsistent tree, so leaving the repair to the next run would never let
    # the purge reach the DB row: the dead account would come back with every restore.
    if STALE_ACCOUNT_PURGED.is_set():
        ensure_accounts_for_orphans(DATA_PATH, cmd_env.copy(), CERTBOT_BIN, LOG_LEVEL, WORK_DIR, LOGS_DIR, LOGGER)
        sanitized_lineages = sorted(set(sanitized_lineages) | set(sanitize_and_persist(JOB, DATA_PATH, LOGGER)))

    if CACHE_PATH.is_dir():
        # * Clearing all no longer needed certificates
        if not listing_ok:
            LOGGER.warning("Skipping the cleanup of old certificates: the certificate listing failed, so nothing can be declared unused.")
        elif getenv("LETS_ENCRYPT_CLEAR_OLD_CERTS", "no") == "yes":
            for service, data in existing_certificates.items():
                if not data["active"]:
                    LOGGER.warning(f"Certificate for {service} does not exist anymore, removing...")

                    ret = certbot_delete(service, cmd_env)

                    if ret != 0:
                        # certbot delete fails on exactly the broken confs this cleanup exists to
                        # remove, so fall back to purging the lineage directly (conf + live/archive).
                        removed = purge_lineage(DATA_PATH, DATA_PATH.joinpath("renewal", f"{service}.conf"), quarantine_root=None, logger=LOGGER)
                        if removed:
                            LOGGER.info(f"certbot delete failed for {service}; purged {len(removed)} path(s) directly: {removed}")
                        else:
                            LOGGER.error(f"Failed to delete certificate for {service} and nothing was purged; manual cleanup may be required.")
                    else:
                        LOGGER.info(f"Certificate for {service} deleted successfully.")

        # * Clean up unused credential files
        used_credential_files = set()
        for config in services.values():
            if config.get("exists") and config.get("challenge") == "dns" and config.get("provider"):
                provider = config["provider"]
                used_credential_files.add(f"credentials_{bytes_hash(provider.get_formatted_credentials(), algorithm='sha256')[:12]}.{provider.get_file_type()}")
                # The sidecars (the google service-account JSON) are read by the next renewal through the path in the credentials file: the *.json sweep below must not take them.
                used_credential_files.update(provider.sidecars)

        # What a lineage that survives this run renews with, whether or not this run issued it: a failed renewal or expansion leaves the previous certificate
        # served and its renewal conf pointing at the credentials. Read after the lineage clearing above, so a deleted lineage keeps nothing.
        retained_credential_names = retained_credential_files(DATA_PATH, CACHE_PATH)
        if retained_credential_names is None:
            # The retained set is unknown, so nothing can be declared unused: no listing for deletion at all. Building a keep-set from a first listing and sweeping a second one
            # would delete a credential another process wrote between the two.
            LOGGER.warning(
                "Skipping the cleanup of unused credential files: the renewal directory, a renewal configuration or a credentials file could not be read, so nothing can be declared unused."
            )
        else:
            used_credential_files |= retained_credential_names

            for ext in ("*.ini", "*.env", "*.json"):
                for file in CACHE_PATH.glob(ext):
                    if file.name not in used_credential_files:
                        # Database first: the file only goes once its row is gone, so a refused row cannot leave a file that the next disk scan no longer sees
                        # while a later restore from the database brings it back.
                        deleted, _error = JOB.del_cache(file.name, db_first=True)
                        if deleted:
                            LOGGER.debug(f"Removed unused credential file: {file.name}")
                        else:
                            LOGGER.error(
                                f"Could not remove the unused credential file {file.name}: the database refused the deletion, it is retried on the next run."
                            )
                            LOGGER.debug(f"Refused deletion of {file.name}: {_error}")
                            status |= 2

        # * Persist ZeroSSL API key hash tracking (for change-triggered renewals)
        updated_zerossl_api_key_hashes = {key: value for key, value in zerossl_api_key_hashes.items() if key in services}
        for service, config in services.items():
            if config.get("acme_server") != "zerossl":
                updated_zerossl_api_key_hashes.pop(service, None)
                continue

            configured_hash = str(config.get("zerossl_api_key_hash") or "")
            # Only trust "exists" when the listing parsed: the on-disk fallback never got to
            # compare the API key, so recording it here would swallow a rotation for good.
            if config.get("exists") and listing_ok:
                updated_zerossl_api_key_hashes[service] = configured_hash
                continue

            # If generation failed but an old certificate is still active, keep previous hash
            # so the renewal attempt will be retried on the next run.
            if not existing_certificates.get(service, {}).get("active"):
                updated_zerossl_api_key_hashes.pop(service, None)

        save_zerossl_api_key_hashes(updated_zerossl_api_key_hashes)

        # * Save data to db cache
        # Guards: only re-cache if the initial restore succeeded AND we actually have
        # live certs on disk. Without these guards, a failed restore leaves DATA_PATH
        # empty (rmtree runs before extraction in Job.restore_cache) and a blind
        # cache_dir() call would overwrite the good DB row with empty state, losing
        # the certs from both disk and DB.
        if not JOB.restore_ok:
            LOGGER.error("Skipping db cache update: initial cache restore failed, refusing to overwrite good DB state with current disk state.")
            # A failure, yet a certificate issued above stays reported as a change: 1 | 2 = 3, as for a refused cache write below.
            status |= 2
        elif not sanitized_lineages and (not DATA_PATH.is_dir() or not any(DATA_PATH.glob("live/*/fullchain.pem"))):
            # Skip the "no live certs" persist only when nothing was sanitized; if a broken lineage
            # was quarantined we must still write the cleaned tree back so it can't be restored again.
            LOGGER.warning("Skipping db cache update: no live certificates found under DATA_PATH/live/*/fullchain.pem.")
        else:
            # Refuse to re-cache when renewal/ references account IDs that are missing from accounts/.
            # That snapshot would self-propagate certbot AccountNotFound errors across every renew.
            consistent, reason = letsencrypt_cache_consistent(DATA_PATH)
            if not consistent:
                LOGGER.error(
                    "Skipping db cache update to avoid persisting an inconsistent Let's Encrypt state "
                    f"({reason}). The DB cache row is left untouched. Renewals for the affected certificates fail until an "
                    "account exists for their CA; the next run repoints them automatically once one does."
                )
                # If certbot itself succeeded, the fresh certs are already on disk — signal a reload
                # (ret=1) so nginx picks them up. Persistence failure is logged separately above; do
                # not escalate to status=2 here, otherwise JobScheduler suppresses the reload.
                if status == 0:
                    status = 1
            else:
                # Serialize this cache writer with other Let's Encrypt cache users.
                with le_cache_write_lock():
                    cached, err = JOB.cache_dir(DATA_PATH)
                if not cached:
                    LOGGER.error(f"Error while saving data to db cache : {err}")
                    # A refused write is a failed run, yet a certificate issued above is on disk: 1 | 2 = 3 still publishes it, 2 alone would strand it.
                    status |= 2
                else:
                    LOGGER.info("Successfully saved data to db cache")
                    try:
                        import_summary = JOB.db.import_legacy_certbot_certificates()
                        if import_summary.get("errors"):
                            LOGGER.warning(f"Certificate inventory sync completed with errors: {import_summary['errors']}")
                    except Exception as exc:
                        LOGGER.warning(f"Unable to sync the certificate inventory: {exc}")
                    # Nothing is sent from here. A run that issued or renewed something (status 1) exits 1, and the worker's cache round
                    # (`_request_reload_debounced`, src/worker/tasks.py) delivers the whole cache once: armed for its own owner, under the
                    # publication lock, promoted after its confirmed reload, the last accepted cache put back if the reload is refused.
                    # The guarantee that a job finishing inside another round's window is not dropped lives there: the loser raises
                    # bw:reload_dirty before it bids for the lease and the holder pushes again, and a round that stops early records
                    # bw:reload_owed, which any later run carries (tests/unit/worker/test_fix_cert_27_debounce.py).
except SystemExit as e:
    status = e.code
except BaseException as e:
    status = 2
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running certbot-new.py :\n{e}")

sys_exit(status)
