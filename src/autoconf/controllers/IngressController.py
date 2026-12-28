#!/usr/bin/env python3

from os import getenv
from traceback import format_exc
from typing import List, Optional, Set, Tuple

from kubernetes import client
from kubernetes.client.exceptions import ApiException

from controllers.KubernetesController import API_REQUEST_TIMEOUT, KubernetesController


class IngressController(KubernetesController):
    def __init__(self, *, api_client):
        super().__init__(api_client=api_client)
        self._networkingv1 = client.NetworkingV1Api(api_client=self._api_client)

        self._ingress_class = getenv("KUBERNETES_INGRESS_CLASS", "")
        if self._ingress_class:
            self._logger.info(f"Using Ingress class: {self._ingress_class}")

        self._skip_foreign_classes = getenv("KUBERNETES_SKIP_FOREIGN_CLASSES", "no").strip().lower() == "yes"
        self._ingress_controller = getenv("KUBERNETES_INGRESS_CONTROLLER", "bunkerweb.io/ingress-controller").strip()
        self._owned_ingress_keys: Set[Tuple[str, str]] = set()
        self._last_foreign_ingress_classes: Optional[Set[str]] = None
        self._ingress_classes_readable = bool(self._skip_foreign_classes and not self._ingress_class)
        if self._ingress_classes_readable:
            self._logger.info(f"Skipping Ingresses whose IngressClass does not use controller {self._ingress_controller}")

    @staticmethod
    def _ingress_class_of(ingress) -> Optional[str]:
        spec_class = getattr(ingress.spec, "ingress_class_name", None) if ingress.spec else None
        if spec_class:
            return spec_class
        annotations = (ingress.metadata.annotations or {}) if ingress.metadata else {}
        return annotations.get("kubernetes.io/ingress.class") or None

    def _foreign_ingress_classes(self) -> Optional[Set[str]]:
        """Unknown classes remain accepted only after a successful ownership lookup."""
        if not self._ingress_classes_readable:
            return None
        try:
            classes = self._networkingv1.list_ingress_class(_request_timeout=API_REQUEST_TIMEOUT).items
        except Exception as e:
            message = f"Cannot verify IngressClass ownership ({e}); reconciliation and status publication aborted. Grant get/list/watch on ingressclasses."
            self._logger.error(message)
            raise RuntimeError(message) from e
        return {c.metadata.name for c in classes if c.metadata and c.spec and c.spec.controller != self._ingress_controller}

    def _is_ingress_owned(self, ingress, foreign: Optional[Set[str]]) -> bool:
        if self._ingress_class:
            return getattr(ingress.spec, "ingress_class_name", None) == self._ingress_class
        ingress_class = self._ingress_class_of(ingress)
        return not ingress_class or foreign is None or ingress_class not in foreign

    def _get_controller_services(self, unreadable: Optional[Set[str]] = None) -> list:
        services = []
        ingresses = self._list_items(self._networkingv1.list_ingress_for_all_namespaces, self._networkingv1.list_namespaced_ingress, unreadable)
        foreign = self._foreign_ingress_classes()
        self._last_foreign_ingress_classes = foreign
        for ingress in ingresses:
            if not self._is_ingress_owned(ingress, foreign):
                self._logger.debug(
                    f"Skipping ingress {ingress.metadata.namespace}/{ingress.metadata.name} "
                    "because its ingress class belongs to another controller or is not allowed"
                )
                continue

            if self._namespaces and ingress.metadata.namespace not in self._namespaces:
                self._logger.debug(
                    f"Skipping ingress {ingress.metadata.namespace}/{ingress.metadata.name} because its namespace is not in the allowed namespaces"
                )
                continue

            if ingress.metadata.annotations and any(self._should_ignore_annotation(annotation) for annotation in ingress.metadata.annotations):
                self._logger.debug(f"Skipping ingress {ingress.metadata.namespace}/{ingress.metadata.name} because of ignored annotations")
                continue

            services.append(ingress)
        services.sort(key=lambda i: (i.metadata.namespace, i.metadata.name))
        kept = {key for key in self._owned_ingress_keys if key[0] in unreadable} if unreadable else set()
        self._owned_ingress_keys = kept | {(i.metadata.namespace, i.metadata.name) for i in services}
        return services

    def _to_services(self, controller_service) -> List[dict]:
        if not controller_service.spec or not controller_service.spec.rules:
            return []

        namespace = controller_service.metadata.namespace
        services = []
        server_names = set()

        for rule in controller_service.spec.rules:
            if not rule.host:
                self._logger.warning("Ignoring unsupported ingress rule without host.")
                continue

            service = {}
            service["SERVER_NAME"] = rule.host
            service["NAMESPACE"] = namespace
            server_names.add(rule.host)
            if not rule.http:
                services.append(service)
                continue

            for location, path in enumerate(rule.http.paths, start=self._reverse_proxy_suffix_start):  # type: ignore
                if not path.path:
                    self._logger.warning("Ignoring unsupported ingress rule without path.")
                    continue
                elif not self._is_valid_reverse_proxy_url(path.path):
                    self._logger.warning(f"Ignoring ingress rule with path {path.path!r}: not a valid REVERSE_PROXY_URL.")
                    continue
                elif not path.backend.service:
                    self._logger.warning("Ignoring unsupported ingress rule without backend service.")
                    continue
                elif not path.backend.service.port:
                    self._logger.warning("Ignoring unsupported ingress rule without backend service port.")
                    continue

                service_list = self._corev1.list_namespaced_service(
                    namespace,
                    watch=False,
                    field_selector=f"metadata.name={path.backend.service.name}",
                    _request_timeout=API_REQUEST_TIMEOUT,
                ).items

                if not service_list:
                    self._logger.warning(f"Ignoring ingress rule with service {path.backend.service.name} : service not found.")
                    self.note_missing_backend(namespace, path.backend.service.name)
                    continue

                port = 80
                if path.backend.service.port.name:
                    k8s_service = service_list[0]
                    for svc_port in k8s_service.spec.ports or []:
                        if svc_port.name == path.backend.service.port.name:
                            port = svc_port.port
                            break
                    else:
                        self._logger.warning(
                            f"Ingress {namespace}/{controller_service.metadata.name}: named port {path.backend.service.port.name} "
                            f"not found on Service {namespace}/{path.backend.service.name}, falling back to port 80."
                        )
                else:
                    port = path.backend.service.port.number

                reverse_proxy_host = f"{self._service_protocol}://{path.backend.service.name}.{namespace}.svc.{self._domain_name}"
                if port != 80:
                    reverse_proxy_host += f":{port}"

                service.update(
                    {
                        "USE_REVERSE_PROXY": "yes",
                        f"REVERSE_PROXY_HOST_{location}" if location else "REVERSE_PROXY_HOST": reverse_proxy_host,
                        f"REVERSE_PROXY_URL_{location}" if location else "REVERSE_PROXY_URL": path.path,
                    }
                )
            services.append(service)

        if controller_service.metadata.annotations:
            for service in services:
                server_name = service["SERVER_NAME"].strip().split(" ")[0]

                for annotation, value in controller_service.metadata.annotations.items():
                    if not annotation.startswith("bunkerweb.io/"):
                        continue
                    setting = annotation.replace("bunkerweb.io/", "", 1)
                    success, _ = self._api.validate_setting(setting, value=value, multisite=True)
                    if success and not setting.startswith(f"{server_name}_"):
                        if any(setting.startswith(f"{s}_") for s in server_names):
                            continue
                        if setting == "SERVER_NAME":
                            self._logger.warning("Variable SERVER_NAME can't be set globally via annotations, ignoring it")
                            continue
                        setting = f"{server_name}_{setting}"
                    service[setting] = value

                for server_name in service["SERVER_NAME"].strip().split():
                    if service.get(f"{server_name}_SERVER_TYPE", service.get("SERVER_TYPE", "http")) == "stream":
                        reverse_proxy_found = False
                        warned = False
                        # The host derived from the Ingress is unprefixed; one set by annotation is prefixed with the server name and wins.
                        prefix = f"{server_name}_" if any(key.startswith(f"{server_name}_REVERSE_PROXY_HOST") for key in service) else ""
                        for setting in service.copy():
                            if setting.startswith(f"{prefix}REVERSE_PROXY_HOST"):
                                if not reverse_proxy_found:
                                    reverse_proxy_found = True
                                    suffix = setting.removeprefix(f"{prefix}REVERSE_PROXY_HOST").removeprefix("_")
                                    stream_host = service.pop(setting).replace(f"{self._service_protocol}://", "", 1)
                                    # A stream upstream has no default port: nginx refuses "no port in upstream".
                                    if not stream_host.rpartition(":")[2].isdigit():
                                        stream_host += ":80"
                                    service[f"{prefix}REVERSE_PROXY_HOST"] = stream_host
                                    service[f"{prefix}REVERSE_PROXY_URL"] = service.pop(
                                        f"{prefix}REVERSE_PROXY_URL_{suffix}" if suffix else f"{prefix}REVERSE_PROXY_URL", "/"
                                    )
                                    continue

                                if not warned:
                                    warned = True
                                    self._logger.warning(
                                        f"Service {server_name} is a stream service, we will only use the first reverse proxy config. Ignoring all others..."
                                    )

                                del service[setting]
                            elif setting.startswith(f"{prefix}REVERSE_PROXY_URL") and setting in service:
                                del service[setting]

        if controller_service.spec.tls:
            for tls in controller_service.spec.tls:
                if tls.hosts and tls.secret_name:
                    for host in tls.hosts:
                        for service in services:
                            if host in service["SERVER_NAME"].split():
                                secrets_tls = self._corev1.list_namespaced_secret(
                                    namespace,
                                    watch=False,
                                    field_selector=f"metadata.name={tls.secret_name}",
                                    _request_timeout=API_REQUEST_TIMEOUT,
                                ).items

                                if not secrets_tls:
                                    self._logger.warning(f"Ignoring tls setting for {host} : secret {tls.secret_name} not found.")
                                    break

                                secret_tls = secrets_tls[0]
                                if not secret_tls.data:
                                    self._logger.warning(f"Ignoring tls setting for {host} : secret {tls.secret_name} contains no data.")
                                    break
                                elif "tls.crt" not in secret_tls.data or "tls.key" not in secret_tls.data:
                                    self._logger.warning(f"Ignoring tls setting for {host} : secret {tls.secret_name} is missing tls data.")
                                    break

                                service["USE_CUSTOM_SSL"] = "yes"
                                service["CUSTOM_SSL_CERT_DATA"] = secret_tls.data["tls.crt"]
                                service["CUSTOM_SSL_KEY_DATA"] = secret_tls.data["tls.key"]

        return services

    def _is_custom_event(self, kind, obj, annotations, namespace, name) -> bool:
        if kind == "IngressClass":
            return self._ingress_classes_readable
        if kind != "Ingress":
            return False
        # An Ingress adopted by the last relist must be re-evaluated even if it now belongs to another class or is gone
        if (namespace, name) in self._owned_ingress_keys:
            return True
        return self._is_ingress_owned(obj, self._last_foreign_ingress_classes)

    def _get_watchers(self):
        watchers = self._scoped_watchers(
            (
                ("pod", self._corev1.list_pod_for_all_namespaces, self._corev1.list_namespaced_pod),
                ("ingress", self._networkingv1.list_ingress_for_all_namespaces, self._networkingv1.list_namespaced_ingress),
                ("configmap", self._corev1.list_config_map_for_all_namespaces, self._corev1.list_namespaced_config_map),
                ("service", self._corev1.list_service_for_all_namespaces, self._corev1.list_namespaced_service),
                ("secret", self._corev1.list_secret_for_all_namespaces, self._corev1.list_namespaced_secret),
            )
        )
        if self._ingress_classes_readable:
            watchers["ingressclass"] = self._networkingv1.list_ingress_class
        return watchers

    def _patch_ingress_status(self, ingress, ips: List[str]) -> bool:
        if not ips:
            self._logger.warning("Cannot patch ingress without IP addresses")
            return False

        if not ingress or not ingress.metadata:
            self._logger.error("Invalid ingress object provided for status patching")
            return False

        ingress_name = ingress.metadata.name
        ingress_namespace = ingress.metadata.namespace

        if not ingress_name or not ingress_namespace:
            self._logger.error("Ingress name or namespace is empty, cannot patch status")
            return False

        patch_body = {"status": {"loadBalancer": {"ingress": []}}}

        # Add all IPs to the ingress status
        for ip in ips:
            if self._is_ip_address(ip):
                patch_body["status"]["loadBalancer"]["ingress"].append({"ip": ip})
            else:
                patch_body["status"]["loadBalancer"]["ingress"].append({"hostname": ip})

        try:
            self._networkingv1.patch_namespaced_ingress_status(
                name=ingress_name, namespace=ingress_namespace, body=patch_body, _request_timeout=API_REQUEST_TIMEOUT
            )
            self._logger.info(f"Successfully patched status of ingress {ingress_name} in namespace {ingress_namespace} with {len(ips)} address(es)")
            return True
        except ApiException as e:
            if e.status == 404:
                self._logger.warning(f"Ingress {ingress_name} not found in namespace {ingress_namespace}, skipping status patch")
            elif e.status == 403:
                self._logger.warning(f"Insufficient permissions to patch ingress {ingress_name} status in namespace {ingress_namespace}")
            elif e.status == 422:
                self._logger.error(f"Invalid patch data for ingress {ingress_name} in namespace {ingress_namespace}: {e.reason}")
                self._logger.debug(f"Patch body was: {patch_body}")
            else:
                self._logger.error(f"API error patching ingress {ingress_name} in namespace {ingress_namespace}: {e.status} - {e.reason}")
            self._logger.debug(format_exc())
            return False
        except Exception as e:
            self._logger.error(f"Unexpected error patching ingress {ingress_name} in namespace {ingress_namespace}: {e}")
            self._logger.debug(format_exc())
            return False

    def _patch_controller_status(self, ips: List[str]) -> None:
        for ingress in self._get_controller_services(unreadable=set()):
            self._patch_ingress_status(ingress, ips)
