"""api/app/schemas.py — Pydantic request models and their validators.

Pure logic (stdlib + pydantic), imported as the top-level ``schemas`` module via
``src/api/app`` on the path (the API conftest adds it). No DB, runs once.
"""

import pytest
from pydantic import ValidationError

import schemas  # type: ignore  (src/api/app on sys.path)


class TestConfigTypeHelpers:
    def test_normalize_config_type(self):
        assert schemas.normalize_config_type("Server-HTTP") == "server_http"

    def test_validate_config_name(self):
        assert schemas.validate_config_name("my_config-1") is None
        assert schemas.validate_config_name("bad name!") is not None
        assert schemas.validate_config_name("") is not None


class TestBanRequest:
    def test_defaults(self):
        b = schemas.BanRequest(ip="1.2.3.4")
        assert (b.exp, b.reason, b.service) == (86400, "api", None)

    def test_strips_ip(self):
        assert schemas.BanRequest(ip="  1.2.3.4  ").ip == "1.2.3.4"

    def test_normalizes_ipv6(self):
        # The runtime keys its bans on nginx's $remote_addr, always the compressed form: an
        # uncompressed address stored verbatim bans nothing.
        assert schemas.BanRequest(ip="2001:0DB8::0001").ip == "2001:db8::1"
        assert schemas.UnbanRequest(ip="2001:0DB8::0001").ip == "2001:db8::1"

    def test_invalid_ip(self):
        with pytest.raises(ValidationError):
            schemas.BanRequest(ip="not-an-ip")

    def test_negative_exp(self):
        with pytest.raises(ValidationError):
            schemas.BanRequest(ip="1.2.3.4", exp=-1)


class TestConfigCreateRequest:
    def test_type_normalized(self):
        assert schemas.ConfigCreateRequest(type="Server-HTTP", name="x", data="d").type == "server_http"

    def test_service_global_becomes_none(self):
        assert schemas.ConfigCreateRequest(service="global", type="http", name="x", data="d").service is None

    def test_invalid_type(self):
        with pytest.raises(ValidationError):
            schemas.ConfigCreateRequest(type="bogus", name="x", data="d")

    def test_invalid_name(self):
        with pytest.raises(ValidationError):
            schemas.ConfigCreateRequest(type="http", name="bad name!", data="d")


class TestBulkMethodValidator:
    @pytest.mark.parametrize("method", ["autoconf", "scheduler", "manual", "ui", "api", "wizard"])
    def test_allowed(self, method):
        assert schemas.SaveConfigRequest(config={}, method=method).method == method
        assert schemas.BulkSaveCustomConfigsRequest(custom_configs=[], method=method).method == method

    def test_api_is_allowed_because_the_ui_saves_an_api_service_under_its_own_method(self):
        """`routes/services.py` keeps the service's method (`api` for one created through the API) for the whole save."""
        assert "api" in schemas._ALLOWED_BULK_METHODS

    @pytest.mark.parametrize("method", ["bogus", "download", ""])
    def test_disallowed(self, method):
        with pytest.raises(ValidationError):
            schemas.SaveConfigRequest(config={}, method=method)
        with pytest.raises(ValidationError):
            schemas.BulkSaveCustomConfigsRequest(custom_configs=[], method=method)


class TestBulkCustomConfigsScope:
    def test_services_is_optional_and_carried(self):
        assert schemas.BulkSaveCustomConfigsRequest(custom_configs=[], method="api").services is None
        assert schemas.BulkSaveCustomConfigsRequest(custom_configs=[], method="api", services=["a.example.com"]).services == ["a.example.com"]


class TestInstanceBulkMethodValidator:
    """`PUT /instances/bulk` is a DELETE-by-method plus a re-INSERT from the environment.

    "ui" stays allowed for the *config* save (the UI really does save global settings under that
    method) but must not reach the instance reconcile: a bulk call carrying it would delete every
    control-plane-owned row, and an enrolled row's credential has no environment to come back from.
    """

    @pytest.mark.parametrize("method", ("autoconf", "scheduler", "wizard"))
    def test_the_methods_that_actually_reconcile_are_allowed(self, method):
        assert schemas.BulkUpdateInstancesRequest(instances=[], method=method).method == method

    def test_ui_is_refused_for_instances_but_still_fine_for_a_config_save(self):
        with pytest.raises(ValidationError):
            schemas.BulkUpdateInstancesRequest(instances=[], method="ui")
        assert schemas.SaveConfigRequest(config={}, method="ui").method == "ui"
        # `manual` joined `"ui"` here when environment-declared instances became enrollable: the
        # bulk route is a DELETE-by-method, so a call omitting an enrolled manual row would drop the
        # credential the control plane minted for it. A config save under `manual` is still fine.
        with pytest.raises(ValidationError):
            schemas.BulkUpdateInstancesRequest(instances=[], method="manual")
        assert schemas.SaveConfigRequest(config={}, method="manual").method == "manual"

    def test_api_is_refused_for_instances_whatever_the_config_save_accepts(self):
        """Widening the config-save set for `api` must not widen the instance reconcile, a DELETE-by-method of enrollable rows."""
        with pytest.raises(ValidationError):
            schemas.BulkUpdateInstancesRequest(instances=[], method="api")
        assert schemas.SaveConfigRequest(config={}, method="api").method == "api"


