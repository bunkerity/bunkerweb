from urllib.parse import quote

from requests.exceptions import ConnectionError as RequestsConnectionError, Timeout

from ApiCaller import BUSY_ATTEMPTS, BUSY_RETRY_DELAY  # type: ignore
from base_api_client import ApiClientError, ApiUnavailableError, BaseApiClient  # type: ignore  # noqa: F401
from job_env import MAX_RELOAD_READ_TIMEOUT  # type: ignore

# Re-export for backwards compatibility — other UI modules import these from here
__all__ = ["ApiClient", "ApiClientError", "ApiUnavailableError"]

# The API declares up to MAX_RELOAD_READ_TIMEOUT to the instance and sends the reload through ApiCaller, which sends it again
# while the instance answers that it is busy: that is the longest a reload can take there. The client waits 5 s longer.
# Reloads run in the UI's task executor, so no browser request is held for this long.
RELOAD_READ_TIMEOUT = BUSY_ATTEMPTS * MAX_RELOAD_READ_TIMEOUT + (BUSY_ATTEMPTS - 1) * BUSY_RETRY_DELAY + 5


def _user(username: str) -> str:
    """A username as one path segment, decoded by the API's users router: ``~`` and ``/`` are escaped as in a JSON Pointer. So are
    ``.`` and ``..``, which the HTTP library would collapse, and the name of the one static route under ``/users``."""
    escaped = username.replace("~", "~0").replace("/", "~1")
    if username in (".", "..", "webauthn-credentials"):
        escaped = escaped.replace(".", "~2").replace("-", "~3")
    return quote(escaped, safe="")


