#!/usr/bin/env python3

from contextlib import suppress
from functools import partial
from ipaddress import ip_address
from os import getenv, sep
from pathlib import Path
from re import match as re_match, split as re_split, sub as re_sub
from socket import IPPROTO_TCP, SO_KEEPALIVE, SOL_SOCKET, TCP_KEEPCNT, TCP_KEEPIDLE, TCP_KEEPINTVL, TCP_NODELAY, TCP_USER_TIMEOUT
from threading import Lock, Thread
from time import sleep, time
from traceback import format_exc
from typing import Any, Dict, List, Optional, Set, Tuple

from kubernetes import client, config, watch
from kubernetes.client import Configuration
from kubernetes.client.exceptions import ApiException

from controllers.Controller import Controller, HoldTimeLock
from custom_configs_validation import validate as validate_custom_config  # type: ignore

# Written by main.py once the event loop starts (:104), removed on exit (:111), cleared at boot by
# entrypoint.sh, and checked by src/common/helpers/healthcheck-autoconf.sh. Dropping it is how a
# controller whose watches have stopped streaming asks the orchestrator to restart it.
HEALTHY_PATH = Path(sep, "var", "tmp", "bunkerweb", "autoconf.healthy")

# Reconnect before common 60-second infrastructure idle cutoffs; keep the read timeout longer.
WATCH_TIMEOUT_SECONDS = 45

# Longest pause, in seconds, between two watch restarts when the API server keeps answering 410 (version expired).
EXPIRED_WATCH_MAX_BACKOFF = 30

# Bound calls made under the shared lock, including connections dropped without a reset.
API_REQUEST_TIMEOUT = (10, 60)


class ProgressApiClient(client.ApiClient):
    def __init__(self, lock):
        super().__init__()
        self._lock = lock

    def call_api(self, *args, **kwargs):
        result = super().call_api(*args, **kwargs)
        self._lock.progress()
        return result


def _dead_peer_socket_options() -> list:
    return [
        (IPPROTO_TCP, TCP_NODELAY, 1),
        (SOL_SOCKET, SO_KEEPALIVE, 1),
        (IPPROTO_TCP, TCP_KEEPIDLE, 30),
        (IPPROTO_TCP, TCP_KEEPINTVL, 10),
        (IPPROTO_TCP, TCP_KEEPCNT, 3),
        (IPPROTO_TCP, TCP_USER_TIMEOUT, 60000),
    ]


