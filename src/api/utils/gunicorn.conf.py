from datetime import datetime
from hashlib import sha256
from json import JSONDecodeError, dump, loads
from os import environ, fdopen, fsync, getenv, replace, sep
from os.path import join
from pathlib import Path
from secrets import token_hex
from stat import S_IRUSR, S_IWUSR
from sys import exit, path as sys_path
from tempfile import mkstemp
from time import sleep
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from biscuit_auth import KeyPair, PublicKey, PrivateKey

from common_utils import effective_cpu_count, getenv_bool, handle_docker_secrets  # type: ignore
from logger import getLogger, log_types  # type: ignore

from app.plugin_files import clear as clear_plugin_files, current as current_plugin_files, mark_incomplete, publish as publish_plugin_files, publish_empty
from app.models.api_database import APIDatabase
from app.utils import (
    BISCUIT_PRIVATE_KEY_FILE,
    BISCUIT_PUBLIC_KEY_FILE,
    MAX_PASSWORD_BYTES,
    MIN_BCRYPT_COST,
    RECOMMENDED_BCRYPT_COST,
    USER_PASSWORD_RX,
    bcrypt_cost,
    check_password,
    gen_password_hash,
    is_bcrypt_hash,
    password_exceeds_bcrypt_limit,
)

TMP_DIR = Path(sep, "var", "tmp", "bunkerweb")
TMP_UI_DIR = TMP_DIR.joinpath("api")
RUN_DIR = Path(sep, "var", "run", "bunkerweb")
LIB_DIR = Path(sep, "var", "lib", "bunkerweb")

# ACL cache (file-backed like a tiny redis)
API_ACL_FILE = LIB_DIR.joinpath("api_acl.json")

HEALTH_FILE = TMP_DIR.joinpath("api.healthy")

PID_FILE = RUN_DIR.joinpath("api.pid")

BISCUIT_PUBLIC_KEY_HASH_FILE = BISCUIT_PUBLIC_KEY_FILE.with_suffix(".hash")  # File to store hash of Biscuit public key
BISCUIT_PRIVATE_KEY_HASH_FILE = BISCUIT_PRIVATE_KEY_FILE.with_suffix(".hash")  # File to store hash of Biscuit private key

MAX_WORKERS = int(getenv("MAX_WORKERS", max(effective_cpu_count() - 1, 1)))
LOG_LEVEL = getenv("CUSTOM_LOG_LEVEL", getenv("LOG_LEVEL", "info"))
LISTEN_ADDR = getenv(
    "API_LISTEN_ADDR", getenv("LISTEN_ADDR", "0.0.0.0")
)  # nosec B104 - 0.0.0.0 is the documented containerized default; operators override via API_LISTEN_ADDR / LISTEN_ADDR.
LISTEN_PORT = getenv("API_LISTEN_PORT", getenv("LISTEN_PORT", "8888"))
"""
Trusted proxies / forwarded headers

Default to local/private networks for container installs so reverse proxies on
typical Docker networks can be trusted without opening this to the world.
Linux packages set FORWARDED_ALLOW_IPS explicitly (127.0.0.1) via service
scripts. Operators can override via API_FORWARDED_ALLOW_IPS or
FORWARDED_ALLOW_IPS.
"""
FORWARDED_ALLOW_IPS = getenv(
    "API_FORWARDED_ALLOW_IPS",
    getenv("FORWARDED_ALLOW_IPS", "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"),
)
PROXY_ALLOW_IPS = getenv("API_PROXY_ALLOW_IPS", getenv("PROXY_ALLOW_IPS", FORWARDED_ALLOW_IPS))

"""
TLS/SSL support

Enable TLS by setting API_SSL_ENABLED to yes/true/1 and providing
API_SSL_CERTFILE and API_SSL_KEYFILE. Optional: API_SSL_CA_CERTS,
"""
API_SSL_ENABLED = getenv("API_SSL_ENABLED", getenv("SSL_ENABLED", "no")).lower() in ("1", "true", "yes", "on")
API_SSL_CERTFILE = getenv("API_SSL_CERTFILE", getenv("SSL_CERTFILE", ""))
API_SSL_KEYFILE = getenv("API_SSL_KEYFILE", getenv("SSL_KEYFILE", ""))
API_SSL_CA_CERTS = getenv("API_SSL_CA_CERTS", getenv("SSL_CA_CERTS", ""))

CAPTURE_OUTPUT = getenv("CAPTURE_OUTPUT", "no").lower() == "yes"

if CAPTURE_OUTPUT or "file" in log_types:
    errorlog = getenv("LOG_FILE_PATH", join(sep, "var", "log", "bunkerweb", "api.log"))
    accesslog = f"{errorlog.rsplit('.', 1)[0]}-access.log"
else:
    errorlog = "-"
    accesslog = "-"

if "syslog" in log_types:
    syslog = True
    syslog_addr = getenv("LOG_SYSLOG_ADDRESS", "").strip()
    if not syslog_addr.startswith(("/", "udp://", "tcp://")):
        syslog_addr = f"udp://{syslog_addr}"
    syslog_prefix = getenv("LOG_SYSLOG_TAG", "bw-api")

