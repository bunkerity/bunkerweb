from logging import (
    CRITICAL,
    DEBUG,
    ERROR,
    FileHandler,
    Formatter,
    INFO,
    NOTSET,
    WARNING,
    Logger,
    StreamHandler,
    _nameToLevel,
    addLevelName,
    basicConfig,
    getLogger as logging_getLogger,
    setLoggerClass,
)
from logging.handlers import SysLogHandler
from os import getenv, sep
from os.path import join
from re import compile as re_compile, match
from socket import SOCK_DGRAM, SOCK_STREAM
from typing import Optional, Union

LOG_FORMAT = "%(asctime)s [%(name)s] [%(process)d] [%(levelname)s] - %(message)s"
DATE_FORMAT = "[%Y-%m-%d %H:%M:%S %z]"

# Regex patterns for validation
FILE_PATH_PATTERN = r"^(/[\w\-./]+|[A-Za-z]:\\[\w\-./\\]+)$"
SYSLOG_ADDRESS_PATTERN = r"^((udp|tcp)://)?(/[\w\-./]+|([\w\-.]+|\[[\da-fA-F:.]+\])(:\d{1,5})?)$"


class BWLogger(Logger):
    """Custom logger class inheriting from the standard Logger."""

    def __init__(self, name, level=INFO):
        # SQLAlchemy children inherit DATABASE_LOG_LEVEL from their namespace logger.
        super().__init__(name, NOTSET if name.startswith("sqlalchemy.") else level)


class StripAnsiFormatter(Formatter):
    """Format log entries without ANSI escape sequences, for the file and syslog destinations."""

    ANSI_ESCAPE_RE = re_compile(r"\x1b\[[0-9;]*[a-zA-Z]")

    def format(self, record):
        return self.ANSI_ESCAPE_RE.sub("", super().format(record))


# Set the custom logger class as the default
setLoggerClass(BWLogger)

# Set the default logging level based on environment variables
default_level = _nameToLevel.get(getenv("CUSTOM_LOG_LEVEL", getenv("LOG_LEVEL", "INFO")).upper(), INFO)

env_log_types = getenv("LOG_TYPES", "stderr").split()
log_types = {}
warnings = []
file_open_failed = False

if "file" in env_log_types:
    log_file_path = getenv(
        "LOG_FILE_PATH", join(sep, "var", "log", "bunkerweb", "scheduler.log") if getenv("SCHEDULER_LOG_TO_FILE", "no") == "yes" else ""
    ).strip()
    # Reject path-traversal segments explicitly — the char-class regex below allows `..`
    # between slashes, which would let an operator set `LOG_FILE_PATH=/var/log/bunkerweb/../etc/passwd`.
    has_traversal = ".." in log_file_path.split("/")
    if not has_traversal and match(FILE_PATH_PATTERN, log_file_path):
        try:
            log_types["file"] = {
                "handler": FileHandler(log_file_path),
                "file_path": log_file_path,
            }
        except OSError as e:
            file_open_failed = True
            warnings.append(f"Failed to set up file logging to '{log_file_path}': {e}. Logs will not be written to file.")
    else:
        warnings.append(f"The log file path '{log_file_path}' is invalid. Logs will not be written to file.")

if "syslog" in env_log_types:
    syslog_address = getenv("LOG_SYSLOG_ADDRESS", "").strip()
    if match(SYSLOG_ADDRESS_PATTERN, syslog_address):
        # Parse protocol prefix if present
        socktype = None
        address = syslog_address
        if syslog_address.startswith("udp://"):
            socktype = SOCK_DGRAM
            address = syslog_address[6:]  # Remove "udp://"
        elif syslog_address.startswith("tcp://"):
            socktype = SOCK_STREAM
            address = syslog_address[6:]  # Remove "tcp://"

        # Resolve the handler address: network (host, port) or Unix socket path
        if address.startswith("["):
            host, _, port = address[1:].partition("]")
            handler_address = (host, int(port[1:]) if port else 514)
            if not port and socktype is None:
                socktype = SOCK_DGRAM
        elif ":" in address and not address.startswith("/"):
            host, port = address.rsplit(":", 1)
            handler_address = (host, int(port))
        elif not address.startswith("/"):
            # No port given and it's a hostname (not a socket path): default to UDP port 514
            if socktype is None:
                socktype = SOCK_DGRAM  # Default to UDP
            handler_address = (address, 514)
        else:
            handler_address = address

        # Building the handler can fail if the syslog target is unreachable or its hostname
        # does not resolve (Python 3.14's SysLogHandler resolves DNS eagerly in __init__).
        # Degrade gracefully to the stderr fallback below instead of crashing the process.
        try:
            log_types["syslog"] = {
                "handler": SysLogHandler(address=handler_address, socktype=socktype),
                "address": handler_address,
                "socktype": socktype,
            }
            # Set syslog ident for service differentiation
            syslog_ident = getenv("LOG_SYSLOG_TAG", "app")
            log_types["syslog"]["ident"] = f"{syslog_ident}: "
            log_types["syslog"]["handler"].ident = f"{syslog_ident}: "
        except OSError as e:
            warnings.append(f"Failed to set up syslog logging to '{syslog_address}': {e}. Logs will not be sent to syslog.")
    else:
        warnings.append(f"The syslog address '{syslog_address}' is invalid. Logs will not be sent to syslog.")

if not log_types or "stderr" in env_log_types:
    if not log_types and "stderr" not in env_log_types and not file_open_failed:
        warnings.append("No valid log types configured. Defaulting to stderr.")
    log_types["stderr"] = {"handler": StreamHandler()}

basicConfig(format=LOG_FORMAT, datefmt=DATE_FORMAT, level=default_level, handlers=[handler["handler"] for handler in log_types.values()], force=True)

# Colours are kept on stderr (docker logs); files and syslog (Web UI log viewer) get plain text
for log_type in ("file", "syslog"):
    if log_type in log_types:
        log_types[log_type]["handler"].setFormatter(StripAnsiFormatter(LOG_FORMAT, DATE_FORMAT))

# Set the default logging level for every SQLAlchemy logger.
database_default_level = _nameToLevel.get(getenv("DATABASE_LOG_LEVEL", "WARNING").upper(), WARNING)
logging_getLogger("sqlalchemy").setLevel(database_default_level)

# Suppress noisy HTTP client logs (urllib3 retry warnings, connection pool debug, requests)
for logger_name in ("urllib3", "urllib3.connectionpool", "urllib3.util.retry", "requests", "docker.utils.config", "docker.auth"):
    logging_getLogger(logger_name).setLevel(ERROR)

# Customize log level names with emojis
addLevelName(CRITICAL, "🚨")
addLevelName(DEBUG, "🐛")
addLevelName(ERROR, "❌")
addLevelName(INFO, "ℹ️ ")
addLevelName(WARNING, "⚠️ ")


def setup_logger(title: str, level: Optional[Union[str, int]] = None) -> Logger:
    """Set up and return a logger with the specified title and level."""
    title = title.upper()
    logger = logging_getLogger(title)
    level = level or default_level

    if isinstance(level, str):
        level = _nameToLevel.get(level.upper(), default_level)
    logger.setLevel(level)

    return logger


if warnings:
    logger = logging_getLogger("LOGGER_SETUP")
    for warn in warnings:
        logger.warning(warn)

getLogger = setup_logger  # Alias for easier access
