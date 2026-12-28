from datetime import datetime
from hashlib import sha256
from json import JSONDecodeError, dump, dumps, loads
from os import environ, fdopen, fsync, getenv, replace, sep
from os.path import join
from pathlib import Path
from secrets import token_hex
from stat import S_IRUSR, S_IWUSR
from subprocess import call
from sys import exit, maxsize, path as sys_path
from tempfile import mkstemp
from time import sleep
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from biscuit_auth import KeyPair, PublicKey, PrivateKey
from passlib.totp import generate_secret

from common_utils import effective_cpu_count, getenv_bool, handle_docker_secrets  # type: ignore
from logger import getLogger, log_types  # type: ignore

from base_api_client import BaseApiClient, ApiClientError, ApiUnavailableError  # type: ignore

from app.dependencies import reload_plugins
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
    get_latest_stable_release,
    is_bcrypt_hash,
    password_exceeds_bcrypt_limit,
)

TMP_DIR = Path(sep, "var", "tmp", "bunkerweb")
TMP_UI_DIR = TMP_DIR.joinpath("ui")
RUN_DIR = Path(sep, "var", "run", "bunkerweb")
LIB_DIR = Path(sep, "var", "lib", "bunkerweb")

UI_DATA_FILE = TMP_DIR.joinpath("ui_data.json")
HEALTH_FILE = TMP_DIR.joinpath("ui.healthy")
ERROR_FILE = TMP_DIR.joinpath("ui.error")

TMP_PID_FILE = RUN_DIR.joinpath("tmp-ui.pid")
PID_FILE = RUN_DIR.joinpath("ui.pid")

UI_SESSIONS_CACHE = LIB_DIR.joinpath("ui_sessions_cache")

FLASK_SECRET_FILE = LIB_DIR.joinpath(".flask_secret")
FLASK_SECRET_HASH_FILE = FLASK_SECRET_FILE.with_suffix(".hash")  # File to store hash of Flask secret
TOTP_ENCRYPTION_KEYS_FILE = LIB_DIR.joinpath(".totp_encryption_keys.json")
TOTP_ENCRYPTION_HASH_FILE = TOTP_ENCRYPTION_KEYS_FILE.with_suffix(".hash")  # File to store hash of TOTP encryption key(s)
TOTP_SECRETS_FILE = LIB_DIR.joinpath(".totp_secrets.json")
TOTP_HASH_FILE = TOTP_SECRETS_FILE.with_suffix(".hash")  # File to store hash of TOTP secrets
BISCUIT_PUBLIC_KEY_HASH_FILE = BISCUIT_PUBLIC_KEY_FILE.with_suffix(".hash")  # File to store hash of Biscuit public key
BISCUIT_PRIVATE_KEY_HASH_FILE = BISCUIT_PRIVATE_KEY_FILE.with_suffix(".hash")  # File to store hash of Biscuit private key

MAX_WORKERS = int(getenv("MAX_WORKERS", max(effective_cpu_count() - 1, 1)))
LOG_LEVEL = getenv("CUSTOM_LOG_LEVEL", getenv("LOG_LEVEL", "info"))
LISTEN_ADDR = getenv(
    "UI_LISTEN_ADDR", getenv("LISTEN_ADDR", "0.0.0.0")
)  # nosec B104 - 0.0.0.0 is the documented containerized default; operators override via UI_LISTEN_ADDR / LISTEN_ADDR.
LISTEN_PORT = getenv("UI_LISTEN_PORT", getenv("LISTEN_PORT", "7000"))
FORWARDED_ALLOW_IPS = getenv(
    "UI_FORWARDED_ALLOW_IPS",
    getenv("FORWARDED_ALLOW_IPS", "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"),
)
PROXY_ALLOW_IPS = getenv("UI_PROXY_ALLOW_IPS", getenv("PROXY_ALLOW_IPS", FORWARDED_ALLOW_IPS))
"""
TLS/SSL support

Enable TLS by setting UI_SSL_ENABLED to yes/true/1 and providing
UI_SSL_CERTFILE and UI_SSL_KEYFILE. Optional: UI_SSL_CA_CERTS,
"""
UI_SSL_ENABLED = getenv("UI_SSL_ENABLED", getenv("SSL_ENABLED", "no")).lower() in ("1", "true", "yes", "on")
UI_SSL_CERTFILE = getenv("UI_SSL_CERTFILE", getenv("SSL_CERTFILE", ""))
UI_SSL_KEYFILE = getenv("UI_SSL_KEYFILE", getenv("SSL_KEYFILE", ""))
UI_SSL_CA_CERTS = getenv("UI_SSL_CA_CERTS", getenv("SSL_CA_CERTS", ""))
CAPTURE_OUTPUT = getenv("CAPTURE_OUTPUT", "no").lower() == "yes"

