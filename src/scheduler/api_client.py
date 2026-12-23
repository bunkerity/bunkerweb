from base64 import b64decode
from time import sleep
from typing import Iterable, Optional, Tuple, Union

from base_api_client import BaseApiClient, ApiClientError, ApiUnavailableError  # type: ignore  # noqa: F401


class SchedulerApiClient(BaseApiClient):
    """API client for the Scheduler. All data access goes through the API."""

    def __init__(self, base_url: str, api_token: str, timeout: int = 30):
        super().__init__(base_url, api_token, timeout=timeout, logger_name="SCHEDULER")

    # ── Config ──────────────────────────────────────────────────────────

    def get_config(self) -> dict:
        """Get all global settings (full=true to include defaults)."""
        return self._get("/global_settings", params={"full": "true"}).get("settings", {})

    # ── Instances ───────────────────────────────────────────────────────

    def get_instances(self) -> list:
        """Get registered instances."""
        return self._get("/instances").get("instances", [])

    def update_instance(self, hostname: str, status: str) -> str:
        """Update instance status (up/down/failover). Returns empty string on success."""
        try:
            self._patch(f"/instances/{hostname}/status", json={"status": status})
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    def update_instance_endpoints(self, instances: list, port: int, server_name: str) -> str:
        """Update global endpoint defaults without replacing instance-owned state."""
        try:
            for instance in instances:
                self._patch(f"/instances/{instance['hostname']}", json={"port": port, "server_name": server_name})
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    def ping_instance(self, hostname: str) -> bool:
        """Ping a specific instance. Returns True if reachable."""
        try:
            self._get(f"/instances/{hostname}/ping")
            return True
        except (ApiClientError, ApiUnavailableError):
            return False

    def get_instance_health(self, hostname: str) -> Tuple[Optional[str], Optional[str]]:
        """Ask a specific instance what state it is in: "ok", "loading", "reloading", "needs_config" or "unreadable".

        "unreadable" means the instance could not read its own datastore: it is reachable, earns no re-push, and is not a first install.

        Return the state and optional boot marker. All states answer HTTP 200, so
        (None, None) means unreachable, like False from ping_instance.
        """
        try:
            data = self._get(f"/instances/{hostname}/health")
            boot = data.get("boot")
            return data.get("msg") or "ok", boot if isinstance(boot, str) else None
        except (ApiClientError, ApiUnavailableError):
            return None, None

    def reload_instances(self, test: bool = True) -> bool:
        """Reload all instances. Returns True on success."""
        try:
            # A busy instance is now retried instead of failed: two rounds of SWAP_WAIT_TIMEOUT (10s,
            # api.lua) + BUSY_RETRY_DELAY (2s, ApiCaller.py) = 24s, then a third attempt spending its
            # RELOAD_TIMEOUT read budget (30s, api/app/routers/instances.py) if it is not busy again --
            # ~54s worst case, not the ~35s this budget assumed (all three busy ends at 34s and 502s
            # instead). 35s is short for that, but this call has no caller anywhere in the tree today
            # (request_reload is itself uncalled) and a timeout here just maps to False, so it is a
            # latent gap, not a live one.
            self._post("/instances/reload", params={"test": str(test).lower()}, timeout=(5, 35))
            return True
        except (ApiClientError, ApiUnavailableError):
            return False

    # ── Metadata / Changes ──────────────────────────────────────────────

    def readonly_state(self) -> Optional[bool]:
        # Polled every tick, and a failed probe is "unknown": an API restart is retried by the caller,
        # so it is a warning here, not an ERROR (see get_metadata).
        with self.expect_errors():
            return super().readonly_state()

    def wait_readonly_state(self, attempts: int = 3, delay: float = 2.0, sleeper=sleep) -> Optional[bool]:
        """`readonly_state`, re-probed up to `attempts` times, `delay` seconds apart, while the answer is unknown.

        Returns True / False as soon as the API says, None when it never did within the bound. Use it where
        skipping the work on a failed probe would lose it (config saver, job dispatch) and decide at the
        call site what None means; the bound keeps a dead API from stalling the caller.
        """
        for attempt in range(max(attempts, 1)):
            if attempt:
                sleeper(delay)
            state = self.readonly_state()
            if state is not None:
                return state
        self._logger.warning(f"Could not tell whether the database is read-only: the API did not answer {attempts} read-only probes in a row")
        return None

    def get_metadata(self) -> Union[str, dict]:
        """Get all metadata. Returns dict on success, error string on failure.

        The failure comes back as a string and every caller reports or retries it itself (the poll loop
        gives up with its own ERROR after six consecutive failures), so the client logs it as a warning.
        An API restarting under a live scheduler (package upgrade, `systemctl restart bunkerweb-api`) is not an error.
        """
        try:
            with self.expect_errors():
                data = self._get("/metadata")
            return data.get("metadata", {})
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    def set_metadata(self, metadata: dict) -> str:
        """Update metadata. Returns empty string on success."""
        try:
            self._patch("/metadata", json={"data": metadata})
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    def checked_changes(self, changes: list, plugins_changes=None, value: bool = True) -> str:
        """Signal changes to checked. value=True marks flags as changed (UI/autoconf
        legacy contract); value=False clears them (scheduler after processing).
        Callers MUST pass value= explicitly to avoid drift between roles."""
        payload = {"changes": changes, "value": value}
        if plugins_changes is not None:
            payload["plugins_changes"] = sorted(plugins_changes) if isinstance(plugins_changes, (list, set)) else plugins_changes
        try:
            self._post("/system/checked-changes", json=payload)
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    # ── Custom Configs ──────────────────────────────────────────────────

    def get_custom_configs(self) -> list:
        """Get all custom configs (with payload). API renames `service_id` → `service`
        and omits `data` unless with_data=true is requested — re-normalize back to the
        scheduler-expected shape (`service_id`, `data`)."""
        configs = self._get("/configs", params={"with_data": "true"}).get("configs", [])
        for c in configs:
            if "service" in c and "service_id" not in c:
                c["service_id"] = c.pop("service")
                if c["service_id"] == "global":
                    c["service_id"] = None
            d = c.get("data", "")
            if isinstance(d, str):
                c["data"] = d.encode("utf-8")
        return configs

    def save_custom_configs(self, configs: list, method: str, changed: bool = False, *, allow_empty_manual: bool = False) -> str:
        """Bulk save custom configs. Returns empty string when the write landed.

        A non-empty return means the write was REFUSED and nothing was stored -- the caller must
        not regenerate over what is still only on disk. The advisory the database reports *after
        committing* ("Service <x> not found, please check your config") is not a refusal, so the
        API answers it 200 and it is logged here rather than handed back as an error.
        """
        try:
            payload = self._put(
                "/configs/bulk", json={"custom_configs": configs, "method": method, "changed": changed, "allow_empty_manual": allow_empty_manual}
            )
            if message := (payload or {}).get("message"):
                self._logger.warning(f"Custom configs were saved with a warning: {message}")
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    # ── Plugins ─────────────────────────────────────────────────────────

    def get_plugins(self, _type: str = "all", with_data: bool = False, only_enabled: bool = False) -> list:
        """Get plugins of the specified type. When with_data=True, API returns base64-encoded
        bytes — decode them so callers can pass directly to BytesIO/tar_open.
        ``only_enabled`` excludes disabled external/ui/pro plugins (materialization skip)."""
        params = {"type": _type, "with_data": str(with_data).lower()}
        if only_enabled:
            params["only_enabled"] = "true"
        plugins = self._get("/plugins", params=params).get("plugins", [])
        if with_data:
            for p in plugins:
                d = p.get("data")
                if isinstance(d, str):
                    try:
                        p["data"] = b64decode(d)
                    except Exception:
                        p["data"] = d.encode("utf-8")
        return plugins

    def update_external_plugins(self, plugins: list, _type: str = "external", delete_missing: bool = True, preserve_ids: Optional[Iterable[str]] = None) -> str:
        """Bulk update external/pro plugins. Returns empty string on success.

        ``preserve_ids`` names the plugins ``plugins`` leaves out on purpose, so ``delete_missing`` spares them.
        """
        body = {"plugins": plugins, "_type": _type, "delete_missing": delete_missing}
        if preserve_ids:
            body["preserve_ids"] = sorted(preserve_ids)
        try:
            self._put("/plugins/external", json=body)
            return ""
        except (ApiClientError, ApiUnavailableError) as e:
            return e.message

    # ── Cache ───────────────────────────────────────────────────────────

    def get_jobs_cache_files(self) -> list:
        """Get all job cache files."""
        return self._get("/cache").get("cache", [])

    # ── Job Dispatch ────────────────────────────────────────────────────

    def get_last_job_run(self, name: str) -> Optional[dict]:
        """Newest persisted run of a job ({success, start_date, end_date, error}), or None when it never ran or the call failed."""
        try:
            return self._get(f"/jobs/{name}/last-run").get("last_run")
        except (ApiClientError, ApiUnavailableError):
            return None

    def dispatch_jobs(self, jobs: list) -> Tuple[bool, list]:
        """Dispatch jobs to API for Celery worker execution."""
        try:
            data = self._post("/jobs/dispatch", json={"jobs": jobs})
            return True, data.get("runs", [])
        except (ApiClientError, ApiUnavailableError) as e:
            self._logger.error(f"Failed to dispatch jobs: {e.message}")
            return False, []