class TestPatternsAndAliases:
    def test_instance_status_ok(self):
        assert schemas.InstanceStatusRequest(status="up").status == "up"

    def test_instance_status_bad(self):
        with pytest.raises(ValidationError):
            schemas.InstanceStatusRequest(status="bogus")

    def test_dispatch_job_async_alias(self):
        j = schemas.DispatchJobItem(
            name="job",
            plugin_id="pl",
            file="job.py",
            path="/x",
            every="hour",
            **{"async": True},
        )
        assert j.run_async is True

    def test_dispatch_job_bad_file_pattern(self):
        with pytest.raises(ValidationError):
            schemas.DispatchJobItem(name="job", plugin_id="pl", file="job.sh", path="/x", every="hour")

    def test_external_plugins_type_alias(self):
        assert schemas.UpdateExternalPluginsRequest(plugins=[], **{"_type": "pro"}).plugin_type == "pro"

    def test_external_plugins_bad_type(self):
        with pytest.raises(ValidationError):
            schemas.UpdateExternalPluginsRequest(plugins=[], **{"_type": "bogus"})

    def test_plugin_enabled_request_bool(self):
        assert schemas.PluginEnabledRequest(enabled=True).enabled is True
        assert schemas.PluginEnabledRequest(enabled=False).enabled is False

    def test_plugin_enabled_request_requires_enabled(self):
        with pytest.raises(ValidationError):
            schemas.PluginEnabledRequest()


class TestGlobalSettingsUpdate:
    def test_scalars_ok(self):
        m = schemas.GlobalSettingsUpdate({"A": "1", "B": 2, "C": True, "D": None})
        assert m.root["B"] == 2

    def test_rejects_nested(self):
        with pytest.raises(ValidationError):
            schemas.GlobalSettingsUpdate({"A": {"nested": 1}})


class TestWebCachePurgeRequest:
    def test_all_scope_needs_no_urls(self):
        assert schemas.WebCachePurgeRequest(scope="all").model_dump(exclude_none=True) == {"scope": "all"}

    @pytest.mark.parametrize("payload", [{}, {"scope": "url"}, {"scope": "url", "urls": []}])
    def test_url_scope_requires_urls(self, payload):
        with pytest.raises(ValidationError, match="requires a non-empty 'urls' list"):
            schemas.WebCachePurgeRequest(**payload)

    def test_url_is_trimmed(self):
        request = schemas.WebCachePurgeRequest(scope="url", urls=[{"url": " https://example.com/asset.js "}])
        assert request.model_dump(exclude_none=True) == {
            "scope": "url",
            "urls": [{"url": "https://example.com/asset.js"}],
        }

    @pytest.mark.parametrize(
        ("url", "canonical"),
        [
            ("HTTPS://Example.COM?x=1", "https://example.com/?x=1"),
            ("HTTPS://Example.COM?", "https://example.com/?"),
            ("http://Example.COM:8080", "http://example.com:8080/"),
            ("https://[2001:DB8::1]:8443/a", "https://[2001:db8::1]:8443/a"),
        ],
    )
    def test_url_is_canonicalized_for_lua_cache_key_reconstruction(self, url, canonical):
        request = schemas.WebCachePurgeRequest(scope="url", urls=[{"url": url}])
        assert request.urls[0].url == canonical

    @pytest.mark.parametrize(
        "url",
        ["/asset.js", "example.com/asset.js", "ftp://example.com/asset.js", "http://"],
    )
    def test_url_must_be_absolute_http(self, url):
        with pytest.raises(ValidationError, match=r"absolute HTTP\(S\) URL"):
            schemas.WebCachePurgeRequest(scope="url", urls=[{"url": url}])

    @pytest.mark.parametrize(
        "url",
        ["https://user@example.com/a", "https://example.com/a#section", "https://example.com/a#", "https://example.com:0/a"],
    )
    def test_url_rejects_authority_or_request_parts_that_cannot_match_cache_key(self, url):
        with pytest.raises(ValidationError):
            schemas.WebCachePurgeRequest(scope="url", urls=[{"url": url}])

    def test_bulk_and_field_sizes_are_capped(self):
        with pytest.raises(ValidationError):
            schemas.WebCachePurgeRequest(scope="url", urls=[{"url": "https://example.com/"}] * 101)
        with pytest.raises(ValidationError):
            schemas.WebCachePurgeRequest(scope="url", urls=[{"url": "https://example.com/" + "a" * 8192}])
        with pytest.raises(ValidationError):
            schemas.WebCachePurgeRequest(scope="url", urls=[{"url": "https://example.com/", "key": "$host" * 1025}])