wsgi_app = "app.main:app"
proc_name = "bunkerweb-api"
access_log_format = '%({x-forwarded-for}i)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"'
capture_output = CAPTURE_OUTPUT
limit_request_line = 0
limit_request_fields = 32768
limit_request_field_size = 0
reuse_port = False
daemon = False
chdir = join(sep, "usr", "share", "bunkerweb", "api")
umask = 0x027
pidfile = PID_FILE.as_posix()
control_socket_disable = True
SHM_TMP_DIR = Path(sep, "dev", "shm")
API_WORKER_TMP_DIR = Path(sep, "tmp", "bunkerweb", "api-workers")
worker_tmp_dir = SHM_TMP_DIR.as_posix() if SHM_TMP_DIR.is_dir() else API_WORKER_TMP_DIR.as_posix()
tmp_upload_dir = TMP_UI_DIR.as_posix()
secure_scheme_headers = {
    "X-FORWARDED-PROTOCOL": "https",
    "X-FORWARDED-PROTO": "https",
    "X-FORWARDED-SSL": "on",
}
forwarded_allow_ips = FORWARDED_ALLOW_IPS
pythonpath = join(sep, "usr", "share", "bunkerweb", "deps", "python") + "," + join(sep, "usr", "share", "bunkerweb", "api")
proxy_allow_ips = PROXY_ALLOW_IPS
casefold_http_method = True
workers = MAX_WORKERS
bind = f"[{LISTEN_ADDR}]:{LISTEN_PORT}" if ":" in LISTEN_ADDR and not LISTEN_ADDR.startswith("[") else f"{LISTEN_ADDR}:{LISTEN_PORT}"
worker_class = "utils.worker.ApiUvicornWorker"
threads = int(getenv("MAX_THREADS", MAX_WORKERS * 2))
max_requests = int(getenv("API_MAX_REQUESTS", getenv("MAX_REQUESTS", "1000")))
max_requests_jitter = min(50, max_requests // 10)
graceful_timeout = 30
http_protocols = "h3,h2,h1"

DEBUG = getenv_bool("DEBUG")

loglevel = "debug" if DEBUG else LOG_LEVEL.lower()

if DEBUG:
    reload = True
    reload_extra_files = [
        file.as_posix()
        for file in Path(sep, "usr", "share", "bunkerweb", "api", "app").rglob("*")
        if "__pycache__" not in file.parts and "static" not in file.parts
    ]

# Configure TLS when enabled and files provided
if API_SSL_ENABLED and API_SSL_CERTFILE and API_SSL_KEYFILE:
    certfile = API_SSL_CERTFILE
    keyfile = API_SSL_KEYFILE
    if API_SSL_CA_CERTS:
        ca_certs = API_SSL_CA_CERTS


def _read_text_or_none(path: Path):
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _write_secret_file(path: Path, content: str) -> None:
    """Replace ``path`` with ``content`` (mode 600) in one step: a concurrent reader sees the old or the new file, never a partial one."""
    # mkstemp: random name, exclusive create, mode 600. It needs write access to the directory, not only to the file.
    fd, tmp_name = mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with fdopen(fd, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            fsync(file.fileno())
        replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def on_starting(server):
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    TMP_UI_DIR.mkdir(parents=True, exist_ok=True)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    if worker_tmp_dir != SHM_TMP_DIR:
        API_WORKER_TMP_DIR.mkdir(parents=True, exist_ok=True)

    # Handle Docker secrets first
    docker_secrets = handle_docker_secrets()
    if docker_secrets:
        environ.update(docker_secrets)

    LOGGER = getLogger("API")

    if docker_secrets:
        LOGGER.info(f"Loaded {len(docker_secrets)} Docker secrets")

    def set_secure_permissions(file_path: Path):
        """Set file permissions to 600 (owner read/write only)."""
        file_path.chmod(S_IRUSR | S_IWUSR)

    # * Handle Biscuit keys
    try:
        biscuit_public_key_hex = None
        biscuit_private_key_hex = None
        keys_loaded = False
        keys_generated = False

        # * Step 1: Keys supplied through the environment (or Docker secrets) are authoritative: they replace any key files
        # left by an earlier start, which is what makes a rotation after a compromise effective. A bad or half-supplied
        # pair stops the start instead of falling back to the old files.
        pub_hex_env = getenv("BISCUIT_PUBLIC_KEY", "").strip()
        priv_hex_env = getenv("BISCUIT_PRIVATE_KEY", "").strip()
        if pub_hex_env or priv_hex_env:
            if not (pub_hex_env and priv_hex_env):
                raise ValueError(
                    "BISCUIT_PUBLIC_KEY and BISCUIT_PRIVATE_KEY must be set together; set both to rotate the keys, or neither to keep the current ones."
                )
            try:
                derived_public_key = KeyPair.from_private_key(PrivateKey(priv_hex_env)).public_key
                keys_match = derived_public_key.to_bytes() == PublicKey(pub_hex_env).to_bytes()
            except Exception:
                raise ValueError("BISCUIT_PUBLIC_KEY or BISCUIT_PRIVATE_KEY is not a valid Biscuit key; not falling back to the key files.") from None
            if not keys_match:
                raise ValueError("BISCUIT_PUBLIC_KEY does not match BISCUIT_PRIVATE_KEY; not falling back to the key files.")
            biscuit_public_key_hex = pub_hex_env
            biscuit_private_key_hex = priv_hex_env
            keys_loaded = True
            LOGGER.info("Valid Biscuit keys successfully loaded from environment variables.")

        # * Step 2: Otherwise load Biscuit keys from files and validate
        elif BISCUIT_PUBLIC_KEY_FILE.is_file() and BISCUIT_PRIVATE_KEY_FILE.is_file():
            try:
                pub_hex = BISCUIT_PUBLIC_KEY_FILE.read_text().strip()
                priv_hex = BISCUIT_PRIVATE_KEY_FILE.read_text().strip()
                if not pub_hex or not priv_hex:
                    raise ValueError("One or both Biscuit key files are empty.")

                # Validate by attempting to load
                PublicKey(pub_hex)
                PrivateKey(priv_hex)
                biscuit_public_key_hex = pub_hex
                biscuit_private_key_hex = priv_hex
                keys_loaded = True
                LOGGER.info("Valid Biscuit keys successfully loaded from files.")
            except Exception as e:
                LOGGER.error(f"Failed to load or validate Biscuit keys from files: {e}. Falling back.")
                biscuit_public_key_hex = None  # Ensure reset if loading failed
                biscuit_private_key_hex = None

        # * Step 3: Generate new keys if none found or loaded/validated successfully
        if not keys_loaded:
            LOGGER.warning("No valid Biscuit keys found from files or environment. Generating new random keys...")
            # Generate new keys using the biscuit library
            keypair = KeyPair()
            biscuit_private_key_obj = keypair.private_key
            biscuit_public_key_obj = keypair.public_key
            biscuit_private_key_hex = repr(biscuit_private_key_obj)
            biscuit_public_key_hex = repr(biscuit_public_key_obj)
            keys_generated = True
            LOGGER.info("Generated new Biscuit key pair.")

        # Ensure we have keys before proceeding
        if not biscuit_public_key_hex or not biscuit_private_key_hex:
            raise RuntimeError("Failed to load or generate required Biscuit keys.")

        # * Step 4: Hash for change detection
        current_public_key_hash = sha256(biscuit_public_key_hex.encode("utf-8")).hexdigest()
        current_private_key_hash = sha256(biscuit_private_key_hex.encode("utf-8")).hexdigest()
        previous_public_key_hash = BISCUIT_PUBLIC_KEY_HASH_FILE.read_text(encoding="utf-8").strip() if BISCUIT_PUBLIC_KEY_HASH_FILE.is_file() else None
        previous_private_key_hash = BISCUIT_PRIVATE_KEY_HASH_FILE.read_text(encoding="utf-8").strip() if BISCUIT_PRIVATE_KEY_HASH_FILE.is_file() else None

        # * Step 5: Compare hashes and update if necessary
        public_key_changed = previous_public_key_hash is None or current_public_key_hash != previous_public_key_hash
        private_key_changed = previous_private_key_hash is None or current_private_key_hash != previous_private_key_hash

        # The files are the source the workers and the token route read: they must hold the keys in use even when a hash file says "unchanged"
        files_stale = (
            _read_text_or_none(BISCUIT_PUBLIC_KEY_FILE) != biscuit_public_key_hex or _read_text_or_none(BISCUIT_PRIVATE_KEY_FILE) != biscuit_private_key_hex
        )

        if public_key_changed or private_key_changed or keys_generated or files_stale:
            if keys_generated:
                LOGGER.warning("Saving newly generated Biscuit keys.")
            else:
                LOGGER.warning("The Biscuit keys have changed or are being set for the first time.")

            # Each file is replaced atomically (mode 600); the hash files follow once both key files are in place
            _write_secret_file(BISCUIT_PUBLIC_KEY_FILE, biscuit_public_key_hex)
            _write_secret_file(BISCUIT_PRIVATE_KEY_FILE, biscuit_private_key_hex)
            _write_secret_file(BISCUIT_PUBLIC_KEY_HASH_FILE, current_public_key_hash)
            _write_secret_file(BISCUIT_PRIVATE_KEY_HASH_FILE, current_private_key_hash)
        else:
            LOGGER.info("The Biscuit keys have not changed since the last restart.")

        LOGGER.info("Biscuit keys securely stored.")
        LOGGER.info("Biscuit key hashes securely stored for change detection.")
    except Exception as e:
        LOGGER.debug(format_exc())
        LOGGER.critical(f"An error occurred while handling Biscuit keys: {e}")
        exit(1)

    DB = APIDatabase(LOGGER)
    current_time = datetime.now().astimezone()

    ready = False
    while not ready:
        if (datetime.now().astimezone() - current_time).total_seconds() > 60:
            LOGGER.error("Timed out while waiting for the database to be initialized.")
            exit(1)

        db_metadata = DB.get_metadata()
        if isinstance(db_metadata, str) or not db_metadata["is_initialized"]:
            LOGGER.warning("Database is not initialized, retrying in 5s ...")
        else:
            ready = True
            continue
        sleep(5)

    current_time = datetime.now().astimezone()

    API_USER = "Error"
    while API_USER == "Error":
        if (datetime.now().astimezone() - current_time).total_seconds() > 60:
            LOGGER.error("Timed out while waiting for the api user.")
            exit(1)

        try:
            API_USER = DB.get_api_user(as_dict=True)
        except BaseException as e:
            LOGGER.debug(f"Couldn't get the api user: {e}")
            sleep(1)

    env_api_username = getenv("API_USERNAME", "")
    env_api_password = getenv("API_PASSWORD", "")

    if API_USER:
        # Note: UI TOTP keys logic does not apply to API users

        if env_api_username or env_api_password:
            override_api_creds = getenv("OVERRIDE_API_CREDS", "no").lower() == "yes"
            if API_USER["method"] == "manual" or override_api_creds:
                updated = False
                old_api_username = API_USER["username"]
                if env_api_username and API_USER["username"] != env_api_username:
                    API_USER["username"] = env_api_username
                    updated = True

                if env_api_password and not check_password(env_api_password, API_USER["password"]):
                    if password_exceeds_bcrypt_limit(env_api_password):
                        LOGGER.warning(
                            f"The api password is {len(env_api_password.encode('utf-8'))} bytes, over bcrypt's "
                            f"{MAX_PASSWORD_BYTES}-byte limit. It will not be updated."
                        )
                    elif not USER_PASSWORD_RX.match(env_api_password):
                        LOGGER.warning(
                            "The api password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character. It will not be updated."
                        )
                    else:
                        API_USER["password"] = gen_password_hash(env_api_password)
                        updated = True

                if updated:
                    if override_api_creds:
                        LOGGER.warning("Overriding the api user credentials, as the OVERRIDE_api_CREDS environment variable is set to 'yes'.")
                    err = DB.update_api_user(
                        API_USER["username"],
                        API_USER["password"],
                        old_username=old_api_username,
                        method="manual",
                    )
                    if err:
                        LOGGER.error(f"Couldn't update the api user in the database: {err}")
                    else:
                        LOGGER.info("The api user was updated successfully.")
            else:
                LOGGER.warning("The api user wasn't created manually. You can't change it from the environment variables.")
    elif env_api_username and env_api_password:
        user_name = env_api_username

        if not DEBUG:
            if len(user_name) > 256:
                LOGGER.error("The api username is too long. It must be less than 256 characters.")
                exit(1)
            elif password_exceeds_bcrypt_limit(env_api_password):
                LOGGER.error(
                    f"The api password is {len(env_api_password.encode('utf-8'))} bytes, over bcrypt's "
                    f"{MAX_PASSWORD_BYTES}-byte limit. Shorten it (accented/emoji characters count as several bytes each)."
                )
                exit(1)
            elif not USER_PASSWORD_RX.match(env_api_password):
                LOGGER.error(
                    "The api password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character."
                )
                exit(1)

        ret = DB.create_api_user(user_name, gen_password_hash(env_api_password), admin=True, method="manual")
        if ret and "already exists" not in ret:
            LOGGER.critical(f"Couldn't create the api user in the database: {ret}")
            exit(1)

    # Build ACL cache file (redis-like JSON) for API users
    try:
        acl_data = {
            "generated_at": datetime.now().astimezone().isoformat(),
            "users": {},
        }

        # Collect all API users and their permissions using model helper
        all_users = DB.list_api_users()

        for uname, is_admin in all_users:
            if is_admin:
                acl_data["users"][uname] = {
                    "admin": True,
                    "permissions": {},
                }
            else:
                # as_dict=True to get nested mapping resource_type -> resource_id|* -> {perm: True}
                perms = DB.get_api_permissions(uname, as_dict=True)
                acl_data["users"][uname] = {
                    "admin": False,
                    "permissions": perms,
                }

        # Persist to disk with 600 perms
        with API_ACL_FILE.open("w", encoding="utf-8") as f:
            dump(acl_data, f)
        set_secure_permissions(API_ACL_FILE)
        LOGGER.info(f"ACL cache written to {API_ACL_FILE}")
    except Exception as e:
        LOGGER.error(f"Failed to build ACL cache: {type(e).__name__}")

    # Optional: bootstrap API users and permissions from a JSON file
    # Env: API_ACL_BOOTSTRAP_FILE (defaults to /var/lib/bunkerweb/api_acl_bootstrap.json if present)
    #
    # Every restriction the file states (a permission stated false, "admin": false) is collected into `pending` before the first database call
    # touches it, as {key: (user, grant, verify)}. An entry leaves `pending` only when `verify()` reads the stored state back and finds the
    # restriction in place (or the user absent). The calls that apply a restriction are best effort and their outcome is never what counts: whatever
    # is still in `pending` after the block, for any reason (a call answered an error, a call raised, a branch was skipped, an outer handler
    # caught something), stops the start. No code path can leave a restriction unverified without being listed here.
    pending: dict = {}

    # The global scope is stored as NULL (dict form), "*" or "" (list form, as written; the token route reads all three as "*"),
    # so a revocation on it covers every spelling. No row means no change and no log.
    def _scopes(resource_id):
        return (None, "*", "") if resource_id in (None, "*", "") else (resource_id,)

    def _holds(username: str, permission: str, resource_type: str, resource_id) -> bool | None:
        """Whether the grant is stored, or None when the stored state could not be read."""
        try:
            rows = DB.get_api_permissions(username, resource_type=resource_type)  # granted rows only
        except Exception:
            return None
        return any(row.permission == permission and row.resource_id in _scopes(resource_id) for row in rows or [])

    def _admin_flag_cleared(username: str) -> bool:
        """True when the stored list of users says the user is not an admin or does not exist; False when it holds the flag or could not be read."""
        try:
            return not dict(DB.list_api_users()).get(username, False)
        except Exception:
            return False

    def _err_of(call, *args, **kwargs) -> str:
        """The error a database call answered, or the type name of the exception it raised (the text of a driver error is never logged)."""
        try:
            return call(*args, **kwargs) or ""
        except Exception as e:
            return type(e).__name__

    # What the file states that cannot be read as a restriction or a grant. The start stops on any of them (see below): a file the operator wrote to
    # restrict someone, and that the API cannot understand completely, is never read as "no restriction". A line names the user entry and the kind of
    # the malformed value, never the value (it may be a secret typed in the wrong place).
    problems: list = []

    def _kind(value) -> str:
        return "null" if value is None else type(value).__name__

    def _read_users(users_obj):
        """The (name, entry) pairs of the file; an entry that is not a mapping, or has no usable name, is a problem and is not applied."""
        pairs = []
        if isinstance(users_obj, dict):
            for index, (uname, udata) in enumerate(users_obj.items()):
                if not isinstance(uname, str) or not uname:
                    problems.append(f"user entry #{index + 1} has no name")
                elif not isinstance(udata, dict):
                    problems.append(f"entry of API user {uname!r} is a JSON {_kind(udata)}, not an object")
                else:
                    pairs.append((uname, udata))
        elif isinstance(users_obj, list):
            for index, entry in enumerate(users_obj):
                if not isinstance(entry, dict):
                    problems.append(f"users[{index}] is a JSON {_kind(entry)}, not an object")
                elif not isinstance(entry.get("username"), str) or not entry["username"].strip():
                    problems.append(f"users[{index}] has no username, or it is not a non-empty string (found a JSON {_kind(entry.get('username'))})")
                else:
                    pairs.append((entry["username"].strip(), entry))
        else:
            problems.append(f'"users" is a JSON {_kind(users_obj)}, not an object or a list')
        return pairs

    def _collect_permission(uname: str, where: str, pname, rtype, rid, granted):
        """Record one permission entry; `granted` of any other type than a JSON boolean is ignored, as the loop does."""
        if not isinstance(pname, str) or not isinstance(rtype, str) or not (rid is None or isinstance(rid, str)):
            bad = [n for n, ok in (("permission", isinstance(pname, str)), ("resource_type", isinstance(rtype, str))) if not ok]
            bad += ["resource_id"] if not (rid is None or isinstance(rid, str)) else []
            problems.append(f"permission {where} of API user {uname!r} has a {' and a '.join(bad)} that is not a string")
            return
        key = (uname, pname, rtype, _scopes(rid))
        if granted is False:
            pending[key] = (uname, f"{pname} on {rtype}/{rid or '*'}", lambda: _holds(uname, pname, rtype, rid) is False)
        elif granted is True:
            pending.pop(key, None)

    def _collect_restrictions(pairs):
        """Fill `pending` from the users of the file, in the order the loop applies them (a later true for the same grant cancels an earlier false).

        One malformed-entry-tolerant pass: every well-formed restriction is recorded and every malformed entry is remembered in `problems`.
        """
        for uname, udata in pairs:
            try:
                if udata.get("admin") is False:
                    pending[(uname, "the admin flag")] = (uname, "the admin flag", lambda uname=uname: _admin_flag_cleared(uname))
                perms = udata.get("permissions")
                if perms is None:
                    continue
                if isinstance(perms, dict):
                    for r_index, (rtype, rid_map) in enumerate(perms.items()):
                        if not isinstance(rtype, str) or not isinstance(rid_map, dict):
                            problems.append(
                                f"permissions[{r_index}] of API user {uname!r} is not a resource type holding an object (found a JSON {_kind(rid_map)})"
                            )
                            continue
                        for i_index, (rid, perm_map) in enumerate(rid_map.items()):
                            where = f"permissions[{r_index}][{i_index}]"
                            if not (rid is None or isinstance(rid, str)) or not isinstance(perm_map, dict):
                                problems.append(f"{where} of API user {uname!r} is not a resource id holding an object (found a JSON {_kind(perm_map)})")
                                continue
                            for pname, granted in perm_map.items():
                                _collect_permission(uname, where, pname, rtype, None if rid in (None, "*", "") else rid, granted)
                elif isinstance(perms, list):
                    for index, p in enumerate(perms):
                        if not isinstance(p, dict):
                            problems.append(f"permissions[{index}] of API user {uname!r} is a JSON {_kind(p)}, not an object")
                            continue
                        _collect_permission(
                            uname, f"permissions[{index}]", p.get("permission"), p.get("resource_type"), p.get("resource_id"), p.get("granted", True)
                        )
                else:
                    problems.append(f'"permissions" of API user {uname!r} is a JSON {_kind(perms)}, not an object or a list')
            except Exception as e:
                problems.append(f"the entry of API user {uname!r} could not be read ({type(e).__name__})")

    collection_done = False
    try:
        bootstrap_path = (getenv("API_ACL_BOOTSTRAP_FILE", "") or "").strip()
        default_bootstrap = LIB_DIR.joinpath("api_acl_bootstrap.json")
        if not bootstrap_path and default_bootstrap.is_file():
            bootstrap_path = default_bootstrap.as_posix()

        if bootstrap_path:
            bp = Path(bootstrap_path)
            if not bp.is_file():
                if bp.exists():
                    problems.append("API_ACL_BOOTSTRAP_FILE points to something that is not a regular file")
                else:
                    LOGGER.warning(f"API_ACL_BOOTSTRAP_FILE set but not found: {bootstrap_path}")
            else:
                LOGGER.info(f"Bootstrapping API users/permissions from {bootstrap_path}")
                data = None
                try:
                    data = loads(bp.read_text(encoding="utf-8"))
                except JSONDecodeError as e:
                    problems.append(f"the file is not valid JSON (line {e.lineno}, column {e.colno})")
                except Exception as e:
                    problems.append(f"the file cannot be read ({type(e).__name__})")
                if data is not None and not isinstance(data, dict):
                    problems.append(f"the top level of the file is a JSON {_kind(data)}, not an object")
                    data = None
                elif data is None and not problems:
                    problems.append("the top level of the file is a JSON null, not an object")

                # A file that could not be read has no entries to apply; the start stops below.
                iterable = _read_users(data.get("users", [])) if data is not None else []
                _collect_restrictions(iterable)
                collection_done = True

                def _get_admin():
                    try:
                        return DB.get_api_user()
                    except Exception:
                        return None

                # A lookup that failed is not an absence: None means the user is not stored, LOOKUP_FAILED that the store could not say.
                LOOKUP_FAILED = object()

                def _get_user(username: str):
                    try:
                        return DB.get_api_user(username=username)  # type: ignore[arg-type]
                    except Exception as e:
                        LOGGER.error(f"Couldn't look up API user {username}: {type(e).__name__}")
                        return LOOKUP_FAILED

                # A permission the file states as false is revoked (the row is kept with granted=false, and none is created
                # for a grant that never existed). A permission the file does not mention is left as it is. Whether it worked is not
                # decided here: `pending` is verified by a read-back once the block is done.
                def _revoke(username: str, permission: str, resource_type: str, resource_id):
                    for scope_id in _scopes(resource_id):
                        err = _err_of(DB.revoke_api_permission, username, permission, resource_type=resource_type, resource_id=scope_id)
                        if err:
                            LOGGER.error(f"Couldn't revoke {username}:{permission} on {resource_type}/{scope_id or '*'}: {err}")

                # Only a JSON true grants and only a JSON false revokes. Any other value ("false", 0, null, ...) is ignored,
                # so a typo can neither grant nor leave an operator believing a permission was revoked. Under 1.6.18 such a
                # value granted, so the warning says what is stored now.
                def _ignore_value(username: str, permission: str, scope: str, value, state: str):
                    LOGGER.warning(
                        f"Ignoring {username}:{permission} on {scope}: expected true or false, got {value!r}. {state} Use JSON true or false to change it."
                    )

                def _permission_state(username: str, permission: str, resource_type: str, resource_id) -> str:
                    held = _holds(username, permission, resource_type, resource_id)
                    if held is None:
                        return f"The stored permissions of {username} could not be read."
                    return f"{username} currently holds this permission." if held else f"{username} does not hold this permission."

                # An explicit "admin": false demotes an existing admin. Tokens issued before the demotion carry admin(true) until they expire.
                # Returns whether the call succeeded; whether the flag is cleared is decided by the read-back of `pending`.
                def _demote(username: str) -> bool:
                    err = _err_of(DB.demote_api_user, username)
                    if err:
                        LOGGER.error(f"Couldn't remove the admin flag of API user {username}: {err}")
                    return not err

                for uname, udata in iterable:
                    if not uname:
                        continue
                    # Only a JSON true makes a new user an admin (`"admin": "false"` is a non-empty string, truthy for `bool`).
                    admin_flag = isinstance(udata, dict) and udata.get("admin") is True
                    pwd_hash = None
                    if isinstance(udata, dict):
                        # Accept either plaintext password or bcrypt hash
                        plain = udata.get("password")
                        hashed = udata.get("password_hash") or udata.get("password_bcrypt")
                        # A supplied pre-hashed credential must be a real bcrypt hash whose cost
                        # clears the policy floor; otherwise it is ignored (an attacker who controls
                        # the ACL bootstrap file must not be able to install a near-plaintext hash).
                        if isinstance(hashed, str) and hashed:
                            if not is_bcrypt_hash(hashed):
                                LOGGER.error(f"password_hash for API user {uname} is not a valid bcrypt hash; ignoring it.")
                            else:
                                cost = bcrypt_cost(hashed)
                                if cost < MIN_BCRYPT_COST:
                                    LOGGER.error(
                                        f"password_hash for API user {uname} uses cost factor {cost}, below the minimum {MIN_BCRYPT_COST}; ignoring it."
                                    )
                                else:
                                    if cost < RECOMMENDED_BCRYPT_COST:
                                        LOGGER.warning(
                                            f"password_hash for API user {uname} uses cost factor {cost}, below the recommended {RECOMMENDED_BCRYPT_COST}. "
                                            "Consider re-hashing with a higher cost for stronger protection against offline cracking."
                                        )
                                    pwd_hash = hashed.encode("utf-8")
                        if pwd_hash is None and isinstance(plain, str) and plain:
                            # No usable hash (absent, malformed, or below the cost floor) -> fall back to plaintext.
                            if not DEBUG and not USER_PASSWORD_RX.match(plain):
                                LOGGER.warning(f"Skipping weak password for user {uname}; generating a random one instead")
                                plain = token_hex(24)
                            pwd_hash = gen_password_hash(plain)

                    existing = _get_user(uname)
                    lookup_failed = existing is LOOKUP_FAILED
                    if lookup_failed:
                        existing = None
                    if existing:
                        # Update password if provided
                        if pwd_hash is not None:
                            err = _err_of(DB.update_api_user, uname, pwd_hash, method="manual")
                            if err:
                                LOGGER.error(f"Couldn't update API user {uname}: {err}")

                        # An absent "admin" key, or true, changes nothing.
                        if isinstance(udata, dict) and "admin" in udata:
                            if udata["admin"] is False:
                                if _demote(uname) and not _get_admin():
                                    LOGGER.warning(
                                        f'No admin API user remains after "admin": false for {uname}. "admin": true in the bootstrap file does not promote an '
                                        "existing user: list the user to demote before the new admin, or use API_TOKEN."
                                    )
                            elif udata["admin"] is not True:
                                is_admin = bool(existing.get("admin") if isinstance(existing, dict) else getattr(existing, "admin", False))
                                _ignore_value(
                                    uname, "admin", "user", udata["admin"], f"{uname} is currently an admin." if is_admin else f"{uname} is not an admin."
                                )
                    else:
                        # No user -> create
                        if isinstance(udata, dict) and "admin" in udata and udata["admin"] is not True and udata["admin"] is not False:
                            _ignore_value(uname, "admin", "user", udata["admin"], f"{uname} is not an admin (a new user is created without the admin flag).")
                        if pwd_hash is None:
                            # Generate a secure random password when not provided
                            rand_pwd = token_hex(24)
                            pwd_hash = gen_password_hash(rand_pwd)
                            LOGGER.warning(f"No password provided for {uname}; generated a random one. Please rotate it.")

                        ret = _err_of(DB.create_api_user, uname, pwd_hash, admin=admin_flag, method="manual")
                        if ret:
                            if admin_flag and "An admin user already exists" in ret:
                                LOGGER.warning(f"Admin user already exists; creating {uname} as non-admin")
                                ret2 = _err_of(DB.create_api_user, uname, pwd_hash, admin=False, method="manual")
                                if ret2:
                                    LOGGER.error(f"Couldn't create API user {uname}: {ret2}")
                            elif "already exists" in ret:
                                LOGGER.info(f"User {uname} already exists; skipping creation")
                                # The user is stored although the lookup did not say so: a restriction the file states still applies.
                                if isinstance(udata, dict) and udata.get("admin") is False:
                                    _demote(uname)
                            else:
                                LOGGER.error(f"Couldn't create API user {uname}: {ret}")
                                # Whether the user exists is unknown (the lookup failed too): its stated restriction cannot be verified.
                                if lookup_failed and isinstance(udata, dict) and udata.get("admin") is False:
                                    _demote(uname)

                    # Apply permissions if provided
                    perms = {}
                    if isinstance(udata, dict):
                        perms = udata.get("permissions", {}) or {}

                    try:
                        if isinstance(perms, dict):
                            for rtype, rid_map in perms.items():
                                if not isinstance(rtype, str):
                                    continue
                                if isinstance(rid_map, dict):
                                    for rid, perm_map in rid_map.items():
                                        # Accept "*" or null as global
                                        rid_norm = None if rid in (None, "*", "") else rid
                                        if isinstance(perm_map, dict):
                                            for pname, granted in perm_map.items():
                                                if not isinstance(pname, str):
                                                    continue
                                                if granted is True:
                                                    # grant_api_permission() logs a warning when an admin-equivalent
                                                    # (code-execution-capable) write scope is granted to a non-admin user.
                                                    err = _err_of(
                                                        DB.grant_api_permission, uname, pname, resource_type=rtype, resource_id=rid_norm, granted=True
                                                    )
                                                    if err:
                                                        LOGGER.warning(f"Couldn't grant {uname}:{pname} on {rtype}/{rid_norm or '*'}: {err}")
                                                elif granted is False:
                                                    _revoke(uname, pname, rtype, rid_norm)
                                                else:
                                                    _ignore_value(
                                                        uname, pname, f"{rtype}/{rid_norm or '*'}", granted, _permission_state(uname, pname, rtype, rid_norm)
                                                    )
                                else:
                                    LOGGER.warning(f"Invalid permissions format for user {uname} at resource_type={rtype}")
                        elif isinstance(perms, list):
                            for p in perms:
                                if not isinstance(p, dict):
                                    continue
                                pname = p.get("permission")
                                rtype = p.get("resource_type")
                                rid = p.get("resource_id")
                                granted = p.get("granted", True)
                                # A malformed item is already in `problems` and stops the start; it is not applied, nor is its value logged.
                                if not (isinstance(pname, str) and isinstance(rtype, str) and (rid is None or isinstance(rid, str))):
                                    continue
                                if granted is True:
                                    err = _err_of(DB.grant_api_permission, uname, pname, resource_type=rtype, resource_id=rid, granted=True)
                                    if err:
                                        LOGGER.warning(f"Couldn't grant {uname}:{pname} on {rtype}/{rid or '*'}: {err}")
                                elif granted is False:
                                    _revoke(uname, pname, rtype, rid)
                                else:
                                    _ignore_value(uname, pname, f"{rtype}/{rid or '*'}", granted, _permission_state(uname, pname, rtype, rid))
                    except Exception as e:
                        LOGGER.error(f"Failed to apply permissions for {uname}: {type(e).__name__}")
    except Exception as e:
        LOGGER.error(f"Error while bootstrapping API ACL: {type(e).__name__}")
        if not collection_done:
            # The file could not even be located or collected: whatever it restricts is unknown.
            problems.append(f"the file could not be read completely ({type(e).__name__})")

    # A restriction that was not read back as stored is still a grant: a token issued after this start would carry it. Do not serve.
    def _verified(verify) -> bool:
        try:
            return bool(verify())
        except Exception:
            return False

    unverified = [(username, grant) for username, grant, verify in pending.values() if not _verified(verify)]
    if problems or unverified:
        for problem in problems:
            LOGGER.critical(f"API ACL bootstrap file: {problem}. A restriction in it may be missing from what was applied. Exiting.")
        for username, grant in unverified:
            LOGGER.critical(f"Couldn't verify that {grant} of API user {username} is revoked. The stored grant would stay valid for new tokens. Exiting.")
        exit(1)

    # Safety check: ensure at least one auth path is configured
    try:
        admin_exists = bool(DB.get_api_user(as_dict=True))
    except Exception:
        admin_exists = False

    api_token_present = bool(getenv("API_TOKEN", "").strip())

    if not (keys_loaded or admin_exists or api_token_present):
        LOGGER.critical("No authentication configured: no Biscuit keys provided (ACL), no admin API user, and no API_TOKEN. Exiting.")
        exit(1)

    # Plugin files the workers load their extensions from (see app/plugin_files.py)
    clear_plugin_files()
    _publish_plugin_files(DB, LOGGER)

    LOGGER.info("API is ready")

    DB.close()  # Close local DB connections before fork to prevent fd leaks


def _publish_plugin_files(db, logger):
    try:
        publish_plugin_files(db, logger)
    except Exception as e:
        mark_incomplete()
        logger.error(f"Couldn't extract the stored plugins, the workers will request another attempt: {e}")
        if current_plugin_files() is None:
            try:
                publish_empty()
            except Exception as error:
                logger.error(f"Couldn't prepare the plugin folder: {error}")


def on_reload(server):
    """A worker saw the stored plugins change (or an operator sent HUP): extract them again before the new workers start."""
    logger = getLogger("API")
    db = None
    try:
        # exit_on_error=False: an unreachable database must not take the master, and with it the running API, down
        db = APIDatabase(logger, exit_on_error=False, retry_timeout=5)
        _publish_plugin_files(db, logger)
    except Exception as e:
        mark_incomplete()
        logger.error(f"Couldn't read the stored plugins, keeping the ones already extracted: {e}")
    finally:
        if db is not None:
            db.close()


def when_ready(server):
    HEALTH_FILE.write_text("ok", encoding="utf-8")


def on_exit(server):
    HEALTH_FILE.unlink(missing_ok=True)
    API_ACL_FILE.unlink(missing_ok=True)