class ApiClient(BaseApiClient):
    def __init__(self, base_url: str, api_token: str, timeout=(3, 10)):
        super().__init__(base_url, api_token, timeout=timeout, logger_name="UI")

    def call_extension(self, method: str, path: str, json=None, params=None):
        """A plugin router route. ``path`` is checked and encoded by ``PluginApi.call_extension``, the only intended caller."""
        kwargs = {key: value for key, value in (("json", json), ("params", params)) if value is not None}
        return self._request(method, path, **kwargs)

    def checked_changes(self, changes, plugins_changes=None, value=False):
        """Mark changes as checked/pending."""
        payload = {"changes": changes, "value": value}
        if plugins_changes is not None:
            payload["plugins_changes"] = plugins_changes
        return self._post("/system/checked-changes", json=payload)

    # ── Global Settings ─────────────────────────────────────────────────

    def get_global_settings(self, full=False, methods=False, with_drafts=False, filtered_settings=None, global_only=True, with_setting_drafts=False):
        params = {}
        if full:
            params["full"] = "true"
        if methods:
            params["methods"] = "true"
        if with_drafts:
            params["with_drafts"] = "true"
        if filtered_settings:
            params["filtered_settings"] = list(filtered_settings)
        if not global_only:
            params["global_only"] = "false"
        if with_setting_drafts:
            params["with_setting_drafts"] = "true"
        return self._get("/global_settings", params=params).get("settings", {})

    def update_global_settings(self, settings: dict):
        return self._patch("/global_settings", json=settings)

    # ── Metrics / Reports ───────────────────────────────────────────────

    def get_metrics_requests(
        self,
        *,
        start=0,
        length=10,
        search="",
        order_column="date",
        order_dir="desc",
        search_panes="",
        count_only=False,
        include_pane_counts=True,
    ):
        """Query persisted blocked-request reports (DB-backed) from the central API."""
        params = {
            "start": start,
            "length": length,
            "search": search,
            "order_column": order_column,
            "order_dir": order_dir,
            "search_panes": search_panes,
            "count_only": "true" if count_only else "false",
            "include_pane_counts": "true" if include_pane_counts else "false",
        }
        return self._get("/metrics/requests", params=params)

    def get_metrics_timeseries(self, *, start: int, end: int, bucket: str = "hour", search_panes: str = ""):
        return self._get("/metrics/requests/timeseries", params={"start": start, "end": end, "bucket": bucket, "search_panes": search_panes})

    def get_metrics_request_data(self, request_id: str, *, instance_hostname: str | None = None):
        params = {"instance_hostname": instance_hostname} if instance_hostname else {}
        return self._get(f"/metrics/requests/{quote(request_id, safe='')}/data", params=params).get("data")

    def get_metrics_top_offenders(self, *, start: int, end: int, limit: int = 10, search_panes: str = ""):
        return self._get("/metrics/requests/top-offenders", params={"start": start, "end": end, "limit": limit, "search_panes": search_panes})

    def get_metrics_top_rules(self, *, start: int, end: int, limit: int = 10):
        return self._get("/metrics/requests/top-rules", params={"start": start, "end": end, "limit": limit})

    def get_threatmap(self, *, start: int, end: int, limit: int = 50, facet_limit: int = 25, search_panes: str = ""):
        """Map fill, top panels, TODAY count and the ticker feed for ``[start, end)``, in one call."""
        return self._get(
            "/metrics/threatmap",
            params={"start": start, "end": end, "limit": limit, "facet_limit": facet_limit, "search_panes": search_panes},
        )

    def get_metrics_timings(self):
        """Per-plugin, per-phase durations. Not DB-backed: the API fans out to the instances,
        so this answers 503 when none of them reported rather than returning an empty table."""
        return self._get("/metrics/timings")

    # ── Instances ───────────────────────────────────────────────────────

    def get_instances(self):
        return self._get("/instances").get("instances", [])

    def get_instance(self, hostname):
        data = self._get(f"/instances/{hostname}")
        return data.get("instance", data)

    def create_instance(self, **kwargs):
        return self._post("/instances", json=kwargs)

    def update_instance(self, hostname, **kwargs):
        return self._patch(f"/instances/{hostname}", json=kwargs)

    def delete_instance(self, hostname):
        return self._delete(f"/instances/{hostname}")

    def delete_instances(self, hostnames):
        return self._delete("/instances", json={"instances": list(hostnames)})

    def enroll_instance(self, hostname, ttl_seconds=None):
        """Issue a single-use enrollment code. The code is in the response and nowhere else."""
        return self._post(f"/instances/{hostname}/enroll", json={"ttl_seconds": ttl_seconds} if ttl_seconds else {})

    def rotate_instance_credential(self, hostname):
        return self._post(f"/instances/{hostname}/rotate")

    def revoke_instance_credential(self, hostname):
        return self._post(f"/instances/{hostname}/revoke")

    def ping_instances(self):
        return self._get("/instances/ping")

    def reload_instances(self):
        return self._post("/instances/reload", timeout=(5, RELOAD_READ_TIMEOUT), retry=False)

    def reload_instance(self, hostname, *, test=True):
        """Reload one instance through the API, which records the verdict for the failover banner.

        The read budget covers the instance's `nginx -t` + swap and the API's own busy retries
        (`RELOAD_READ_TIMEOUT`), and the HTTP session never retries it: a reload the API already
        forwarded must not be sent twice.
        """
        return self._post(f"/instances/{hostname}/reload", params={"test": "true" if test else "false"}, timeout=(5, RELOAD_READ_TIMEOUT), retry=False)

    def stop_instances(self):
        return self._post("/instances/stop")

    # ── Bans ────────────────────────────────────────────────────────────

    def get_bans(self):
        """Durable ban list from the database. ``GET /bans/instances`` is the runtime view of what
        each instance is enforcing right now — not what the operator decided."""
        return (self._get("/bans") or {}).get("data", [])

    def get_bans_timeseries(self, *, start: int, end: int, bucket: str = "hour"):
        """Active bans per interval over ``[start, end)`` — occupancy, not creations (the table
        keeps one row per ``(ip, scope, service)`` and a re-ban rewrites its ``created_at``)."""
        return self._get("/bans/timeseries", params={"start": start, "end": end, "bucket": bucket})

    def ban(self, bans: list):
        return self._post("/bans/ban", json=bans)

    def unban(self, unbans: list):
        return self._post("/bans/unban", json=unbans)

    def get_instance_bans(self):
        """Runtime view: ``{hostname: {"data": [ban rows]}}``, what each instance enforces right now."""
        return self._get("/bans/instances")

    # Statuses of ``POST /bans/unban`` that carry a result the caller needs: 409 the preview of a CrowdSec
    # ban, 502 the per-item ``results``, 403 a refused permission. ``_request`` raises on all but 200 and
    # keeps only the message, so these four are read here, body included.
    _UNBAN_RESULT_STATUSES = (200, 403, 409, 502)

    def unban_crowdsec(self, unbans: list) -> tuple[int, dict]:
        """``POST /bans/unban`` returning ``(status, body)`` for the statuses that carry a result.

        A CrowdSec unban deletes decisions on the engine, then refreshes it, then removes the ban on every
        instance: it outlives the usual read budget, and a repeated request would redo the deletions, so
        the session never retries it.
        """
        try:
            resp = self._no_retry_session.request("POST", f"{self.base_url}/bans/unban", json=unbans, timeout=(5, 100))
        except (RequestsConnectionError, Timeout) as e:
            raise ApiUnavailableError(f"Cannot reach API at {self.base_url}: {e}") from e
        try:
            body = resp.json()
        except Exception:
            body = {}
        if resp.status_code in self._UNBAN_RESULT_STATUSES:
            return resp.status_code, body if isinstance(body, dict) else {}
        detail = (body.get("message") or body.get("msg") or body.get("detail")) if isinstance(body, dict) else None
        message = detail if isinstance(detail, str) and detail else f"HTTP {resp.status_code}"
        if resp.status_code >= 500:
            raise ApiUnavailableError(f"API returned {resp.status_code}: {message}")
        raise ApiClientError(message, status_code=resp.status_code)

    # ── CrowdSec ───────────────────────────────────────────────────────

    def get_crowdsec_connections(self) -> dict:
        return self._get("/crowdsec")

    def get_crowdsec_decisions(
        self,
        connection_id: str,
        *,
        ip: str = "",
        origin: str = "",
        scenario: str = "",
        offset: int = 0,
        limit: int = 50,
    ) -> dict:
        connection = quote(connection_id, safe="")
        return self._get(
            f"/crowdsec/{connection}/decisions",
            params={"ip": ip, "origin": origin, "scenario": scenario, "offset": offset, "limit": limit},
        )

    def get_crowdsec_alerts(self, connection_id: str, alert_id: int) -> dict:
        connection = quote(connection_id, safe="")
        return self._get(f"/crowdsec/{connection}/alerts/{alert_id}")

    def get_crowdsec_investigation(self, connection_id: str, ip: str) -> dict:
        connection = quote(connection_id, safe="")
        return self._get(f"/crowdsec/{connection}/ips/{quote(ip, safe='')}")

    def get_crowdsec_allowlists(self, connection_id: str, *, offset: int = 0, limit: int = 50) -> dict:
        connection = quote(connection_id, safe="")
        return self._get(f"/crowdsec/{connection}/allowlists", params={"offset": offset, "limit": limit})

    def check_crowdsec_allowlist(self, connection_id: str, ip: str) -> dict:
        connection = quote(connection_id, safe="")
        return self._get(f"/crowdsec/{connection}/allowlists/check", params={"ip": ip})

    def remove_crowdsec_decision(self, connection_id: str, decision_id: int, selection: dict) -> dict:
        connection = quote(connection_id, safe="")
        return self._request(
            "DELETE",
            f"/crowdsec/{connection}/decisions/{decision_id}",
            json=selection,
            retry=False,
        )

    # ── Cache ───────────────────────────────────────────────────────────

    def get_cache_files(self, service=None, plugin=None, job_name=None, with_data=False):
        params = {}
        if service:
            params["service"] = service
        if plugin:
            params["plugin"] = plugin
        if job_name:
            params["job_name"] = job_name
        if with_data:
            params["with_data"] = "true"
        return self._get("/cache", params=params).get("cache", [])

    def get_cache_file(self, service, plugin, job, filename, download=False):
        params = {"download": "true"} if download else {}
        path = f"/cache/{service or 'global'}/{plugin}/{job}/{filename}"
        if download:
            return self._raw_request("GET", path, params=params)
        return self._get(path, params=params)

    def delete_cache_files(self, cache_files: list, include_sensitive: bool = False):
        return self._delete("/cache", json={"cache_files": cache_files, "include_sensitive": include_sensitive})

    def delete_cache_file(self, service, plugin, job, filename):
        path = f"/cache/{service or 'global'}/{plugin}/{job}/{filename}"
        return self._delete(path)

    # ── Web cache (proxy_cache) ─────────────────────────────────────────

    def get_web_cache_status(self):
        return self._get("/web-cache/status")

    def get_web_cache_metrics(self):
        return self._get("/web-cache/metrics")

    def purge_web_cache(self, scope="all", urls=None):
        payload = {"scope": scope}
        if urls:
            payload["urls"] = urls
        return self._post("/web-cache/purge", json=payload)

    # ── Jobs ────────────────────────────────────────────────────────────

    def get_jobs(self):
        return self._get("/jobs").get("jobs", [])

    def get_last_job_run(self, name):
        return self._get(f"/jobs/{name}/last-run").get("last_run")

    def run_jobs(self, jobs: list):
        return self._post("/jobs/run", json={"jobs": jobs})

    # ── Services ────────────────────────────────────────────────────────

    def get_services(self, with_drafts=True):
        params = {}
        if with_drafts:
            params["with_drafts"] = "true"
        return self._get("/services", params=params).get("services", [])

    def get_service(self, service_id, full=False, methods=True, with_drafts=True, with_setting_drafts=False):
        params = {}
        if full:
            params["full"] = "true"
        if not methods:
            params["methods"] = "false"
        if with_drafts:
            params["with_drafts"] = "true"
        if with_setting_drafts:
            params["with_setting_drafts"] = "true"
        data = self._get(f"/services/{service_id}", params=params)
        return data.get("config", data)

    # `method="ui"`: what is created here was created in the web UI (the API keeps it for the UI's own credential).
    def create_service(self, server_name, variables=None, is_draft=None):
        payload = {"server_name": server_name, "method": "ui"}
        if variables is not None:
            payload["variables"] = variables
        if is_draft is not None:
            payload["is_draft"] = is_draft
        return self._post("/services", json=payload)

    def update_service(self, service_id, **kwargs):
        return self._patch(f"/services/{service_id}", json=kwargs | {"method": "ui"})

    def delete_service(self, service_id):
        return self._delete(f"/services/{service_id}")

    def convert_service(self, service_id, convert_to=None, mode=None):
        """Draft/online status and/or service mode -- two independent axes on one endpoint.

        `mode` is additive: the existing two-argument call shape produces exactly the request it
        produced before, because the parameter is only sent when it is given.
        """
        params = {}
        if convert_to is not None:
            params["convert_to"] = convert_to
        if mode is not None:
            params["mode"] = mode
        return self._post(f"/services/{service_id}/convert", params=params)

    def get_redirect_candidates(self):
        """Standard services that would qualify as `redirect_only`, with the reasons they do not.

        Read-only and memoised with every other GET for the span of one request, so the services
        page pays for it once however many rows it renders.
        """
        return self._get("/services/redirect-candidates").get("candidates", [])

    # Resource groups

    def get_resource_groups(self, include_usage=False):
        params = {"include_usage": "true"} if include_usage else {}
        return self._get("/resource_groups", params=params).get("resource_groups", {})

    def get_resource_group(self, group_id):
        data = self._get(f"/resource_groups/{group_id}")
        return data.get("resource_group", data)

    def get_resource_group_references(self, group_id):
        return self._get(f"/resource_groups/{group_id}/references").get("references", [])

    def create_resource_group(self, group_id, name, description="", entries=None):
        return self._post(
            "/resource_groups",
            json={"id": group_id, "name": name, "description": description, "entries": list(entries or []), "method": "ui"},
        )

    def update_resource_group(self, group_id, **kwargs):
        return self._patch(f"/resource_groups/{group_id}", json=kwargs)

    def delete_resource_group(self, group_id):
        return self._delete(f"/resource_groups/{group_id}")

    def clone_resource_group(self, group_id, new_id, name):
        return self._post(f"/resource_groups/{group_id}/clone", json={"id": new_id, "name": name})

    # Certificates

    def get_certificates(self, search="", source="", status="", service_id="", offset=0, limit=500):
        params = {"offset": offset, "limit": limit}
        for key, value in (("search", search), ("source", source), ("status", status), ("service_id", service_id)):
            if value:
                params[key] = value
        return self._get("/certificates", params=params)

    def get_certificate(self, certificate_id):
        data = self._get(f"/certificates/{certificate_id}")
        return data.get("certificate", data)

    def get_certificate_sources(self):
        return self._get("/certificates/sources").get("sources", {})

    def get_letsencrypt_orphans(self):
        return self._get("/letsencrypt/certificates/orphans").get("orphans", [])

    def create_certificate(self, **kwargs):
        payload = kwargs.copy()
        source = payload.pop("source", "")
        if source == "selfsigned":
            return self._post("/selfsigned/certificates", json=payload)
        if source == "letsencrypt":
            return self._post("/letsencrypt/certificates", json={"service_ids": payload.get("service_ids", [])})
        raise ValueError(f"Unsupported certificate source: {source or 'missing'}")

    def update_certificate(self, certificate_id, **kwargs):
        return self._patch(f"/certificates/{certificate_id}", json=kwargs)

    def upload_certificate(self, certificate, private_key, **kwargs):
        return self._request(
            "POST",
            "/customcert/certificates/upload",
            files={"certificate": certificate, "private_key": private_key},
            data=kwargs,
            headers={"Content-Type": None},
        )

    def attach_certificate(self, certificate_id, service_id, primary=True):
        return self._post(f"/certificates/{certificate_id}/attachments", json={"service_id": service_id, "primary": primary})

    def detach_certificate(self, certificate_id, service_id):
        return self._delete(f"/certificates/{certificate_id}/attachments/{service_id}")

    def renew_certificate(self, certificate_id, source, valid_days=365):
        if source != "selfsigned":
            raise ValueError(f"Certificate source {source!r} does not support targeted renewal")
        return self._post(f"/selfsigned/certificates/{certificate_id}/renew", json={"valid_days": valid_days})

    def renew_due_certificates(self):
        provider_results = []
        provider_errors = []
        first_error = None
        for source, path in (
            ("selfsigned", "/selfsigned/certificates/renew-due"),
            ("letsencrypt", "/letsencrypt/certificates/renew-due"),
        ):
            try:
                provider_results.append(self._post(path))
            except (ApiClientError, ApiUnavailableError) as exc:
                first_error = first_error or exc
                provider_errors.append({"source": source, "status": "error", "message": str(exc)})
        if not provider_results:
            raise first_error
        messages = [result.get("message", "") for result in provider_results if result.get("message")]
        messages.extend(f"{error['source']}: {error['message']}" for error in provider_errors)
        return {
            "status": "partial" if provider_errors or any(result.get("status") == "partial" for result in provider_results) else "success",
            "total_due": sum(result.get("total_due", 0) for result in provider_results),
            "results": [item for result in provider_results for item in result.get("results", [])] + provider_errors,
            "message": " ".join(messages),
        }

    def delete_certificate(self, certificate_id):
        return self._delete(f"/certificates/{certificate_id}")

    def download_certificate(self, certificate_id, part="chain"):
        return self._raw_request("GET", f"/certificates/{certificate_id}/download", params={"part": part})

    # Redirects

    def get_redirects(self, search="", service_id="", offset=0, limit=500):
        params = {"offset": offset, "limit": limit}
        for key, value in (("search", search), ("service_id", service_id)):
            if value:
                params[key] = value
        return self._get("/redirects", params=params)

    def get_redirect(self, redirect_id):
        data = self._get(f"/redirects/{redirect_id}")
        return data.get("redirect", data)

    def create_redirect(self, **kwargs):
        return self._post("/redirects", json=kwargs)

    def update_redirect(self, redirect_id, **kwargs):
        return self._patch(f"/redirects/{redirect_id}", json=kwargs)

    def delete_redirect(self, redirect_id):
        return self._delete(f"/redirects/{redirect_id}")

    def attach_redirect(self, redirect_id, service_id):
        return self._post(f"/redirects/{redirect_id}/attachments", json={"service_id": service_id})

    def detach_redirect(self, redirect_id, service_id):
        return self._delete(f"/redirects/{redirect_id}/attachments/{service_id}")

    # Security workflows

    def get_workflows(self, search="", service_id="", offset=0, limit=500):
        params = {"offset": offset, "limit": limit}
        for key, value in (("search", search), ("service_id", service_id)):
            if value:
                params[key] = value
        return self._get("/workflows", params=params)

    def get_workflow(self, workflow_id):
        data = self._get(f"/workflows/{workflow_id}")
        return data.get("workflow", data)

    def get_workflow_definition(self, workflow_id):
        return self._get(f"/workflows/{workflow_id}/definition")

    def save_workflow_definition(self, workflow_id, definition):
        return self._put(f"/workflows/{workflow_id}/definition", json={"definition": definition})

    def test_workflow(self, workflow_id, payload):
        return self._post(f"/workflows/{workflow_id}/test", json=payload)

    def validate_workflow(self, definition, workflow_id="", service_ids=None):
        payload = {"definition": definition, "workflow_id": workflow_id}
        if service_ids is not None:
            payload["service_ids"] = service_ids
        return self._post("/workflows/validate", json=payload)

    def create_workflow(self, **kwargs):
        return self._post("/workflows", json=kwargs)

    def update_workflow(self, workflow_id, **kwargs):
        return self._patch(f"/workflows/{workflow_id}", json=kwargs)

    def clone_workflow(self, workflow_id, name):
        return self._post(f"/workflows/{workflow_id}/clone", json={"name": name})

    def delete_workflow(self, workflow_id):
        return self._delete(f"/workflows/{workflow_id}")

    def attach_workflow(self, workflow_id, service_id):
        return self._post(f"/workflows/{workflow_id}/attachments", json={"service_id": service_id})

    def detach_workflow(self, workflow_id, service_id):
        return self._delete(f"/workflows/{workflow_id}/attachments/{service_id}")

    # Upstreams

    def get_upstreams(self, search="", service_id="", offset=0, limit=500):
        params = {"offset": offset, "limit": limit}
        for key, value in (("search", search), ("service_id", service_id)):
            if value:
                params[key] = value
        return self._get("/upstreams", params=params)

    def get_upstream(self, upstream_id):
        data = self._get(f"/upstreams/{upstream_id}")
        return data.get("upstream", data)

    def create_upstream(self, **kwargs):
        return self._post("/upstreams", json=kwargs)

    def update_upstream(self, upstream_id, **kwargs):
        return self._patch(f"/upstreams/{upstream_id}", json=kwargs)

    def delete_upstream(self, upstream_id):
        return self._delete(f"/upstreams/{upstream_id}")

    def attach_upstream(self, upstream_id, service_id, match_path="/"):
        return self._post(f"/upstreams/{upstream_id}/attachments", json={"service_id": service_id, "match_path": match_path})

    def detach_upstream(self, upstream_id, service_id, match_path=""):
        params = {"match_path": match_path} if match_path else None
        return self._delete(f"/upstreams/{upstream_id}/attachments/{service_id}", params=params)

    # ── Configs ─────────────────────────────────────────────────────────

    def get_configs(self, service=None, type=None, with_drafts=True, with_data=False):
        params = {}
        if service:
            params["service"] = service
        if type:
            params["type"] = type
        if with_drafts:
            params["with_drafts"] = "true"
        if with_data:
            params["with_data"] = "true"
        return self._get("/configs", params=params).get("configs", [])

    def get_config_item(self, service, type, name, with_data=True):
        """Returns None on 404 rather than raising: every caller checks ``if not
        db_config`` for the not-found case, which used to be dead code because the
        underlying ApiClientError escaped uncaught first."""
        params = {"with_data": "true"} if with_data else {}
        try:
            data = self._get(f"/configs/{service or 'global'}/{type}/{name}", params=params)
        except ApiClientError as e:
            if e.status_code == 404:
                return None
            raise
        return data.get("config", data)

    def create_config(self, **kwargs):
        return self._post("/configs", json=kwargs | {"method": "ui"})

    def update_config(self, service, type, name, body=None, **kwargs):
        # The kwargs form is a CONTENT edit, never a move, so it has to restate the service the
        # config already belongs to. `service` travels in the URL only; the API reads the new scope
        # from the BODY, and an absent `service` there means "global" (`api/app/schemas.py:253-263`),
        # so omitting it re-scoped the config to global on save -- injecting a per-service snippet
        # into every server block. Callers that deliberately MOVE a config pass an explicit `body`
        # (`routes/configs.py`'s `configs_edit`) and are untouched by this.
        return self._patch(f"/configs/{service or 'global'}/{type}/{name}", json=body if body is not None else {"service": service} | kwargs)

    def delete_configs(self, configs: list):
        return self._delete("/configs", json={"configs": configs})

    def delete_config(self, service, type, name):
        return self._delete(f"/configs/{service or 'global'}/{type}/{name}")

    def bulk_save_configs(self, custom_configs, method, changed=True, services=None):
        body = {"custom_configs": list(custom_configs), "method": method, "changed": changed}
        if services is not None:
            body["services"] = sorted(services)
        return self._put("/configs/bulk", json=body)

    # ── Plugins ─────────────────────────────────────────────────────────

    def get_plugins(self, type="all", with_data=False, only_enabled=False, with_settings=True):
        params = {"type": type}
        if with_data:
            params["with_data"] = "true"
        if only_enabled:
            params["only_enabled"] = "true"
        if not with_settings:
            params["with_settings"] = "false"
        plugins = self._get("/plugins", params=params).get("plugins", [])
        if with_data:
            from base64 import b64decode

            for plugin in plugins:
                if isinstance(plugin.get("data"), str):
                    plugin["data"] = b64decode(plugin["data"])
        return plugins

    def delete_plugin(self, plugin_id):
        return self._delete(f"/plugins/{plugin_id}")

    def set_plugin_enabled(self, plugin_id, enabled):
        return self._patch(f"/plugins/{plugin_id}", json={"enabled": bool(enabled)})

    def upload_plugins(self, files, method="ui", replace=False):
        # files should be a list of (filename, file_obj) tuples
        # Remove Content-Type header for multipart upload
        # `replace` overwrites an existing ui/ui plugin of the same id (the catalogue update).
        data = {"method": method} | ({"replace": "true"} if replace else {})
        resp = self._request("POST", "/plugins/upload", files=files, data=data, headers={"Content-Type": None})
        return resp

    def get_plugin_page(self, plugin_id):
        resp = self._raw_request("GET", f"/plugins/{plugin_id}/page")
        return resp.content

    def get_plugin_icon(self, plugin_id):
        """Fetch a plugin's shipped icon bytes + content type from the API (browsers can't auth
        to the API directly, so the UI proxies this). Returns ``(bytes, content_type)``."""
        resp = self._raw_request("GET", f"/plugins/{plugin_id}/icon")
        return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

    # ── Users ───────────────────────────────────────────────────────────

    def create_user(self, username, password, **kwargs):
        return self._post("/users", json={"username": username, "password": password} | kwargs)

    def get_user(self, username):
        data = self._get(f"/users/{_user(username)}")
        return data.get("user", data)

    def update_user(self, username, **kwargs):
        return self._patch(f"/users/{_user(username)}", json=kwargs)

    def get_user_sessions(self, username, current_session_id=None):
        params = {}
        if current_session_id:
            params["current_session_id"] = current_session_id
        return self._get(f"/users/{_user(username)}/sessions", params=params).get("sessions", [])

    def delete_user_sessions(self, username, keep_session_id=None):
        params = {}
        if keep_session_id is not None:
            params["keep_session_id"] = keep_session_id
        return self._delete(f"/users/{_user(username)}/sessions", params=params)

    def delete_user_session(self, username, session_id):
        return self._delete(f"/users/{_user(username)}/sessions/{session_id}")

    def mark_user_login(self, username, ip, user_agent):
        return self._post(f"/users/{_user(username)}/login", json={"ip": ip, "user_agent": user_agent}).get("session_id")

    def refresh_recovery_codes(self, username, codes):
        return self._post(f"/users/{_user(username)}/recovery-codes/refresh", json={"codes": codes})

    def use_recovery_code(self, username, hashed_code):
        return self._post(f"/users/{_user(username)}/recovery-codes/use", json={"hashed_code": hashed_code})

    def use_totp_counter(self, username, totp_secret, counter) -> dict:
        """Spend a TOTP counter. `consumed` False means already used, or the database is `readonly`."""
        return self._post(f"/users/{_user(username)}/totp/use", json={"totp_secret": totp_secret, "counter": counter})

    # ── Login throttle ──────────────────────────────────────────────────
    # Keys go in the body, not the path: an unknown username is counted too and may hold any character.

    def check_login_throttle(self, username, ip, *, max_attempts, window, lockout) -> int:
        """Seconds the attempt stays locked, 0 when it is not."""
        body = {"username": username, "ip": ip, "max_attempts": max_attempts, "window": window, "lockout": lockout}
        return int(self._post("/users/login-throttle/check", json=body).get("remaining", 0))

    def record_login_failure(self, username, ip, *, retention):
        return self._post("/users/login-throttle/failures", json={"username": username, "ip": ip, "retention": retention})

    def clear_login_failures(self, username):
        return self._post("/users/login-throttle/clear", json={"username": username})

    # ── WebAuthn credentials ────────────────────────────────────────────

    def get_user_webauthn_credentials(self, username):
        return self._get(f"/users/{_user(username)}/webauthn-credentials").get("credentials", [])

    def create_user_webauthn_credential(self, username, **kwargs):
        return self._post(f"/users/{_user(username)}/webauthn-credentials", json=kwargs)

    def update_user_webauthn_credential(self, username, credential_id, **kwargs):
        return self._patch(f"/users/{_user(username)}/webauthn-credentials/{quote(credential_id, safe='')}", json=kwargs)

    def delete_user_webauthn_credential(self, username, credential_id):
        return self._delete(f"/users/{_user(username)}/webauthn-credentials/{quote(credential_id, safe='')}")

    def resolve_webauthn_credential(self, credential_id):
        """Resolve a credential ID to its owner. Returns None when unknown."""
        try:
            return self._get(f"/users/webauthn-credentials/{quote(credential_id, safe='')}").get("credential")
        except ApiClientError as e:
            if e.status_code == 404:
                return None
            raise

    # ── User Preferences ────────────────────────────────────────────────

    def get_user_preferences(self, username, key):
        return self._get(f"/users/{_user(username)}/preferences/{key}").get("preferences", {})

    def update_user_preferences(self, username, key, value):
        return self._patch(f"/users/{_user(username)}/preferences/{key}", json={"value": value})

    def mark_user_access(self, username, session_id):
        return self._post(f"/users/{_user(username)}/access", json={"session_id": session_id})

    def get_user_permissions(self, username):
        return self._get(f"/users/{_user(username)}/permissions").get("permissions", [])

    def get_user_for_auth(self, username):
        """Get user with auth data (password hash) for Flask-Login."""
        return self._get(f"/users/{_user(username)}", params={"auth": "true"}).get("user")

    def get_admin_user(self, auth=False):
        """Get the admin user. Returns None if no admin exists."""
        try:
            params = {"auth": "true"} if auth else {}
            data = self._get("/users", params=params)
            return data.get("user")
        except ApiClientError as e:
            if e.status_code == 404:
                return None
            raise

    def get_config_token(self):
        """The version of the stored ui/api configuration (GET /global_settings/config_token).

        Read it BEFORE the snapshot a save is built from and hand it to ``save_config``: the save is then refused
        (``ApiClientError`` 409, nothing written) when another change landed in between.
        """
        return self._get("/global_settings/config_token")["token"]

    def save_config(self, config, method, changed=False, draft_settings=None, config_token=None):
        """Save a complete config dict via PUT /global_settings/config.

        ``draft_settings`` is the RAW editor's setting-draft map and ``config_token`` the ``get_config_token()``
        read before the snapshot ``config`` was built from; both are left out of the payload when None so every
        other save stays byte-identical to what it was.
        """
        payload = {"config": config, "method": method, "changed": changed}
        if draft_settings is not None:
            payload["draft_settings"] = draft_settings
        if config_token is not None:
            payload["config_token"] = config_token
        # The token is spent by the write: sent again after a read timeout, the save that landed is answered 409.
        return self._put("/global_settings/config", json=payload, retry=config_token is None)

    # ── Templates ───────────────────────────────────────────────────────

    def get_templates(self):
        return self._get("/templates").get("templates", {})

    def get_template(self, template_id):
        """Returns None on 404 rather than raising: every caller checks ``if not
        details`` for the not-found case, which used to be dead code because the
        underlying ApiClientError escaped uncaught first."""
        try:
            data = self._get(f"/templates/{template_id}")
        except ApiClientError as e:
            if e.status_code == 404:
                return None
            raise
        return data.get("template", data)

    def create_template(self, template_id, name, **kwargs):
        return self._post("/templates", json={"id": template_id, "name": name} | kwargs)

    def update_template(self, template_id, **kwargs):
        return self._patch(f"/templates/{template_id}", json=kwargs)

    def delete_template(self, template_id):
        return self._delete(f"/templates/{template_id}")

    def export_template(self, template_id):
        return self._get(f"/templates/{quote(template_id, safe='')}/export")

    def import_template(self, package, replace=False):
        return self._post("/templates/import", params={"replace": "true" if replace else "false"}, json=package)

    # ── Metadata ────────────────────────────────────────────────────────

    def get_metadata(self):
        return self._get("/metadata").get("metadata", {})

    def update_metadata(self, data: dict):
        return self._patch("/metadata", json={"data": data})