if CAPTURE_OUTPUT or "file" in log_types:
    errorlog = getenv("LOG_FILE_PATH", join(sep, "var", "log", "bunkerweb", "ui.log"))
    accesslog = f"{errorlog.rsplit('.', 1)[0]}-access.log"
else:
    errorlog = "-"
    accesslog = "-"

if "syslog" in log_types:
    syslog = True
    syslog_addr = getenv("LOG_SYSLOG_ADDRESS", "").strip()
    if not syslog_addr.startswith(("/", "udp://", "tcp://")):
        syslog_addr = f"udp://{syslog_addr}"
    syslog_prefix = getenv("LOG_SYSLOG_TAG", "bw-ui")

wsgi_app = "main:app"
proc_name = "bunkerweb-ui"
access_log_format = '%({x-forwarded-for}i)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"'
capture_output = CAPTURE_OUTPUT
limit_request_line = 0
limit_request_fields = 32768
limit_request_field_size = 0
reuse_port = False
daemon = False
chdir = join(sep, "usr", "share", "bunkerweb", "ui")
umask = 0x027
pidfile = PID_FILE.as_posix()
control_socket_disable = True
SHM_TMP_DIR = Path(sep, "dev", "shm")
UI_WORKER_TMP_DIR = Path(sep, "tmp", "bunkerweb", "ui-workers")
worker_tmp_dir = SHM_TMP_DIR.as_posix() if SHM_TMP_DIR.is_dir() else UI_WORKER_TMP_DIR.as_posix()
tmp_upload_dir = TMP_UI_DIR.as_posix()
secure_scheme_headers = {
    "X-FORWARDED-PROTOCOL": "https",
    "X-FORWARDED-PROTO": "https",
    "X-FORWARDED-SSL": "on",
}
forwarded_allow_ips = FORWARDED_ALLOW_IPS
pythonpath = join(sep, "usr", "share", "bunkerweb", "deps", "python") + "," + join(sep, "usr", "share", "bunkerweb", "ui")
proxy_allow_ips = PROXY_ALLOW_IPS
casefold_http_method = True
workers = MAX_WORKERS
bind = f"[{LISTEN_ADDR}]:{LISTEN_PORT}" if ":" in LISTEN_ADDR and not LISTEN_ADDR.startswith("[") else f"{LISTEN_ADDR}:{LISTEN_PORT}"
worker_class = "gthread"
threads = int(getenv("MAX_THREADS", MAX_WORKERS * 2))
max_requests = int(getenv("UI_MAX_REQUESTS", getenv("MAX_REQUESTS", "1000")))
max_requests_jitter = min(50, max_requests // 10)
graceful_timeout = 30
# A worker that reached `max_requests` leaves its event loop at once, so it stops its heartbeat while a save
# queued on CONFIG_TASKS_EXECUTOR may still be running: the interpreter waits for that thread at exit and the
# arbiter kills the worker `timeout` seconds after the last heartbeat. The default 30 s killed saves that were
# still waiting on the scheduler (the API write never happened, no error). It has to outlast the longest
# save, which is `WAIT_APPLYING_TIMEOUT` plus the write. A wedged worker is now reaped after 120 s, not 30 s.
# `post_worker_init` below keeps a `max_requests` recycle away from a running task; this budget still covers a HUP.
timeout = 120
http_protocols = "h1"  # TODO: add h2 when fixed and h3 when supported

DEBUG = getenv_bool("DEBUG")

loglevel = "debug" if DEBUG else LOG_LEVEL.lower()

if DEBUG:
    reload = True
    reload_extra_files = [
        file.as_posix()
        for file in Path(sep, "usr", "share", "bunkerweb", "ui", "app").rglob("*")
        if "__pycache__" not in file.parts and "static" not in file.parts
    ]

# Configure TLS when enabled and files provided
if UI_SSL_ENABLED and UI_SSL_CERTFILE and UI_SSL_KEYFILE:
    certfile = UI_SSL_CERTFILE
    keyfile = UI_SSL_KEYFILE
    if UI_SSL_CA_CERTS:
        ca_certs = UI_SSL_CA_CERTS


def _wait_for_api(logger, max_retries=30, delay=2):
    """Create an API client and wait for the API to be available.

    The API service may not be ready when the UI gunicorn starts. This function
    creates a BaseApiClient and retries the /ping endpoint with backoff until the
    API responds or we exhaust retries.
    """
    client = BaseApiClient(
        base_url=getenv("API_URL", "http://bw-api:5000"),
        api_token=getenv("API_TOKEN", ""),
        timeout=5,
        logger_name="UI.STARTUP",
    )
    with client.expect_errors():
        for attempt in range(max_retries):
            try:
                client.ping()
                logger.info("API connection established")
                return client
            except (ApiClientError, ApiUnavailableError):
                if attempt < max_retries - 1:
                    logger.info(f"Waiting for API... (attempt {attempt + 1}/{max_retries})")
                    sleep(delay)
    raise RuntimeError(f"Could not connect to API after {max_retries} attempts")


def _wait_for_first_config(api_client, logger, max_retries=30, delay=2) -> bool:
    """Wait until the scheduler has saved its first configuration. Returns False on timeout.

    Each worker picks its session backend from USE_REDIS when it boots. On a first start the UI
    used to boot before the scheduler had stored that setting, read the default `no` and pinned
    itself to file sessions; the next worker boot then read `yes` and switched to Redis (H18).
    `first_config_saved` is latched in the transaction that stores the global settings, so once it
    is set USE_REDIS is readable. Bounded: a scheduler that never gets there must not keep the UI
    down, and a later switch to Redis still finds the file sessions (chain_session_fallback).
    """
    for attempt in range(max_retries):
        try:
            if api_client._get("/metadata").get("metadata", {}).get("first_config_saved"):
                return True
        except (ApiClientError, ApiUnavailableError) as e:
            logger.debug(f"Could not check metadata: {e}")
        if attempt < max_retries - 1:
            logger.info(f"Waiting for the scheduler to save its first configuration... (attempt {attempt + 1}/{max_retries})")
            sleep(delay)
    return False


def ui_wants_redis_sessions(api_client, logger) -> bool:
    """Whether the UI should keep its sessions in Redis: USE_REDIS from the environment or the API.

    `UI_USE_REDIS=no` is a per-container opt-out that wins over USE_REDIS (see
    `get_redis_client` in app/routes/utils.py) and skips the API lookup.
    """
    if not getenv_bool("UI_USE_REDIS", "yes"):
        return False

    use_redis = getenv("USE_REDIS", "no").lower() == "yes"
    if not use_redis:
        try:
            settings_resp = api_client._get("/global_settings", params={"filtered_settings": ["USE_REDIS"], "global_only": "true"})
            db_config = settings_resp.get("settings", {})
            use_redis = db_config.get("USE_REDIS", "no") == "yes"
        except (ApiClientError, ApiUnavailableError) as e:
            logger.warning(f"Could not check USE_REDIS via API: {e}, defaulting to environment value")
    return use_redis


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
        UI_WORKER_TMP_DIR.mkdir(parents=True, exist_ok=True)

    ERROR_FILE.unlink(missing_ok=True)

    # Handle Docker secrets first
    docker_secrets = handle_docker_secrets()
    if docker_secrets:
        environ.update(docker_secrets)

    LOGGER = getLogger("UI")

    if docker_secrets:
        LOGGER.info(f"Loaded {len(docker_secrets)} Docker secrets")

    def set_secure_permissions(file_path: Path):
        """Set file permissions to 600 (owner read/write only)."""
        file_path.chmod(S_IRUSR | S_IWUSR)

    # * Handle Flask secret
    try:
        flask_secret = None

        # * Step 1: Load Flask secret from file
        if FLASK_SECRET_FILE.is_file():
            try:
                flask_secret = FLASK_SECRET_FILE.read_text(encoding="utf-8").strip()
                if not flask_secret:
                    raise ValueError("Secret file is empty.")
                LOGGER.info("Flask secret successfully loaded from the file.")
            except (ValueError, Exception) as e:
                LOGGER.error(f"Failed to load Flask secret from file: {e}. Falling back to environment variable or generating a new secret.")

        # * Step 2: Check environment variable if no valid file
        if not flask_secret:
            flask_secret_env = getenv("FLASK_SECRET", "").strip()
            if flask_secret_env:
                flask_secret = flask_secret_env
                LOGGER.info("Flask secret successfully loaded from the environment variable.")

        # * Step 3: Generate new secret if none found
        if not flask_secret:
            LOGGER.warning("No valid Flask secret found. Generating a new random secret...")
            flask_secret = token_hex(64)
            LOGGER.info("Generated a new Flask secret.")

        # * Step 4: Hash for change detection
        current_env_hash = sha256(flask_secret.encode("utf-8")).hexdigest()
        previous_env_hash = FLASK_SECRET_HASH_FILE.read_text(encoding="utf-8").strip() if FLASK_SECRET_HASH_FILE.is_file() else None

        # * Step 5: Compare hashes and update if necessary
        if previous_env_hash and current_env_hash == previous_env_hash:
            LOGGER.info("The FLASK_SECRET environment variable has not changed since the last restart.")
        else:
            LOGGER.warning("The FLASK_SECRET environment variable has changed or is being set for the first time.")
            with FLASK_SECRET_FILE.open("w", encoding="utf-8") as file:
                file.write(flask_secret)
            set_secure_permissions(FLASK_SECRET_FILE)

            with FLASK_SECRET_HASH_FILE.open("w", encoding="utf-8") as file:
                file.write(current_env_hash)
            set_secure_permissions(FLASK_SECRET_HASH_FILE)

        LOGGER.info("Flask secret securely stored.")
        LOGGER.info("Flask secret hash securely stored for change detection.")
    except Exception as e:
        message = f"An error occurred while handling the Flask secret: {e}"
        LOGGER.debug(format_exc())
        LOGGER.critical(message)
        ERROR_FILE.write_text(message, encoding="utf-8")
        exit(1)

    # * Handle TOTP encryption key(s)
    VALID_TOTP_ENCRYPTION_KEY_LENGTH = 43  # (generated by generate_secret())
    invalid_totp_encryption_keys = False
    try:
        totp_encryption_keys = {}

        # * Step 1: Load TOTP encryption key(s) from file
        if TOTP_ENCRYPTION_KEYS_FILE.is_file():
            try:
                totp_encryption_keys = loads(TOTP_ENCRYPTION_KEYS_FILE.read_text(encoding="utf-8"))
                if not isinstance(totp_encryption_keys, dict):
                    raise ValueError("TOTP encryption key(s) file must contain a JSON object.")
                LOGGER.info("TOTP encryption key(s) successfully loaded from the file.")
            except (JSONDecodeError, ValueError) as e:
                LOGGER.error(f"Failed to load TOTP encryption key(s) from file: {e}. Falling back to environment variable or generating new keys.")
        elif TOTP_SECRETS_FILE.is_file():
            try:
                totp_encryption_keys = loads(TOTP_SECRETS_FILE.read_text(encoding="utf-8"))
                LOGGER.info("TOTP encryption key(s) successfully loaded from the file.")
            except JSONDecodeError:
                LOGGER.error("Failed to load TOTP encryption key(s) from file. Falling back to environment or generating new secrets.")

        # * Step 2: Check environment variable if no valid file
        totp_encryption_keys_env = None
        if not totp_encryption_keys:
            totp_encryption_keys_env = getenv("TOTP_ENCRYPTION_KEYS", "").strip() or getenv("TOTP_SECRETS", "").strip()
            if totp_encryption_keys_env:
                try:
                    parsed_secrets = loads(totp_encryption_keys_env)
                    if isinstance(parsed_secrets, dict):
                        totp_encryption_keys = parsed_secrets
                    elif isinstance(parsed_secrets, list):
                        totp_encryption_keys = {f"key-{i+1}": secret for i, secret in enumerate(parsed_secrets)}  # noqa: E226
                except JSONDecodeError:
                    LOGGER.info("TOTP_ENCRYPTION_KEYS (or TOTP_SECRETS) is not valid JSON. Treating as space-separated secrets.")
                    totp_encryption_keys = {f"key-{i+1}": secret for i, secret in enumerate(totp_encryption_keys_env.split())}  # noqa: E226

        # * Step 3: Validate and clean secrets
        for key, secret in list(totp_encryption_keys.items()):
            if not isinstance(secret, str) or len(secret) != VALID_TOTP_ENCRYPTION_KEY_LENGTH:
                LOGGER.warning(f"Invalid TOTP secret for key: {key}. Secret will be excluded.")
                totp_encryption_keys.pop(key)

        env_keys_rejected = bool(totp_encryption_keys_env) and not totp_encryption_keys
        if env_keys_rejected:
            LOGGER.error(
                f"TOTP_ENCRYPTION_KEYS (or TOTP_SECRETS) is set but none of its keys is exactly {VALID_TOTP_ENCRYPTION_KEY_LENGTH} characters long, so it is ignored and random keys are used. Existing two-factor enrolments are kept but cannot be verified until the original keys are restored; a recovery code still logs in."
            )

        # * Step 4: Generate new secrets if none are valid
        if not totp_encryption_keys:
            LOGGER.warning("No valid TOTP encryption key(s) found. Generating new secure secrets...")
            totp_encryption_keys = {f"key-{i}": generate_secret() for i in range(1, 6)}
            LOGGER.info(f"Generated {len(totp_encryption_keys)} secure TOTP encryption key(s).")

        # * Step 5: Hash for change detection
        current_env_hash = sha256(dumps(totp_encryption_keys, sort_keys=True).encode("utf-8")).hexdigest()
        previous_env_hash = (
            TOTP_ENCRYPTION_HASH_FILE.read_text(encoding="utf-8").strip()
            if TOTP_ENCRYPTION_HASH_FILE.is_file()
            else TOTP_HASH_FILE.read_text(encoding="utf-8").strip() if TOTP_HASH_FILE.is_file() else None
        )

        # * Step 6: Compare hashes and update if necessary
        if previous_env_hash and current_env_hash == previous_env_hash:
            LOGGER.info("The TOTP_ENCRYPTION_KEYS (or TOTP_SECRETS) environment variable has not changed since the last restart.")
        else:
            if not totp_encryption_keys_env:
                LOGGER.warning("The TOTP_ENCRYPTION_KEYS (or TOTP_SECRETS) environment variable has changed or is being set for the first time.")
                invalid_totp_encryption_keys = True
            elif not env_keys_rejected:
                LOGGER.info("We won't reset the TOTP encryption key(s), as the TOTP_ENCRYPTION_KEYS (or TOTP_SECRETS) environment variable is set.")

            if TOTP_SECRETS_FILE.is_file():
                TOTP_SECRETS_FILE.unlink(missing_ok=True)
            if TOTP_HASH_FILE.is_file():
                TOTP_HASH_FILE.unlink(missing_ok=True)

            with TOTP_ENCRYPTION_KEYS_FILE.open("w", encoding="utf-8") as file:
                dump(totp_encryption_keys, file, indent=2)
            set_secure_permissions(TOTP_ENCRYPTION_KEYS_FILE)

            with TOTP_ENCRYPTION_HASH_FILE.open("w", encoding="utf-8") as file:
                file.write(current_env_hash)
            set_secure_permissions(TOTP_ENCRYPTION_HASH_FILE)

        LOGGER.info("TOTP encryption key(s) securely stored.")
        LOGGER.info("TOTP environment hash securely stored for change detection.")
    except Exception as e:
        message = f"An error occurred while handling TOTP encryption key(s): {e}"
        LOGGER.debug(format_exc())
        LOGGER.critical(message)
        ERROR_FILE.write_text(message, encoding="utf-8")
        exit(1)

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
        message = f"An error occurred while handling Biscuit keys: {e}"
        LOGGER.debug(format_exc())
        LOGGER.critical(message)
        ERROR_FILE.write_text(message, encoding="utf-8")
        exit(1)

    # Connect to the API service (with retry/backoff — API may not be ready yet)
    try:
        api_client = _wait_for_api(LOGGER)
    except RuntimeError as e:
        message = str(e)
        LOGGER.critical(message)
        ERROR_FILE.write_text(message, encoding="utf-8")
        exit(1)

    # Wait for the database to be initialized (via API metadata endpoint)
    current_time = datetime.now().astimezone()
    db_initialized = False
    while not db_initialized:
        if (datetime.now().astimezone() - current_time).total_seconds() > 60:
            message = "Timed out while waiting for the database to be initialized."
            LOGGER.error(message)
            ERROR_FILE.write_text(message, encoding="utf-8")
            exit(1)

        try:
            metadata_resp = api_client._get("/metadata")
            db_metadata = metadata_resp.get("metadata", {})
            if db_metadata.get("is_initialized"):
                db_initialized = True
                continue
            LOGGER.warning("Database is not initialized, retrying in 5s ...")
        except (ApiClientError, ApiUnavailableError) as e:
            LOGGER.warning(f"Could not check metadata: {e}, retrying in 5s ...")
        sleep(5)

    # NOTE: UI role bootstrapping (admin, writer, reader) is handled by the API service.
    # The API's Database.initialize() creates the default roles and permissions during
    # database initialization. No role creation is needed here.

    # Fetch the admin user via API
    ADMIN_USER = None
    current_time = datetime.now().astimezone()
    admin_fetch_done = False
    while not admin_fetch_done:
        if (datetime.now().astimezone() - current_time).total_seconds() > 60:
            message = "Timed out while waiting for the admin user."
            LOGGER.error(message)
            ERROR_FILE.write_text(message, encoding="utf-8")
            exit(1)

        try:
            resp = api_client._get("/users", params={"auth": "true"})
            ADMIN_USER = resp.get("user")
            admin_fetch_done = True
        except ApiClientError as e:
            if e.status_code == 404:
                # No admin user exists yet — that's valid, we may create one below
                ADMIN_USER = None
                admin_fetch_done = True
            else:
                LOGGER.debug(f"Couldn't get the admin user: {e}")
                sleep(1)
        except ApiUnavailableError as e:
            LOGGER.debug(f"Couldn't get the admin user: {e}")
            sleep(1)

    # The API answers in JSON, so the stored hash arrives as a str while bcrypt only speaks
    # bytes. Normalising here rather than at each use: `check_password` below raised
    # `TypeError: argument 'hashed_password': 'str' object cannot be converted to 'PyBytes'`
    # and killed the boot — on every restart of a UI that has both an admin user and
    # ADMIN_PASSWORD set, i.e. the documented setup. The comparison two lines further down
    # was quietly wrong for the same reason: bytes != str is always true.
    if ADMIN_USER and isinstance(ADMIN_USER.get("password"), str):
        ADMIN_USER["password"] = ADMIN_USER["password"].encode("utf-8")

    env_admin_username = getenv("ADMIN_USERNAME", "").strip()
    env_admin_password = getenv("ADMIN_PASSWORD", "").strip()

    if ADMIN_USER:
        if invalid_totp_encryption_keys:
            LOGGER.warning("The TOTP encryption key(s) have changed, removing admin TOTP secrets ...")
            try:
                api_client._patch(
                    f"/users/{ADMIN_USER['username']}",
                    json={
                        "password": ADMIN_USER["password"].decode("utf-8") if isinstance(ADMIN_USER["password"], bytes) else ADMIN_USER["password"],
                        "totp_secret": None,
                        "theme": ADMIN_USER.get("theme", "light"),
                        "method": ADMIN_USER.get("method", "manual"),
                        "language": ADMIN_USER.get("language", "en"),
                    },
                )
            except (ApiClientError, ApiUnavailableError) as e:
                LOGGER.error(f"Couldn't update the admin user via API: {e}")
            # the secret is gone: the credential override below must not write the old, undecryptable one back
            ADMIN_USER["totp_secret"] = None

        if env_admin_username or env_admin_password:
            override_admin_creds = getenv("OVERRIDE_ADMIN_CREDS", "no").lower() == "yes"
            if ADMIN_USER["method"] == "manual" or override_admin_creds:
                updated = False
                old_username = ADMIN_USER["username"]
                if env_admin_username and ADMIN_USER["username"] != env_admin_username:
                    ADMIN_USER["username"] = env_admin_username
                    updated = True

                if env_admin_password and is_bcrypt_hash(env_admin_password):
                    if env_admin_password.encode("utf-8") != ADMIN_USER["password"]:
                        cost = bcrypt_cost(env_admin_password)
                        if cost < MIN_BCRYPT_COST:
                            LOGGER.error(
                                f"The provided bcrypt ADMIN_PASSWORD uses cost factor {cost}, below the minimum {MIN_BCRYPT_COST}. "
                                "Refusing to store it; the admin password was not updated."
                            )
                        else:
                            if cost < RECOMMENDED_BCRYPT_COST:
                                LOGGER.warning(
                                    f"The provided bcrypt ADMIN_PASSWORD uses cost factor {cost}, below the recommended {RECOMMENDED_BCRYPT_COST}. "
                                    "Consider re-hashing with a higher cost for stronger protection against offline cracking."
                                )
                            ADMIN_USER["password"] = env_admin_password.encode("utf-8")
                            updated = True
                            LOGGER.info("ADMIN_PASSWORD provided as a bcrypt hash; storing it as-is.")
                elif env_admin_password and not check_password(env_admin_password, ADMIN_USER["password"]):
                    if password_exceeds_bcrypt_limit(env_admin_password):
                        LOGGER.warning(
                            f"The admin password is {len(env_admin_password.encode('utf-8'))} bytes, over bcrypt's "
                            f"{MAX_PASSWORD_BYTES}-byte limit. It will not be updated."
                        )
                    elif not USER_PASSWORD_RX.match(env_admin_password):
                        LOGGER.warning(
                            "The admin password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character. It will not be updated."
                        )
                    else:
                        ADMIN_USER["password"] = gen_password_hash(env_admin_password)
                        updated = True

                if updated:
                    if override_admin_creds:
                        LOGGER.warning("Overriding the admin user credentials, as the OVERRIDE_ADMIN_CREDS environment variable is set to 'yes'.")
                    try:
                        patch_payload = {
                            "password": ADMIN_USER["password"].decode("utf-8") if isinstance(ADMIN_USER["password"], bytes) else ADMIN_USER["password"],
                            "totp_secret": ADMIN_USER.get("totp_secret"),
                            "theme": ADMIN_USER.get("theme", "light"),
                            "method": "manual",
                            "language": ADMIN_USER.get("language", "en"),
                        }
                        if old_username != ADMIN_USER["username"]:
                            patch_payload["username"] = ADMIN_USER["username"]
                        api_client._patch(
                            f"/users/{old_username}",
                            json=patch_payload,
                        )
                        LOGGER.info("The admin user was updated successfully.")
                    except (ApiClientError, ApiUnavailableError) as e:
                        LOGGER.error(f"Couldn't update the admin user via API: {e}")
            else:
                LOGGER.warning("The admin user wasn't created manually. You can't change it from the environment variables.")
    elif env_admin_username and env_admin_password:
        user_name = env_admin_username or "admin"

        prehashed = is_bcrypt_hash(env_admin_password)

        if not DEBUG:
            if len(user_name) > 256:
                message = "The admin username is too long. It must be less than 256 characters."
                LOGGER.error(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)
            elif not prehashed and password_exceeds_bcrypt_limit(env_admin_password):
                message = (
                    f"The admin password is {len(env_admin_password.encode('utf-8'))} bytes, over bcrypt's "
                    f"{MAX_PASSWORD_BYTES}-byte limit. Shorten it (accented/emoji characters count as several bytes each)."
                )
                LOGGER.error(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)
            elif not prehashed and not USER_PASSWORD_RX.match(env_admin_password):
                message = "The admin password is not strong enough. It must contain at least 8 characters, including at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character."
                LOGGER.error(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)

        if prehashed:
            cost = bcrypt_cost(env_admin_password)
            if cost < MIN_BCRYPT_COST:
                message = (
                    f"The provided bcrypt ADMIN_PASSWORD uses cost factor {cost}, below the minimum {MIN_BCRYPT_COST}. "
                    "Refusing to create the admin user with a weak hash; re-hash with a higher cost."
                )
                LOGGER.critical(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)
            if cost < RECOMMENDED_BCRYPT_COST:
                LOGGER.warning(
                    f"The provided bcrypt ADMIN_PASSWORD uses cost factor {cost}, below the recommended {RECOMMENDED_BCRYPT_COST}. "
                    "Consider re-hashing with a higher cost for stronger protection against offline cracking."
                )
            LOGGER.info("ADMIN_PASSWORD provided as a bcrypt hash; storing it as-is.")
            password_hash = env_admin_password.encode("utf-8")
        else:
            password_hash = gen_password_hash(env_admin_password)

        try:
            api_client._post(
                "/users",
                json={
                    "username": user_name,
                    "password": password_hash.decode("utf-8") if isinstance(password_hash, bytes) else password_hash,
                    "roles": ["admin"],
                    "admin": True,
                    "method": "wizard",
                },
            )
            LOGGER.info(f"Admin user '{user_name}' created successfully.")
        except ApiClientError as e:
            if "already exists" not in str(e):
                message = f"Couldn't create the admin user via API: {e}"
                LOGGER.critical(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)
        except ApiUnavailableError as e:
            message = f"Couldn't create the admin user via API: {e}"
            LOGGER.critical(message)
            ERROR_FILE.write_text(message, encoding="utf-8")
            exit(1)

    latest_version = "unknown"
    try:
        latest_version = get_latest_stable_release()
    except BaseException as e:
        LOGGER.error(f"Exception while fetching latest release information: {e}")

    # Fetch readonly mode from the API
    readonly_mode = False
    try:
        readonly_mode = api_client.readonly
    except (ApiClientError, ApiUnavailableError) as e:
        LOGGER.warning(f"Could not check readonly mode via API: {e}, defaulting to False")

    UI_DATA_FILE.write_text(
        dumps(
            {
                "LATEST_VERSION": latest_version,
                # No "LATEST_VERSION_LAST_CHECK" here: this boot only ever fetches
                # LATEST_VERSION, never GITHUB_STARS or PLUGIN_CATALOG (that is
                # `update_github_metadata`'s job, gated on this key in main.py's
                # `before_request`). Stamping it "now" made that gate think a full refresh
                # had just run and suppressed it for a full hour, leaving the catalogue and
                # star count empty on every fresh boot (N-M4). Leaving the key absent falls
                # through to `before_request`'s own epoch default, so the first real request
                # triggers the full refresh right away.
                "TO_FLASH": [],
                "READONLY_MODE": readonly_mode,
            }
        ),
        encoding="utf-8",
    )
    set_secure_permissions(UI_DATA_FILE)

    if not _wait_for_first_config(api_client, LOGGER):
        LOGGER.warning("The scheduler has not saved its first configuration yet, starting anyway: the workers may pick a different session backend later")

    use_redis = ui_wants_redis_sessions(api_client, LOGGER)
    # Workers are forked from this process, recycled ones included, so one decision here keeps the pool uniform.
    environ["UI_SESSION_BACKEND"] = "redis" if use_redis else "filesystem"

    LOGGER.info(
        "UI will disconnect users that have their IP address changed during a session"
        + (" except for private IP addresses." if getenv("CHECK_PRIVATE_IP", "yes").lower() == "no" else ".")
    )

    UI_SESSIONS_CACHE.mkdir(parents=True, exist_ok=True)

    if not use_redis:
        if getenv_bool("UI_USE_REDIS", "yes"):
            LOGGER.warning("Using filesystem session backend — consider enabling Redis (USE_REDIS=yes) for better multi-worker stability")
        else:
            LOGGER.info("UI_USE_REDIS=no: the UI keeps its sessions on the local filesystem")

    if TMP_PID_FILE.is_file():
        LOGGER.info("Stopping temporary UI...")
        call(["kill", "-SIGTERM", TMP_PID_FILE.read_text().strip()])
        current_time = datetime.now().astimezone()
        while TMP_PID_FILE.is_file():
            if (datetime.now().astimezone() - current_time).total_seconds() > 60:
                message = "Timed out while waiting for the temporary UI to stop."
                LOGGER.error(message)
                ERROR_FILE.write_text(message, encoding="utf-8")
                exit(1)
            sleep(1)
        LOGGER.info("Temporary UI is stopped")

    reload_plugins()

    LOGGER.info("UI is ready")


def when_ready(server):
    HEALTH_FILE.write_text("ok", encoding="utf-8")


# Requests served past `max_requests` while a write is still in its view, before the worker is recycled anyway.
RECYCLE_HEADROOM = 100


def post_worker_init(worker):
    # gunicorn counts a request before its view runs, and a worker that reaches `max_requests` stops its heartbeat: the
    # arbiter kills it `timeout` seconds later with its unfinished tasks (a reload can take longer), and with one worker
    # nothing is served meanwhile. So its count is switched off, and the recycle is decided after a view or a task.
    from app.dependencies import CONFIG_TASKS_EXECUTOR

    worker.recycle_at, worker.max_requests = worker.max_requests, maxsize
    worker.writes = set()
    CONFIG_TASKS_EXECUTOR.on_idle = lambda: _recycle_if_due(worker)


def _recycle_if_due(worker):
    from app.dependencies import CONFIG_TASKS_EXECUTOR

    if not worker.alive or worker.nr < worker.recycle_at or CONFIG_TASKS_EXECUTOR.busy():
        return
    # A write still in its view may not have queued its task yet. Writes that always overlap would hold the recycle off for
    # ever, hence the limit: a task such a write queues then has `timeout` seconds, as after a HUP.
    if worker.writes and worker.nr < worker.recycle_at + RECYCLE_HEADROOM:
        return
    worker.log.info("Autorestarting worker, max_requests reached.")
    worker.alive = False


def pre_request(worker, req):
    if req.method not in ("GET", "HEAD", "OPTIONS"):
        worker.writes.add(id(req))


def post_request(worker, req, environ, resp):
    worker.writes.discard(id(req))
    _recycle_if_due(worker)


def post_fork(server, worker):
    """Post-fork hook for worker initialization.

    Previously disposed inherited DB connections after fork. Now that the UI
    communicates with the API service instead of the database directly, there
    are no SQLAlchemy connections to dispose.
    """
    pass


def on_exit(server):
    HEALTH_FILE.unlink(missing_ok=True)
    UI_DATA_FILE.unlink(missing_ok=True)
