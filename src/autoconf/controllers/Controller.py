#!/usr/bin/env python3

from abc import abstractmethod
from contextlib import suppress
from os import getenv
from pathlib import Path
from threading import Lock, Thread, Timer, get_ident
from time import monotonic, sleep, time
from traceback import format_exc

from Config import Config

from logger import getLogger  # type: ignore

LOCK_WATCHDOG_INTERVAL = 30
LOCK_MAX_HOLD = 600
# Seconds before a Docker or Swarm event that could not be read or applied is tried again, doubling up to the cap.
EVENT_RETRY_DELAY = 10
EVENT_RETRY_MAX_DELAY = 300


class HoldTimeLock:
    """Track progress by the holder, so unrelated watches cannot conceal a stalled apply."""

    def __init__(self):
        self._lock = Lock()
        self._last_progress_at = None
        self._owner = None

    def acquire(self, *args, **kwargs) -> bool:
        acquired = self._lock.acquire(*args, **kwargs)
        if acquired:
            self._last_progress_at = monotonic()
            self._owner = get_ident()
        return acquired

    def release(self) -> None:
        self._last_progress_at = None
        self._owner = None
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_):
        self.release()

    def progress(self) -> None:
        if self._owner == get_ident():
            self._last_progress_at = monotonic()

    def stalled_for(self) -> float:
        last_progress_at = self._last_progress_at
        return 0.0 if last_progress_at is None else monotonic() - last_progress_at