class KubernetesController(Controller):
    _last_apply_ok = False

    def __init__(self, *, api_client):
        self._internal_lock = HoldTimeLock()
        self._apply_retry_at: Optional[float] = None
        # No debounce state here: `super().__init__()` below sets `_pending_apply`,
        # `_last_event_time` and `_debounce_delay` to these exact values, so setting them first was
        # dead code.
        self._event_summary = {}
        self._event_summary_max = 8
        self._event_loggable_kinds = {"Ingress", "Gateway", "HTTPRoute", "GRPCRoute", "TLSRoute", "TCPRoute", "UDPRoute", "ConfigMap", "Secret"}
        # Pending-backend retry: when _to_services can't find a referenced backend
        # Service (often because watch events race ahead of GET consistency on AKS),
        # the (namespace, service_name) is recorded here. A background worker polls
        # with exponential backoff and re-triggers an apply once the backend shows
        # up — otherwise update_needed would silently return False and the
        # controller would go quiet until an unrelated event happens to arrive.
        self._pending_backends_lock = Lock()
        self._pending_backends: Dict[Tuple[str, str], Dict[str, float]] = {}
        self._pending_backends_max_attempts = 5
        self._pending_backends_base_delay = 1.0  # seconds; doubles each attempt (1, 2, 4, 8, 16 → max ~31s)
        self._warned_invalid_custom_conf_names = set()
        super().__init__("kubernetes", api_client=api_client)
        # 1.7 applies through the API, whose bounded requests also count as holder progress.
        self._api.observer = lambda *args: self._internal_lock.progress()
        config.load_incluster_config()
        self._managed_configmaps = set()

        Configuration._default.verify_ssl = getenv("KUBERNETES_VERIFY_SSL", "yes").lower().strip() == "yes"
        self._logger.info(f"SSL verification is {'enabled' if Configuration._default.verify_ssl else 'disabled'}")

        ssl_ca_cert = getenv("KUBERNETES_SSL_CA_CERT", "")
        if ssl_ca_cert:
            Configuration._default.ssl_ca_cert = ssl_ca_cert
            self._logger.info("Using custom SSL CA certificate")

        Configuration._default.socket_options = _dead_peer_socket_options()
        self._api_client = ProgressApiClient(self._internal_lock)
        self._corev1 = client.CoreV1Api(api_client=self._api_client)

        self._use_fqdn = getenv("USE_KUBERNETES_FQDN", "yes").lower().strip() == "yes"
        self._logger.info(f"Using Pod {'FQDN' if self._use_fqdn else 'IP'} as hostname")

        self._domain_name = getenv("KUBERNETES_DOMAIN_NAME", "cluster.local")
        self._logger.info(f"Using domain name: {self._domain_name}")

        self._service_protocol = getenv("KUBERNETES_SERVICE_PROTOCOL", "http").lower().strip()
        if self._service_protocol not in ("http", "https"):
            self._logger.warning(f"Unsupported service protocol {self._service_protocol}")
            self._service_protocol = "http"
        self._logger.info(f"Using service protocol: {self._service_protocol}")

        self._service_name = getenv("BUNKERWEB_SERVICE_NAME", "bunkerweb")
        self._namespace = getenv("BUNKERWEB_NAMESPACE", "bunkerweb")

        self._ignored_annotations_exact = set()
        self._ignored_annotation_suffixes = set()
        ignore_annotations = getenv("KUBERNETES_IGNORE_ANNOTATIONS", "")
        if ignore_annotations:
            tokens = [token.strip() for token in re_split(r"[,\s]+", ignore_annotations) if token.strip()]
            for token in tokens:
                if "/" in token:
                    self._ignored_annotations_exact.add(token)
                    if token.startswith("bunkerweb.io/"):
                        suffix = token.split("/", 1)[1]
                        if suffix:
                            self._ignored_annotation_suffixes.add(suffix)
                else:
                    self._ignored_annotation_suffixes.add(token)
                    self._ignored_annotations_exact.add(f"bunkerweb.io/{token}")

            self._logger.info("Ignoring annotations while collecting instances: " + ", ".join(sorted(self._ignored_annotations_exact)))

        self._reverse_proxy_suffix_start = getenv("KUBERNETES_REVERSE_PROXY_SUFFIX_START", "1").strip()
        if not self._reverse_proxy_suffix_start.isdigit() or int(self._reverse_proxy_suffix_start) < 0:
            self._logger.warning(f"Invalid KUBERNETES_REVERSE_PROXY_SUFFIX_START value {self._reverse_proxy_suffix_start}, defaulting to 1")
            self._reverse_proxy_suffix_start = "1"
        self._reverse_proxy_suffix_start = int(self._reverse_proxy_suffix_start)

    def _should_ignore_annotation(self, annotation: str) -> bool:
        if annotation in self._ignored_annotations_exact:
            return True
        if annotation.removeprefix("bunkerweb.io/") in self._ignored_annotation_suffixes:
            return True
        return False

    # ------------------------------------------------------------------
    # Multi-Ingress merge helpers
    # ------------------------------------------------------------------

    def _build_multiple_groups_lookup(self) -> Dict[str, str]:
        """Build {setting_name: group_id} from self._settings for settings
        that have a ``"multiple"`` field (e.g. REVERSE_PROXY_HOST -> "reverse-proxy")."""
        lookup: Dict[str, str] = {}
        for setting_name, meta in self._settings.items():
            group = meta.get("multiple")
            if group:
                lookup[setting_name] = group
        return lookup

    def _extract_slots(self, service: dict, multiple_lookup: Dict[str, str], server_name_prefix: str) -> Dict[str, Dict[int, Dict[str, tuple]]]:
        """Extract numbered slots from *service* dict.

        Returns ``{group_id: {slot_num: {base_setting: (original_key, value, was_prefixed)}}}``

        Matched keys are **removed** from *service* in-place so that only
        scalar settings remain.
        """
        slots: Dict[str, Dict[int, Dict[str, tuple]]] = {}
        keys_to_remove = []

        for key in list(service.keys()):
            raw_key = key
            was_prefixed = False
            setting_part = key

            # Strip server_name prefix if present
            if server_name_prefix and key.startswith(server_name_prefix):
                setting_part = key.removeprefix(server_name_prefix)
                was_prefixed = True

            # Check for exact match (slot 0 / unsuffixed)
            if setting_part in multiple_lookup:
                group_id = multiple_lookup[setting_part]
                base_setting = setting_part
                slot_num = 0
                slots.setdefault(group_id, {}).setdefault(slot_num, {})[base_setting] = (raw_key, service[key], was_prefixed)
                keys_to_remove.append(key)
                continue

            # Check for {BASE}_{N} pattern
            last_underscore = setting_part.rfind("_")
            if last_underscore > 0:
                base_candidate = setting_part[:last_underscore]
                candidate_suffix = setting_part[last_underscore + 1 :]  # noqa: E203
                if candidate_suffix.isdigit() and base_candidate in multiple_lookup:
                    suffix_num = int(candidate_suffix)
                    group_id = multiple_lookup[base_candidate]
                    slots.setdefault(group_id, {}).setdefault(suffix_num, {})[base_candidate] = (raw_key, service[key], was_prefixed)
                    keys_to_remove.append(key)
                    continue

        for key in keys_to_remove:
            del service[key]

        return slots

    def _write_slots(self, service: dict, all_slots: Dict[str, List[Dict[str, tuple]]], server_name_prefix: str) -> None:
        """Write renumbered slots back into *service*.

        *all_slots* is ``{group_id: [slot_dict, ...]}`` where each
        ``slot_dict`` is ``{base_setting: (original_key, value, was_prefixed)}``.

        Enumeration starts from ``self._reverse_proxy_suffix_start``.
        Index 0 means unsuffixed key; index > 0 means ``_{N}`` suffix.
        The server-name prefix is restored if the original key had it.
        """
        for slot_list in all_slots.values():
            for idx, slot_dict in enumerate(slot_list, start=self._reverse_proxy_suffix_start):
                for base_setting, (_orig_key, value, was_prefixed) in slot_dict.items():
                    if idx == 0:
                        new_setting = base_setting
                    else:
                        new_setting = f"{base_setting}_{idx}"
                    if was_prefixed:
                        new_key = f"{server_name_prefix}{new_setting}"
                    else:
                        new_key = new_setting
                    service[new_key] = value

    # OR-merge keys: if any service has "yes", the merged result is "yes"
    _OR_MERGE_KEYS = frozenset({"USE_REVERSE_PROXY", "USE_GRPC", "USE_CUSTOM_SSL"})

    # Keys that legitimately differ between Ingresses sharing a primary host
    # (e.g. alias lists in SERVER_NAME) — last-wins is still applied, but no
    # WARN log is emitted because the operator did not actually misconfigure
    # anything. NAMESPACE never reaches the conflict branch because the
    # cross-namespace check at the top of the merge loop short-circuits first.
    _CONFLICT_LOG_SKIP_KEYS = frozenset({"SERVER_NAME", "NAMESPACE"})

    def _format_conflict_value(self, key: str, value) -> str:
        """Use the shared secret-name policy even at DEBUG verbosity."""
        return "'<redacted>'" if self._is_sensitive_key(key) else repr(value)

    def _merge_services_by_server_name(self, services: list) -> list:
        """Merge services that share the same primary SERVER_NAME.

        This combines numbered-suffix settings from multiple Ingresses/Routes
        into a single service with renumbered slots.
        """
        if not services:
            return []

        # Group by primary hostname (first token of SERVER_NAME)
        groups: Dict[str, List[dict]] = {}
        order: list = []  # preserve first-seen order
        for svc in services:
            primary = svc.get("SERVER_NAME", "").split(" ")[0]
            if primary not in groups:
                groups[primary] = []
                order.append(primary)
            groups[primary].append(svc)

        multiple_lookup = self._build_multiple_groups_lookup()
        result = []

        for primary in order:
            group = groups[primary]

            # No duplicates — passthrough
            if len(group) == 1:
                result.append(group[0])
                continue

            # Namespace ownership: first service establishes the owner namespace
            owner_namespace = group[0].get("NAMESPACE")

            # Merged service starts as a copy of the first service's scalar keys
            merged: dict = {}
            or_merge_accum: Dict[str, bool] = {k: False for k in self._OR_MERGE_KEYS}
            collected_slots: Dict[str, list] = {}  # group_id -> [slot_dict, ...]

            server_name_prefix = f"{primary}_"

            for svc in group:
                # Cross-namespace check (fail-closed: if either has a namespace, they must match)
                svc_ns = svc.get("NAMESPACE")
                if owner_namespace or svc_ns:
                    if svc_ns != owner_namespace:
                        self._logger.warning(f"Skipping service for {primary} from namespace {svc_ns}: already owned by namespace {owner_namespace}")
                        continue

                # Extract multiple-group slots (modifies svc in-place, leaving only scalars)
                svc_slots = self._extract_slots(svc, multiple_lookup, server_name_prefix)

                # Collect slots per group
                for group_id, numbered_slots in svc_slots.items():
                    collected_slots.setdefault(group_id, [])
                    for _slot_num, slot_dict in sorted(numbered_slots.items()):
                        collected_slots[group_id].append(slot_dict)

                # OR-merge accumulation
                for key in self._OR_MERGE_KEYS:
                    # Check both prefixed and unprefixed variants
                    if "yes" in (svc.get(key, "").lower(), svc.get(f"{server_name_prefix}{key}", "").lower()):
                        or_merge_accum[key] = True

                # Scalar settings: last-wins. When two Ingresses targeting the
                # same primary host disagree on the same scalar annotation, the
                # later one overwrites the earlier — log a WARN so operators can
                # see they have conflicting Ingress annotations rather than
                # silently shipping whichever one happened to be processed last.
                # SERVER_NAME / NAMESPACE are excluded because alias-list
                # differences are a legitimate merge case, not a misconfig.
                # Sensitive-looking keys have their values redacted so secrets
                # passed through Ingress annotations do not leak into logs.
                for key, value in svc.items():
                    if (key not in self._OR_MERGE_KEYS and not key.startswith(server_name_prefix)) or key in ("SERVER_NAME", "NAMESPACE"):
                        if key in merged and merged[key] != value and key not in self._CONFLICT_LOG_SKIP_KEYS:
                            old_repr = self._format_conflict_value(key, merged[key])
                            new_repr = self._format_conflict_value(key, value)
                            self._logger.warning(
                                f"Conflicting annotation for {primary}: {key}={old_repr} overwritten by {new_repr} from another Ingress/Route — last-wins"
                            )
                        merged[key] = value
                    elif key.startswith(server_name_prefix):
                        stripped = key.removeprefix(server_name_prefix)
                        if stripped not in self._OR_MERGE_KEYS:
                            if key in merged and merged[key] != value and stripped not in self._CONFLICT_LOG_SKIP_KEYS:
                                old_repr = self._format_conflict_value(stripped, merged[key])
                                new_repr = self._format_conflict_value(stripped, value)
                                self._logger.warning(
                                    f"Conflicting annotation for {primary}: {stripped}={old_repr} overwritten by {new_repr} from another Ingress/Route — last-wins"
                                )
                            merged[key] = value

            # Deterministic sort: for each group, sort slot lists by their content
            for group_id in collected_slots:
                collected_slots[group_id].sort(key=lambda slot: tuple(sorted((k, v[1]) for k, v in slot.items())))

            # Write renumbered slots into merged service
            self._write_slots(merged, collected_slots, server_name_prefix)

            # Apply OR-merge
            for key, any_yes in or_merge_accum.items():
                if any_yes:
                    merged[key] = "yes"

            result.append(merged)

        return result

    def get_services(self) -> list:
        services = super().get_services()
        return self._merge_services_by_server_name(services)

    def _watched_namespaces(self) -> List[str]:
        # The order of a cluster-wide list, whose keys are namespace/name: the merges downstream let the first one win.
        return sorted(set(self._namespaces), key=lambda namespace: f"{namespace}/")

    def _list_items(self, cluster_wide, namespaced, unreadable: Optional[Set[str]] = None) -> list:
        """Every object of one kind in scope. With NAMESPACES set, one list per namespace, which a Role is enough for.

        Discovery fails on any refused list. Status passes `unreadable`: the refused namespace is recorded there and the others are still reported."""
        if not self._namespaces:
            return cluster_wide(watch=False, _request_timeout=API_REQUEST_TIMEOUT).items
        items = []
        for namespace in self._watched_namespaces():
            try:
                items.extend(namespaced(namespace, watch=False, _request_timeout=API_REQUEST_TIMEOUT).items)
            except Exception as e:
                if unreadable is None:
                    raise
                unreadable.add(namespace)
                self._logger.warning(f"Cannot list in namespace {namespace}, the status that depends on it is left as is: {e}")
        return items

    def _scoped_watchers(self, kinds) -> Dict[str, Any]:
        """One watch per (kind, cluster-wide list, namespaced list), or with NAMESPACES set one per kind and namespace."""
        if not self._namespaces:
            return {kind: cluster_wide for kind, cluster_wide, _ in kinds}
        # partial() keeps the return annotation Watch reads to type its events.
        # shortcut: a thread and a connection per kind and namespace, share them if a deployment lists dozens of namespaces.
        return {f"{kind}.{namespace}": partial(namespaced, namespace) for kind, _, namespaced in kinds for namespace in self._watched_namespaces()}

    def _get_controller_instances(self) -> list:
        instances = []
        pods = self._list_items(self._corev1.list_pod_for_all_namespaces, self._corev1.list_namespaced_pod)
        for pod in pods:
            metadata = pod.metadata
            if not metadata:
                continue

            annotations = metadata.annotations or {}
            if "bunkerweb.io/INSTANCE" not in annotations:
                continue

            if self._namespaces and metadata.namespace not in self._namespaces:
                self._logger.debug(f"Skipping pod {metadata.namespace}/{metadata.name} because its namespace is not in the allowed namespaces")
                continue

            if any(self._should_ignore_annotation(annotation) for annotation in annotations):
                self._logger.debug(f"Skipping pod {metadata.namespace}/{metadata.name} because of ignored annotations")
                continue

            instances.append(pod)
        return instances

    def _get_service_annotations(self, controller_service) -> Dict[str, str]:
        metadata = getattr(controller_service, "metadata", None)
        return metadata.annotations or {} if metadata else {}

    def _to_instances(self, controller_instance) -> List[dict]:
        status = controller_instance.status
        pod_ip = status.pod_ip if status else None
        pod_name = controller_instance.metadata.name
        namespace = controller_instance.metadata.namespace
        if not pod_ip:
            # A pod name never resolves: the pod is registered once its IP is known, and get_instances() must not
            # fall back to stored rows meanwhile.
            self._instances_pending = True
            self._logger.debug(f"Skipping pod {namespace}/{pod_name} because it has no IP")
            return []

        instance = {
            "name": pod_name,
            "hostname": f"{pod_ip.replace('.', '-').replace(':', '-')}.{namespace}.pod.{self._domain_name}" if self._use_fqdn else pod_ip,
            "health": False,
            "type": "pod",
            "env": {},
        }

        pod = None
        for container in controller_instance.spec.containers:
            if container.name == "bunkerweb":
                pod = container
                break

        if not pod:
            self._logger.warning(f"Missing container bunkerweb in pod {controller_instance.metadata.name}")
            # Preserve discovery behavior for legacy deployments with a different container name.
            instance["health"] = bool(status and any(c.type == "Ready" and c.status == "True" for c in status.conditions or []))
        else:
            # Readiness gates traffic, not configuration delivery: a loading container needs
            # configuration before it can become Ready. The scheduler checks API reachability.
            instance["health"] = bool(
                status
                and status.phase == "Running"
                and not controller_instance.metadata.deletion_timestamp
                and any(c.name == pod.name and c.state and c.state.running is not None for c in status.container_statuses or [])
            )
            for env in pod.env or []:
                instance["env"][env.name] = env.value or ""

        for controller_service in self._get_controller_services():
            annotations = self._get_service_annotations(controller_service)
            for annotation, value in annotations.items():
                if not annotation.startswith("bunkerweb.io/"):
                    continue
                instance["env"][annotation.replace("bunkerweb.io/", "", 1)] = value

        return [instance]

    def get_configs(self) -> Tuple[dict, dict]:
        configs = {config_type: {} for config_type in self._supported_config_types}
        config = {}
        managed_configmaps = set()
        for configmap in self._list_items(self._corev1.list_config_map_for_all_namespaces, self._corev1.list_namespaced_config_map):
            if not configmap.metadata.annotations or "bunkerweb.io/CONFIG_TYPE" not in configmap.metadata.annotations:
                continue

            if self._namespaces and configmap.metadata.namespace not in self._namespaces:
                self._logger.debug(
                    f"Skipping ConfigMap {configmap.metadata.namespace}/{configmap.metadata.name} because its namespace is not in the allowed namespaces"
                )
                continue

            if any(self._should_ignore_annotation(annotation) for annotation in configmap.metadata.annotations):
                self._logger.debug(f"Skipping ConfigMap {configmap.metadata.namespace}/{configmap.metadata.name} because of ignored annotations")
                continue

            config_type = configmap.metadata.annotations["bunkerweb.io/CONFIG_TYPE"]
            if config_type not in set(self._supported_config_types) | {"settings"}:
                self._logger.warning(f"Ignoring unsupported CONFIG_TYPE {config_type} for ConfigMap {configmap.metadata.name}")
                continue
            elif not configmap.data:
                self._logger.warning(f"Ignoring blank ConfigMap {configmap.metadata.name}")
                continue

            config_site = ""
            extra_services = []
            if "bunkerweb.io/CONFIG_SITE" in configmap.metadata.annotations:
                if not self._is_service_present(configmap.metadata.annotations["bunkerweb.io/CONFIG_SITE"]):
                    self._logger.warning(
                        f"Ignoring config {configmap.metadata.name} because {configmap.metadata.annotations['bunkerweb.io/CONFIG_SITE']} doesn't exist"
                    )
                    continue
                config_site = f"{configmap.metadata.annotations['bunkerweb.io/CONFIG_SITE']}/"

                for service in self._services:
                    service_name = service.get("SERVER_NAME", "")
                    if not service_name:
                        continue
                    extra_services.append(service_name.strip().split(" ")[0])

            managed_configmaps.add(f"{configmap.metadata.namespace}/{configmap.metadata.name}")

            if config_type == "settings":
                config_site = config_site.replace("/", "_")
                for config_name, config_data in configmap.data.items():
                    if not config_site and config_name in ("SERVER_NAME", "MULTISITE", "IS_DRAFT"):
                        # these own the service list: the annotation path refuses them too
                        self._logger.warning(f"Ignoring setting {config_name} for ConfigMap {configmap.metadata.name}: it can't be set globally from autoconf")
                        continue
                    if config_site and not config_name.startswith(config_site):
                        config_name = f"{config_site}{config_name}"

                    if not self._api.validate_setting(config_name, value=config_data, multisite=bool(config_site), extra_services=extra_services)[0]:
                        self._logger.warning(f"Ignoring invalid setting {config_name} for ConfigMap {configmap.metadata.name}")
                        continue

                    config[config_name] = config_data
            else:
                for config_name, config_data in configmap.data.items():
                    # `Config.py` strips a trailing `.conf` before persisting (out of this
                    # lane's glob); validate the name the same way it will eventually be
                    # stored. WARN-only (design AC 6): a ConfigMap-labelled install keeps
                    # accepting exactly what it accepts today; refusing an invalid name is
                    # the 1.8 flip.
                    warn_key = f"{configmap.metadata.namespace}/{configmap.metadata.name}/{config_name}"
                    verdict = validate_custom_config(
                        config_type,
                        config_name.replace(".conf", ""),
                        config_data,
                        service_id=config_site.rstrip("/") or None,
                        source="configmap",
                    )
                    if verdict.warning and warn_key not in self._warned_invalid_custom_conf_names:
                        self._warned_invalid_custom_conf_names.add(warn_key)
                        self._logger.warning(verdict.warning)
                    configs[config_type][f"{config_site}{config_name}"] = config_data

        self._managed_configmaps = managed_configmaps
        return config, configs

    def _get_event_fields(self, obj):
        if isinstance(obj, dict):
            metadata = obj.get("metadata") or {}
            annotations = metadata.get("annotations") or {}
            namespace = metadata.get("namespace")
            name = metadata.get("name")
            kind = obj.get("kind")
            data = obj.get("data")
        else:
            metadata = obj.metadata
            annotations = metadata.annotations if metadata else None
            namespace = metadata.namespace if metadata else None
            name = metadata.name if metadata else None
            kind = obj.kind
            data = getattr(obj, "data", None)

        return kind, annotations, namespace, name, data

    def _is_custom_event(self, kind, obj, annotations, namespace, name) -> bool:
        return False

    def _is_status_only_event(self, event) -> bool:
        return False

    def _process_event(self, event):
        if self._is_status_only_event(event):
            return False

        if self._first_start:
            return True

        obj = event.get("object")
        if not obj:
            return False

        kind, annotations, namespace, name, data = self._get_event_fields(obj)

        if namespace and self._namespaces and namespace not in self._namespaces:
            self._logger.debug(f"Skipping {kind} {namespace}/{name} because its namespace is not in the allowed namespaces")
            return False

        if annotations and any(self._should_ignore_annotation(annotation) for annotation in annotations):
            self._logger.debug(f"Skipping {kind} {namespace}/{name} because of ignored annotations")
            return False

        ret = False
        if kind == "Pod":
            ret = annotations and "bunkerweb.io/INSTANCE" in annotations
        elif kind == "ConfigMap":
            cfg_name = f"{namespace}/{name}" if namespace and name else ""
            event_type = event.get("type")
            is_managed = bool(cfg_name and cfg_name in self._managed_configmaps)
            if event_type == "DELETED":
                ret = is_managed
            else:
                ret = bool((annotations and "bunkerweb.io/CONFIG_TYPE" in annotations) or is_managed)
        elif kind == "Service":
            ret = True
        elif kind == "Secret":
            ret = data and "tls.crt" in data and "tls.key" in data
        else:
            ret = self._is_custom_event(kind, obj, annotations, namespace, name)

        if ret:
            event_type = event.get("type")
            self._record_event(kind, namespace, name, event_type)
            self._logger.debug(f"Processing event {event_type} for {kind} {name or 'unknown'}")

        return ret

    def _record_event(self, kind: Optional[str], namespace: Optional[str], name: Optional[str], event_type: Optional[str]) -> None:
        if not kind or kind not in self._event_loggable_kinds:
            return

        key = (kind, namespace or "", name or "unknown")
        if key not in self._event_summary or event_type == "DELETED":
            self._event_summary[key] = event_type or "UPDATED"

    def _format_event_summary(self) -> str:
        if not self._event_summary:
            return ""

        entries = []
        for (kind, namespace, name), event_type in self._event_summary.items():
            ns_part = f"{namespace}/" if namespace else ""
            entry = f"{kind} {ns_part}{name}"
            if event_type:
                entry += f" ({event_type})"
            entries.append(entry)

        shown = entries[: self._event_summary_max]
        remaining = len(entries) - len(shown)
        summary = ", ".join(shown)
        if remaining > 0:
            summary += f", and {remaining} more"
        return summary

    def _log_event_summary(self) -> None:
        summary = self._format_event_summary()
        if summary:
            self._logger.info(f"Detected Kubernetes changes: {summary}")
        self._event_summary.clear()

    @staticmethod
    def _sanitize_watch_type(watch_type: str) -> str:
        return re_sub(r"[^A-Za-z0-9_-]", "_", watch_type)

    def _watch_healthy_path(self, watch_type: str) -> Path:
        """One marker per watch_type: a watch stuck retrying must not be hidden
        behind a sibling watch that is still streaming fine, which is what sharing
        a single HEALTHY_PATH across every watch used to allow."""
        return HEALTHY_PATH.with_name(f"{HEALTHY_PATH.name}.{self._sanitize_watch_type(watch_type)}")

    def _write_expected_watch_types(self, watch_types) -> None:
        """Published once per run so the healthcheck knows which per-watch markers
        it must require, and seeds every marker healthy for this run.

        Seeding rather than clearing matters: a watch for a resource kind with zero
        objects (a fresh Ingress-less cluster, an optional Gateway API route kind
        with no instances yet) never receives a single watch event, so gating the
        marker on event delivery would fail the liveness probe forever on an
        entirely healthy, merely quiet, watch. Marker absence must mean one thing
        only: _mark_unhealthy ran because this watch actually exhausted its
        retries, not "has not happened to see an event yet"."""
        expected_path = HEALTHY_PATH.with_name(f"{HEALTHY_PATH.name}.expected")
        sanitized = sorted({self._sanitize_watch_type(watch_type) for watch_type in watch_types})
        with suppress(OSError):
            expected_path.parent.mkdir(parents=True, exist_ok=True)
            expected_path.write_text("\n".join(sanitized) + ("\n" if sanitized else ""))
        for watch_type in sanitized:
            with suppress(OSError):
                HEALTHY_PATH.with_name(f"{HEALTHY_PATH.name}.{watch_type}").write_text("ok")

    def _mark_unhealthy(self, watch_type: str, why: str) -> None:
        """Drop this watch's health marker so the healthcheck fails even while
        sibling watches keep streaming. Rebuilding the process is what recovers a
        credential the API server has started rejecting."""
        self._logger.error(f"Marking autoconf unhealthy for watch {watch_type}: {why}")
        with suppress(OSError):
            self._watch_healthy_path(watch_type).unlink(missing_ok=True)

    def _mark_healthy(self, watch_type: str) -> None:
        path = self._watch_healthy_path(watch_type)
        if path.is_file():
            return
        with suppress(OSError):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("ok")
            self._logger.info(f"Kubernetes watch {watch_type} is streaming again, autoconf marked healthy")

    def _current_resource_version(self, what) -> Optional[str]:
        """The API server's current resourceVersion for this kind, from a one-item list.

        A watch resumed from it skips the replay of every existing object that a watch without a
        resourceVersion starts with. None when it cannot be read: the caller then falls back to that replay."""
        try:
            listing = what(limit=1, _request_timeout=API_REQUEST_TIMEOUT)
            # Typed lists expose .metadata.resource_version, the Gateway API wrappers return a plain dict.
            if isinstance(listing, dict):
                return (listing.get("metadata") or {}).get("resourceVersion") or None
            return getattr(getattr(listing, "metadata", None), "resource_version", None) or None
        except Exception as e:
            self._logger.debug(f"Could not read the current resourceVersion: {e}")
            return None

    def _request_resync(self) -> None:
        """Ask for one reconciliation from the live state, through the worker tick that retries deferred applies.

        Used after an expired watch: events between the expired version and the new one are gone for good,
        and the reconciliation reads every object again, so it covers them."""
        with self._internal_lock:
            self._pending_apply = True
            self._apply_retry_at = time()

    def _get_stream_with_retries(self, watch_type, what, retries=5):
        attempt = 0
        expired = 0  # consecutive expired watches, drives the backoff
        ignored = False
        stream = watch.Watch()
        while attempt < retries:
            started = time()
            try:
                if not ignored:
                    self._logger.info(f"Starting Kubernetes watch for {watch_type}, attempt {attempt + 1}/{retries}")
                ignored = False
                for event in stream.stream(
                    what,
                    resource_version=stream.resource_version,
                    timeout_seconds=WATCH_TIMEOUT_SECONDS,
                    allow_watch_bookmarks=True,
                    _request_timeout=API_REQUEST_TIMEOUT,
                ):
                    # Custom-object wrappers lack the return-type metadata Watch uses to track versions.
                    raw_object = event.get("raw_object") if isinstance(event, dict) else None
                    metadata = raw_object.get("metadata") if isinstance(raw_object, dict) else None
                    if isinstance(metadata, dict) and metadata.get("resourceVersion"):
                        stream.resource_version = metadata["resourceVersion"]
                    # A bookmark only moves the resourceVersion forward: it is not a change of any object.
                    if isinstance(event, dict) and event.get("type") == "BOOKMARK":
                        continue
                    yield event
            except ApiException as e:
                # 410 arrives as an ERROR event inside the stream ("Expired: too old resource version")
                # or as the HTTP status of the watch request itself: both mean the version is gone.
                if e.status == 410:
                    if time() - started >= WATCH_TIMEOUT_SECONDS // 2:
                        expired = 0
                    expired += 1
                    stream.resource_version = self._current_resource_version(what)
                    self._logger.debug(f"{e.reason} while watching {watch_type}, resetting watch stream")
                    # Even when the version could not be read: the replay that follows reports only what still
                    # exists, so an object deleted during the gap would stay deployed without this reconciliation.
                    self._request_resync()
                    if expired == 1:
                        self._logger.info(f"Kubernetes watch for {watch_type} expired, resuming from resourceVersion {stream.resource_version}")
                    else:
                        delay = min(2 ** (expired - 2), EXPIRED_WATCH_MAX_BACKOFF)
                        self._logger.warning(f"Kubernetes watch for {watch_type} expired {expired} times in a row, retrying in {delay} seconds...")
                        sleep(delay)
                    ignored = True
                    attempt += 1
                    continue
                self._logger.debug(format_exc())
                if e.status in (401, 403):
                    self._logger.error(
                        f"Kubernetes rejected our credentials while watching {watch_type} ({e.status} {e.reason}), "
                        f"check the ServiceAccount token and its permissions:\n{e}"
                    )
                else:
                    self._logger.error(f"Unexpected ApiException while watching {watch_type}:\n{e}")
            except Exception as e:
                self._logger.debug(format_exc())
                self._logger.error(f"Unexpected error while watching {watch_type}:\n{e}")
            else:
                # Brief clean closes can still mean a broken connection; keep their retry budget.
                if time() - started >= WATCH_TIMEOUT_SECONDS // 2:
                    self._mark_healthy(watch_type)
                    attempt = 0
                    expired = 0
                    continue
            attempt += 1
            self._logger.warning(f"Retrying {watch_type} in 5 seconds...")
            sleep(5)
        # Returning here would end the caller's for loop without an exception, which reads
        # as a clean stream close: _watch's `error` stays False, so it re-enters the watch
        # instantly with no 10s backoff, forever, while the controller reconciles nothing
        # and the health marker still says everything is fine.
        self._mark_unhealthy(watch_type, f"failed {retries} times in a row")
        raise RuntimeError(f"Failed to watch {watch_type} after {retries} retries")

    def _get_watchers(self) -> Dict[str, Any]:
        raise NotImplementedError

    def _watch(self, watch_type, what):
        listening_logged = True
        while True:
            locked = False
            error = False
            applied = False
            try:
                for event in self._get_stream_with_retries(watch_type, what):
                    self._mark_healthy(watch_type)
                    applied = False
                    self._internal_lock.acquire()
                    locked = True
                    if not self._process_event(event):
                        self._internal_lock.release()
                        locked = False
                        continue
                    self._first_start = False

                    self._pending_apply = True
                    self._last_event_time = time()
                    self._internal_lock.release()
                    locked = False

                    while (time() - self._last_event_time) < self._debounce_delay:
                        sleep(0.1)

                    self._internal_lock.acquire()
                    locked = True

                    if (time() - self._last_event_time) < self._debounce_delay:
                        self._internal_lock.release()
                        locked = False
                        continue

                    if not self._pending_apply:
                        self._internal_lock.release()
                        locked = False
                        continue

                    self._pending_apply = False
                    self._log_event_summary()

                    try:
                        to_apply = False
                        with self._api.expect_errors():
                            while not applied:
                                waiting = self.have_to_wait()
                                self._update_settings()
                                self._instances = self.get_instances()
                                self._services = self.get_services()
                                self._extra_config, self._configs = self.get_configs()

                                if not to_apply and not self.update_needed(self._instances, self._services, self._configs, self._extra_config):
                                    self._sync_status()
                                    if locked:
                                        self._internal_lock.release()
                                        locked = False
                                    applied = True
                                    continue

                                to_apply = True
                                listening_logged = False
                                if waiting:
                                    self._logger.info("Scheduler is already applying a configuration, retrying in 1 second ...")
                                    sleep(1)
                                    continue

                                self._logger.info("Batched kubernetes event(s), deploying configuration...")
                                try:
                                    ret = self.apply_config()
                                    if not ret:
                                        self._retry_apply_later()
                                        self._logger.error("Error while deploying new configuration ...")
                                    else:
                                        self._logger.info("Successfully deployed new configuration")

                                        self._set_autoconf_loaded()
                                except BaseException as e:
                                    self._retry_apply_later()
                                    self._logger.debug(format_exc())
                                    self._logger.error(f"Exception while deploying new configuration :\n{e}")
                                applied = True
                    except BaseException:
                        if not applied:
                            # Discovery or the comparison failed: no watch event will report it again.
                            self._retry_apply_later()
                        self._logger.error(f"Exception while processing Kubernetes event ({watch_type}) :\n{format_exc()}")
                    finally:
                        if applied and not listening_logged:
                            self._logger.info("Listening for Kubernetes events ...")
                            listening_logged = True

                    if locked:
                        self._internal_lock.release()
                        locked = False
            except ApiException as e:
                if e.status != 410:
                    self._logger.debug(format_exc())
                    self._logger.error(f"API exception while reading k8s event (type = {watch_type}) :\n{e}")
                    error = True
            except BaseException as e:
                self._logger.debug(format_exc())
                self._logger.error(f"Unknown exception while reading k8s event (type = {watch_type}) :\n{e}")
                error = True
            finally:
                if locked:
                    with suppress(BaseException):
                        self._internal_lock.release()
                    locked = False

                if error is True:
                    self._logger.warning("Got exception, retrying in 10 seconds ...")
                    sleep(10)

    def process_events(self):
        self._set_autoconf_loaded()
        self._start_settings_recheck_worker()
        self._logger.info("Listening for Kubernetes events ...")
        watchers = self._get_watchers()
        self._write_expected_watch_types(watchers.keys())
        threads = [Thread(target=self._watch, args=(watch_type, watcher)) for watch_type, watcher in watchers.items()]
        backend_retry_thread = Thread(target=self._pending_backends_worker, daemon=True)
        backend_retry_thread.start()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    def _is_valid_reverse_proxy_url(self, url: str) -> bool:
        """Whether `url` would pass REVERSE_PROXY_URL's own validation.

        An Ingress path or Gateway API route path is cluster-supplied, not typed by an
        operator: a path the plugin's regex rejects must not be written into
        REVERSE_PROXY_URL_N anyway, because the reverse-proxy template falls back to "/"
        for a URL Configurator drops as invalid, silently proxying the whole site instead
        of the narrow path this rule was meant to scope. Checked here so the caller can
        skip the rule entirely with a clear warning instead."""
        # No regex means no opinion, exactly like a setting that declares none. `_settings` itself
        # is always present (`Config.__init__`, reached through `Controller`'s `super()`), and
        # `_get_setting_groups` already reads it unguarded.
        regex = self._settings.get("REVERSE_PROXY_URL", {}).get("regex")
        if not regex:
            return True
        return re_match(regex, url) is not None

    def note_missing_backend(self, namespace: str, service_name: str) -> None:
        """Record a referenced-but-not-yet-visible backend Service so the retry
        worker can poll for it and re-trigger an apply once it exists."""
        if not namespace or not service_name:
            return
        key = (namespace, service_name)
        with self._pending_backends_lock:
            entry = self._pending_backends.get(key)
            if entry is None:
                self._pending_backends[key] = {"attempts": 0.0, "next_retry_at": time() + self._pending_backends_base_delay}
                self._logger.debug(f"Queued missing backend {namespace}/{service_name} for retry")

    def _pending_backends_worker(self) -> None:
        """Background worker: retries backend Service lookups with exponential
        backoff and triggers a fresh apply cycle as soon as a queued backend
        becomes visible to a GET. Keeps running for the lifetime of the process."""
        while True:
            try:
                now = time()
                ready_keys: List[Tuple[str, str]] = []
                give_up_keys: List[Tuple[str, str]] = []
                with self._pending_backends_lock:
                    due = [(k, v) for k, v in self._pending_backends.items() if v["next_retry_at"] <= now]

                for key, entry in due:
                    namespace, service_name = key
                    try:
                        items = self._corev1.list_namespaced_service(
                            namespace,
                            watch=False,
                            field_selector=f"metadata.name={service_name}",
                            _request_timeout=API_REQUEST_TIMEOUT,
                        ).items
                    except BaseException as e:
                        self._logger.debug(f"Error polling for pending backend {namespace}/{service_name}: {e}")
                        items = []

                    if items:
                        ready_keys.append(key)
                        continue

                    with self._pending_backends_lock:
                        current = self._pending_backends.get(key)
                        if current is None:
                            continue
                        current["attempts"] += 1
                        if current["attempts"] >= self._pending_backends_max_attempts:
                            give_up_keys.append(key)
                            continue
                        current["next_retry_at"] = now + self._pending_backends_base_delay * (2 ** int(current["attempts"]))

                if ready_keys:
                    with self._pending_backends_lock:
                        for key in ready_keys:
                            self._pending_backends.pop(key, None)
                    for namespace, service_name in ready_keys:
                        self._logger.info(f"Pending backend {namespace}/{service_name} is now visible, triggering re-apply")
                    # Force the watch loop to run a fresh apply cycle.
                    with self._internal_lock:
                        self._pending_apply = True
                        # Put the event in the past so the debounce check already considers it elapsed.
                        self._last_event_time = time() - self._debounce_delay - 1
                    self._trigger_apply_if_idle()

                if give_up_keys:
                    with self._pending_backends_lock:
                        for key in give_up_keys:
                            self._pending_backends.pop(key, None)
                    for namespace, service_name in give_up_keys:
                        self._logger.warning(f"Giving up on pending backend {namespace}/{service_name} after {self._pending_backends_max_attempts} attempts")
                self._retry_deferred_apply()
            except BaseException as e:
                self._logger.debug(format_exc())
                self._logger.error(f"Error in pending backends worker: {e}")
            sleep(0.5)

    def _retry_apply_later(self) -> None:
        """Keep a failed reconciliation pending: the retry worker runs it in 10 s without another watch event."""
        self._pending_apply = True
        self._apply_retry_at = time() + 10

    def _retry_deferred_apply(self) -> None:
        """Retry an apply deferred by a busy scheduler or a failed reconciliation, even when no watch receives another event."""
        retry_at = self._apply_retry_at
        if retry_at is None or time() < retry_at:
            return
        self._apply_retry_at = None
        self._trigger_apply_if_idle()

    def _trigger_apply_if_idle(self) -> None:
        """Kick off an immediate apply cycle from outside the watch loop.

        The normal apply path lives inside `_watch` and only runs when a watch
        event wakes a thread. If the backend retry worker unblocks a previously
        dropped rule and no fresh watch event arrives, we would wait forever —
        so we run an apply directly here under the internal lock.
        """
        with self._internal_lock:
            try:
                if not self._pending_apply:
                    return
                self._pending_apply = False
                self._log_event_summary()
                self._update_settings()
                self._instances = self.get_instances()
                self._services = self.get_services()
                self._extra_config, self._configs = self.get_configs()
                if not self.update_needed(self._instances, self._services, self._configs, self._extra_config):
                    self._logger.debug("Backend retry worker: no config change detected, skipping apply")
                    self._sync_status()
                    return
                if self.have_to_wait():
                    # No watch waits on this path; retry from the worker without holding the lock.
                    self._pending_apply = True
                    self._last_event_time = time()
                    self._apply_retry_at = time() + 1
                    self._logger.debug("Backend retry worker: scheduler is already applying a configuration, retrying in 1 second ...")
                    return
                self._logger.info("Backend retry worker: deploying recovered configuration...")
                try:
                    ret = self.apply_config()
                    if not ret:
                        self._retry_apply_later()
                        self._logger.error("Backend retry worker: error while deploying new configuration")
                    else:
                        self._logger.info("Backend retry worker: successfully deployed recovered configuration")
                        self._set_autoconf_loaded()
                except BaseException as e:
                    self._retry_apply_later()
                    self._logger.debug(format_exc())
                    self._logger.error(f"Backend retry worker: exception while deploying new configuration: {e}")
            except BaseException as e:
                self._retry_apply_later()
                self._logger.debug(format_exc())
                self._logger.error(f"Backend retry worker: unexpected error: {e}")

    def _get_loadbalancer_ip(self, name: str, namespace: str) -> Optional[List[str]]:
        try:
            if not name or not namespace:
                self._logger.warning("Service name or namespace is empty, cannot retrieve LoadBalancer IP")
                return None

            if self._namespaces and namespace not in self._namespaces:
                self._logger.warning(f"Service {namespace}/{name} is not read because {namespace} is not in NAMESPACES, no address is published")
                return None

            service = self._corev1.read_namespaced_service(name=name, namespace=namespace, _request_timeout=API_REQUEST_TIMEOUT)

            if not service.spec:
                self._logger.warning(f"Service {name} in {namespace} has no spec")
                return None

            service_type = service.spec.type

            # Handle NodePort services by returning node IPs
            if service_type == "NodePort":
                self._logger.debug(f"Service {name} in {namespace} is of type NodePort, retrieving node IPs")
                try:
                    nodes = self._corev1.list_node(watch=False, _request_timeout=API_REQUEST_TIMEOUT).items
                    if not nodes:
                        self._logger.warning("No nodes found in the cluster")
                        return None

                    node_ips = []
                    for node in nodes:
                        if not node.status or not node.status.addresses:
                            continue

                        # Prefer ExternalIP, fall back to InternalIP
                        external_ip = None
                        internal_ip = None
                        for address in node.status.addresses:
                            if address.type == "ExternalIP":
                                external_ip = address.address
                            elif address.type == "InternalIP":
                                internal_ip = address.address

                        # Use ExternalIP if available, otherwise use InternalIP
                        node_ip = external_ip or internal_ip
                        if node_ip and node_ip not in node_ips:
                            node_ips.append(node_ip)

                    if node_ips:
                        self._logger.info(f"Found {len(node_ips)} node IP(s) for NodePort service {name} in {namespace}: {', '.join(node_ips)}")
                        return node_ips
                    else:
                        self._logger.warning(f"No node IPs found for NodePort service {name} in {namespace}")
                        return None

                except Exception as e:
                    self._logger.error(f"Error retrieving node IPs for NodePort service {name} in {namespace}: {e}")
                    self._logger.debug(format_exc())
                    return None

            # Handle LoadBalancer services with the existing logic
            if not service.status:
                self._logger.warning(f"Service {name} in {namespace} has no status")
                return None

            if not service.status.load_balancer:
                self._logger.warning(f"Service {name} in {namespace} has no LoadBalancer status")
                return None

            ingress_list = service.status.load_balancer.ingress
            if not ingress_list:
                self._logger.warning(f"No ingress entries found in LoadBalancer status for service {name} in {namespace}")
                return None

            ips = []
            for ingress_entry in ingress_list:
                if ingress_entry.ip:
                    self._logger.debug(f"Found LoadBalancer IP {ingress_entry.ip} for service {name} in {namespace}")
                    ips.append(ingress_entry.ip)
                elif ingress_entry.hostname:
                    self._logger.debug(f"Found LoadBalancer hostname {ingress_entry.hostname} for service {name} in {namespace}")
                    ips.append(ingress_entry.hostname)

            if ips:
                return ips

            self._logger.warning(f"No IP or hostname found in LoadBalancer ingress entries for service {name} in {namespace}")

        except ApiException as e:
            if e.status == 404:
                self._logger.warning(f"Service {name} not found in namespace {namespace}")
            else:
                self._logger.error(f"API error retrieving service {name} in {namespace}: {e.status} - {e.reason}")
                self._logger.debug(format_exc())
        except Exception as e:
            self._logger.error(f"Unexpected error retrieving LoadBalancer IP for service {name} in {namespace}: {e}")
            self._logger.debug(format_exc())

        return None

    @staticmethod
    def _is_ip_address(address: str) -> bool:
        """True for an IPv4 or IPv6 literal, False for a DNS name.

        Kubernetes keeps addresses and hostnames in separate status fields and validates the
        hostname one as an RFC 1123 name, so an IPv6 literal filed as a hostname is rejected
        with a 422. `ip_address` accepts both families; anything it refuses is a real hostname.
        """
        with suppress(ValueError):
            ip_address(address)
            return True
        return False

    def _status_patch_enabled(self) -> bool:
        return True

    def _patch_controller_status(self, ips: List[str]) -> None:
        raise NotImplementedError

    def _maybe_patch_status(self) -> None:
        if not self._status_patch_enabled():
            return

        ips = self._get_loadbalancer_ip(self._service_name, self._namespace)
        if not ips:
            return

        self._patch_controller_status(ips)

    def _sync_status(self, applied: Optional[bool] = None) -> None:
        """Report the last apply outcome; Ingress has no readiness conditions to reconcile."""

    def apply_config(self, force: bool = False) -> bool:
        try:
            result = self.apply(self._instances, self._services, configs=self._configs, first=not self._loaded, extra_config=self._extra_config, force=force)
        except BaseException:
            self._last_apply_ok = False
            self._sync_status(False)
            raise
        self._last_apply_ok = bool(result)
        if result:
            self._maybe_patch_status()
        self._sync_status(self._last_apply_ok)
        return result