class TestCertificateRequests:
    def test_selfsigned_defaults_and_normalization(self):
        request = schemas.CertificateCreateRequest(
            source="selfsigned",
            name=" cert ",
            common_name=" example.com ",
            sans=["example.com", "example.com", "www.example.com"],
        )
        assert request.name == "cert"
        assert request.common_name == "example.com"
        assert request.sans == ["example.com", "www.example.com"]
        assert request.key_type == "ec"

    def test_letsencrypt_requires_service(self):
        with pytest.raises(ValidationError, match="requires at least one service_id"):
            schemas.CertificateCreateRequest(source="letsencrypt", name="cert", common_name="example.com")

    def test_metadata_rejects_secrets(self):
        with pytest.raises(ValidationError, match="must not contain credentials"):
            schemas.CertificateCreateRequest(
                source="selfsigned",
                name="cert",
                common_name="example.com",
                renewal_metadata={"api_token": "secret"},
            )

        with pytest.raises(ValidationError, match="must not contain credentials"):
            schemas.CertificateCreateRequest(
                source="selfsigned",
                name="cert",
                common_name="example.com",
                renewal_metadata={"providers": [{"password": "secret"}]},
            )

    @pytest.mark.parametrize("key", ["cache_checksum", "cert_name", "legacy", "managed_by", "service_ids"])
    def test_metadata_rejects_provider_owned_keys(self, key):
        with pytest.raises(ValidationError, match="provider-managed"):
            schemas.CertificateUpdateRequest(renewal_metadata={key: "caller-controlled"})


class TestInstanceTlsValidators:
    def test_tls_mode_normalized(self):
        assert schemas.InstanceCreateRequest(hostname="bw-1", tls_mode="PINNED", tls_fingerprint="ab" * 32).tls_mode == "pinned"
        assert schemas.InstanceUpdateRequest(tls_mode="off").tls_mode == "off"

    def test_tls_mode_invalid(self):
        with pytest.raises(ValidationError):
            schemas.InstanceCreateRequest(hostname="bw-1", tls_mode="verify")

    def test_tls_fingerprint_strips_colons_and_lowercases(self):
        raw = ":".join(["AB"] * 32)  # 64 hex chars, colon-separated, uppercase
        assert schemas.InstanceCreateRequest(hostname="bw-1", tls_fingerprint=raw).tls_fingerprint == "ab" * 32

    def test_tls_fingerprint_invalid_length(self):
        with pytest.raises(ValidationError):
            schemas.InstanceCreateRequest(hostname="bw-1", tls_fingerprint="deadbeef")

    def test_tls_fingerprint_non_hex(self):
        with pytest.raises(ValidationError):
            schemas.InstanceCreateRequest(hostname="bw-1", tls_fingerprint="z" * 64)

    def test_credential_write_field_accepted(self):
        assert schemas.InstanceCreateRequest(hostname="bw-1", credential="tok").credential == "tok"

    @pytest.mark.parametrize("model", [schemas.InstanceCreateRequest, schemas.InstanceUpdateRequest])
    def test_pinned_mode_requires_a_fingerprint(self, model):
        kwargs = {"hostname": "bw-1"} if model is schemas.InstanceCreateRequest else {}
        with pytest.raises(ValidationError, match="tls_fingerprint is required"):
            model(**kwargs, tls_mode="pinned")

    def test_an_explicit_empty_fingerprint_remains_distinguishable(self):
        request = schemas.InstanceUpdateRequest(tls_mode="off", tls_fingerprint="")
        assert request.tls_fingerprint is None
        assert "tls_fingerprint" in request.model_fields_set