class Controller(Config):
    # A Docker or Swarm event that could not be read or written: no other event reports it. A timer of its own tries it again soon
    # (also with the settings recheck worker off), and that worker picks it up too.
    _retry_event = False
    _retry_timer = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reverse_proxy_suffix_start = 1
        self._loaded = False
        self._instances = []
        self._services = []
        self._configs = {config_type: {} for config_type in self._supported_config_types}
        self._extra_config = {}
        self._logger = getLogger(f"{self._type.upper()}-CONTROLLER")
        self._namespaces = None
        self._first_start = True
        # Set by _to_instances() when an instance exists but cannot be addressed yet (a Kubernetes pod without an IP).
        self._instances_pending = False

        # Debounce state for _run_event_loop. Both event-driven controllers batch a burst of
        # orchestrator events into one apply instead of applying once per event.
        self._pending_apply = False
        self._last_event_time = 0.0
        self._debounce_delay = 2  # seconds

        # Periodic re-check interval (seconds) for the settings recheck worker. <= 0 disables it.
        recheck_interval = getenv("AUTOCONF_SETTINGS_RECHECK_INTERVAL", "300").strip()
        if not recheck_interval.lstrip("-").isdigit():
            self._logger.warning(f"Invalid AUTOCONF_SETTINGS_RECHECK_INTERVAL value {recheck_interval!r}, defaulting to 300")
            recheck_interval = "300"
        self._settings_recheck_interval = int(recheck_interval)

        namespaces = getenv("NAMESPACES")
        if namespaces:
            self._namespaces = namespaces.strip().split()
            self._logger.info(
                "Only instances and services in the "
                + ", ".join(f"{namespace!r}" for namespace in self._namespaces)
                + f" namespace{'s' if len(self._namespaces) > 1 else ''} will be managed."
            )

    def wait(self, wait_time: int) -> list:
        all_ready = False
        while not all_ready:
            # `include_pending=False`: this loop only discovers instances, and gating a *read* on
            # the scheduler's apply flags is a deadlock rather than a safety property. On an
            # upgrade the database still names the pre-upgrade instance, which no longer answers,
            # so push-configs cannot land and the flags it would clear stay raised -- and waiting
            # on them here is exactly what stops `get_instances()` below from replacing the dead
            # address that keeps push-configs failing. Nothing is written before that gate: the
            # first write is `initial_apply()` -> `Config.apply()`, which opens with its own
            # `wait_applying()` on the same flags, unchanged.
            #
            # ponytail: that leaves the upgrade case bounded rather than solved. `wait_applying`
            # blocks on flags only this apply can clear, so it exits via its 240s give-up
            # ("proceeding anyway") -- recovery is ~240s, not immediate, and it rests on a
            # deliberately non-fatal timeout. Making that timeout fatal would restore the
            # permanent deadlock. The real fix, if 240s ever proves too slow: let the *first*
            # apply skip the pending gate for the instance write specifically, since that write
            # is what unblocks the flags everything else is waiting on.
            reason = self.have_to_wait(include_pending=False)
            if reason:
                # The reason, not "the API": only two causes can reach this line now, and one of
                # them (an uninitialised database) is not an API outage. Printing "the API" for
                # both is what made a stuck first apply look like an API outage in every
                # Kubernetes dump.
                self._logger.info(f"Waiting for {reason}, retrying in {wait_time}s ...")
                sleep(wait_time)
                continue

            try:
                self._instances = self.get_instances()
            except Exception:
                self._logger.error(f"Error while fetching instances:\n{format_exc()}")
                self._instances = []
            if not self._instances:
                self._logger.warning(f"No instance found, waiting {wait_time}s ...")
                sleep(wait_time)
                continue

            all_ready = True
            for instance in self._instances:
                if not instance["health"]:
                    self._logger.warning(f"Instance {instance['name']} is not ready, waiting {wait_time}s ...")
                    sleep(wait_time)
                    all_ready = False
                    break
        return self._instances

    @abstractmethod
    def _get_controller_instances(self):
        raise NotImplementedError

    @abstractmethod
    def _to_instances(self, controller_instance):
        raise NotImplementedError

    def get_instances(self):
        instances = []
        self._instances_pending = False
        for controller_instance in self._get_controller_instances():
            instances.extend(self._to_instances(controller_instance))

        # An instance still waiting for its address must not be replaced by stored rows: wait() would accept a dead
        # instance from before an upgrade and the scheduler would push the first configuration to it.
        if not instances and self._first_start and not self._instances_pending:
            for db_instance in self._api.get_instances(autoconf=True):
                if not any(db_instance["hostname"] == instance["hostname"] for instance in instances):
                    instances.append(db_instance)

        return instances

    @abstractmethod
    def _get_controller_services(self):
        raise NotImplementedError

    @abstractmethod
    def _to_services(self, controller_service):
        raise NotImplementedError

    def _set_autoconf_loaded(self):
        if not self._loaded:
            ret = self._api.set_metadata({"autoconf_loaded": True})
            if ret:
                self._logger.warning(f"Can't set autoconf loaded metadata to true via API: {ret}")
            else:
                self._loaded = True

    def get_services(self):
        services = []
        for controller_service in self._get_controller_services():
            try:
                services.extend(self._to_services(controller_service))
            except (LookupError, ValueError, TypeError, AttributeError) as e:
                # One malformed object must not fail every apply. Only data errors are skipped: an API or
                # network error propagates, as skipping it would read as "object gone" and delete its service.
                self._logger.error(f"Skipping {self._describe(controller_service)}, it can't be turned into a service ({type(e).__name__}: {e})")
        return services

    @staticmethod
    def _describe(controller_service) -> str:
        if isinstance(controller_service, dict):
            metadata = controller_service.get("metadata") or {}
            return f"{controller_service.get('kind', 'object')} {metadata.get('namespace', '')}/{metadata.get('name', '')}"
        metadata = getattr(controller_service, "metadata", None)
        if metadata is not None:
            return f"{getattr(metadata, 'namespace', '')}/{getattr(metadata, 'name', '')}"
        return str(getattr(controller_service, "name", controller_service))

    @abstractmethod
    def get_configs(self):
        raise NotImplementedError

    @abstractmethod
    def apply_config(self, force: bool = False):
        raise NotImplementedError

    def initial_apply(self) -> bool:
        """Force a first apply with the current cluster state (first=True)."""
        self._update_settings()
        self._instances = self.get_instances()
        self._services = self.get_services()
        configs_result = self.get_configs()
        # Kubernetes returns (extra_config, configs); others return configs.
        if isinstance(configs_result, tuple) and len(configs_result) == 2:
            self._extra_config, self._configs = configs_result
        else:
            self._configs = configs_result

        self._logger.info("Applying initial autoconf configuration ...")
        try:
            success = self.apply_config()
        except BaseException as e:
            self._logger.error(f"Exception during initial autoconf apply: {e}")
            success = False

        if success:
            self._set_autoconf_loaded()
            self._logger.info("Initial autoconf configuration applied 🚀")
        else:
            self._logger.error("Initial autoconf apply failed, scheduler may start with stale configuration")
        return success

    def _start_settings_recheck_worker(self):
        """Start the background settings recheck worker (no-op if disabled via interval <= 0)."""
        if self._settings_recheck_interval <= 0:
            self._logger.info("Settings recheck worker disabled (AUTOCONF_SETTINGS_RECHECK_INTERVAL <= 0)")
            return
        self._logger.info(f"Starting settings recheck worker (every {self._settings_recheck_interval}s)")
        Thread(target=self._settings_recheck_worker, daemon=True).start()

    def _settings_recheck_worker(self):
        """Periodically re-apply labels when the valid settings changed or an apply left work to retry.

        AUTOCONF only reacts to orchestrator events, so a PRO license becoming valid (or any other
        out-of-band settings change) would otherwise never trigger a re-evaluation of labels that
        were dropped while invalid. This worker fills that gap. It is cheap in steady state: each
        tick is a single get_plugins() read plus the signature and pending-work checks; the
        orchestrator queries and the forced apply only run when the settings set changed or work
        remains pending.
        """
        while True:
            sleep(self._settings_recheck_interval)
            try:
                with self._internal_lock:
                    self._recheck()
            except BaseException:
                self._logger.error(f"Exception in settings recheck worker:\n{format_exc()}")

    def _recheck(self):
        """One recheck, under the internal lock: re-apply when the settings changed or an apply left work to retry."""
        if self.have_to_wait():
            return
        self._update_settings()
        forced = self.settings_changed() or self.has_pending_work()
        if not forced and not self._retry_event:
            return

        self._logger.info("Available settings changed (e.g. PRO license now valid) or a configuration retry is pending, re-checking autoconf labels...")
        self._instances = self.get_instances()
        self._services = self.get_services()
        configs_result = self.get_configs()
        # Kubernetes returns (extra_config, configs); others return configs.
        if isinstance(configs_result, tuple) and len(configs_result) == 2:
            self._extra_config, self._configs = configs_result
        else:
            self._configs = configs_result

        # Re-check: the scheduler may have started applying since the first check above.
        if self.have_to_wait():
            return

        if not forced and not self.update_needed(self._instances, self._services, self._configs, self._extra_config):
            self._retry_event = False
            return

        if self.apply_config(force=forced):
            self._retry_event = False
            self._set_autoconf_loaded()
            self._logger.info("Successfully re-applied autoconf configuration after settings change 🚀")
        else:
            self._logger.error("Error while re-applying autoconf configuration after settings change")

    def _schedule_event_retry(self, lock, delay: float):
        self._logger.info(f"Trying the lost event again in {delay}s")
        self._retry_timer = Timer(delay, self._retry_lost_event, args=(lock, delay))
        self._retry_timer.daemon = True
        self._retry_timer.start()

    def _retry_lost_event(self, lock, delay: float):
        with lock:
            try:
                if self._retry_event:
                    self._recheck()
            except BaseException:
                self._logger.error(f"Exception while trying a lost event again:\n{format_exc()}")
            # Decided under the lock, like the start in the event loop: one timer at a time, and none left unstarted.
            if self._retry_event:
                self._schedule_event_retry(lock, min(delay * 2, EVENT_RETRY_MAX_DELAY))
            else:
                self._retry_timer = None

    def _run_event_loop(self, *, events, process_event, label: str, lock, error_suffix: str = ""):
        """Debounce a stream of orchestrator events, then apply the whole batch once it goes quiet.

        `DockerController` and `SwarmController` each carried their own copy of this loop. The two
        were identical bar the word they log, the stream they read and the filter they apply, so a
        fix landing in one silently left the other behind -- which is the divergence this method
        exists to close, not a tidiness exercise.

        `events` is a **factory**, not an iterator: after the stream raises, the loop has to open a
        new one. Passing an already-built iterator would retry against an exhausted stream forever.
        """
        listening_logged = True
        while True:
            locked = False
            error = False
            applied = False
            try:
                for event in events():
                    applied = False
                    lock.acquire()
                    locked = True
                    if not process_event(event):
                        lock.release()
                        locked = False
                        continue
                    self._first_start = False

                    # Mark event received and update time
                    self._pending_apply = True
                    self._last_event_time = time()
                    lock.release()
                    locked = False

                    # Wait for debounce period
                    while (time() - self._last_event_time) < self._debounce_delay:
                        sleep(0.1)

                    # Debounce period passed, try to apply
                    lock.acquire()
                    locked = True

                    # Check if another event updated the time while we were waiting
                    if (time() - self._last_event_time) < self._debounce_delay:
                        lock.release()
                        locked = False
                        continue

                    if not self._pending_apply:
                        lock.release()
                        locked = False
                        continue

                    self._pending_apply = False

                    try:
                        to_apply = False
                        with self._api.expect_errors():
                            while not applied:
                                waiting = self.have_to_wait()
                                self._update_settings()
                                self._instances = self.get_instances()
                                self._services = self.get_services()
                                self._configs = self.get_configs()

                                if not to_apply and not self.update_needed(self._instances, self._services, configs=self._configs):
                                    if locked:
                                        lock.release()
                                        locked = False
                                    self._retry_event = False
                                    applied = True
                                    continue

                                to_apply = True
                                listening_logged = False
                                if waiting:
                                    sleep(1)
                                    continue

                                self._logger.info(f"Batched {label} event(s), deploying configuration...")
                                self._retry_event = not self.apply_config()
                                if self._retry_event:
                                    self._logger.error("Error while deploying new configuration")
                                else:
                                    self._logger.info("Successfully deployed new configuration 🚀")
                                    self._set_autoconf_loaded()
                                applied = True
                    except BaseException:
                        self._retry_event = True
                        self._logger.error(f"Exception while processing {label} event{error_suffix} :\n{format_exc()}")
                    finally:
                        if applied and not listening_logged:
                            self._logger.info(f"Listening for {label} events ...")
                            listening_logged = True

                    # Still under the lock here: both ways of raising the flag keep it held.
                    if self._retry_event and self._retry_timer is None:
                        self._schedule_event_retry(lock, EVENT_RETRY_DELAY)

                    if locked:
                        lock.release()
                        locked = False
            # Typed rather than bare: a bare `except:` here swallowed KeyboardInterrupt and
            # SystemExit, so the loop kept running through a shutdown signal.
            except Exception:
                self._logger.error(f"Exception while reading {label} event{error_suffix} :\n{format_exc()}")
                error = True
            finally:
                if locked:
                    with suppress(BaseException):
                        lock.release()
                    locked = False
                if error:
                    self._logger.warning("Got exception, retrying in 10 seconds ...")
                    sleep(10)

    def _check_lock_hold(self, healthy_path: Path) -> bool:
        stalled = self._internal_lock.stalled_for()
        if stalled <= LOCK_MAX_HOLD:
            return False
        if healthy_path.exists():
            self._logger.error(f"The internal lock holder has made no progress for {int(stalled)}s: marking autoconf unhealthy")
            with suppress(OSError):
                healthy_path.unlink(missing_ok=True)
        return True

    def _lock_watchdog(self, healthy_path: Path) -> None:
        while True:
            sleep(LOCK_WATCHDOG_INTERVAL)
            self._check_lock_hold(healthy_path)

    def _start_lock_watchdog(self, healthy_path: Path) -> None:
        Thread(target=self._lock_watchdog, args=(healthy_path,), daemon=True).start()

    @abstractmethod
    def process_events(self):
        raise NotImplementedError

    def _is_service_present(self, server_name):
        if not isinstance(server_name, str):
            return False

        normalized_server_name = server_name.strip().split(" ")[0]
        if not normalized_server_name:
            return False

        for service in self._services:
            service_name = service.get("SERVER_NAME", "")
            if not service_name:
                continue
            if normalized_server_name == service_name.strip().split(" ")[0]:
                return True

        db_services = self._api.get_services()
        for service in db_services:
            db_service_name = service.get("id", "")
            if normalized_server_name == db_service_name:
                return True

        return False
