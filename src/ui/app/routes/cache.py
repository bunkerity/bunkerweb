from io import BytesIO
from json import JSONDecodeError, loads
from urllib.parse import unquote

from flask import Blueprint, Response, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from common_utils import is_sensitive_job_cache_file  # type: ignore
from app.dependencies import API_CLIENT, BW_CONFIG
from app.i18n import translated
from app.api_client import ApiClientError, ApiUnavailableError
from app.utils import flash, is_readonly_request

cache = Blueprint("cache", __name__)

SHOWN_FILE_TYPES = ("text/plain", "text/html", "text/css", "text/javascript", "application/json", "application/xml")


@cache.route("/cache", methods=["GET"])
@login_required
def cache_page():
    service = request.args.get("service", "")
    cache_plugin = request.args.get("plugin", "")
    cache_job_name = request.args.get("job_name", "")
    try:
        caches = API_CLIENT.get_cache_files()
    except (ApiClientError, ApiUnavailableError) as e:
        flash(translated("cache.flash.error_fetching_cache_files", message=e.message) or f"Error fetching cache files: {e.message}", "error")
        caches = []

    return render_template(
        "cache.html",
        caches=caches,
        services=BW_CONFIG.get_config(global_only=True, methods=False, with_drafts=True, filtered_settings=("SERVER_NAME",))["SERVER_NAME"],
        cache_service=service,
        cache_plugin=cache_plugin,
        cache_job_name=cache_job_name,
    )


@cache.route("/cache/<string:service>/<string:plugin_id>/<string:job_name>/<string:file_name>", methods=["GET"])
@login_required
def cache_view(service: str, plugin_id: str, job_name: str, file_name: str):
    if file_name.startswith("folder:"):
        file_name = file_name.replace("_", "/")
    else:
        file_name = secure_filename(file_name)

    # Super administrators only (`admin`, not an assigned admin role). The UI reaches the API with the admin API_TOKEN, so
    # the API cannot tell who is looking: decide here, on the normalised name, before the API is asked at all.
    super_admin = bool(current_user.admin)
    if not super_admin and is_sensitive_job_cache_file(file_name, plugin_id, job_name):
        return Response("Forbidden", status=403)

    download = request.args.get("download", False)

    try:
        if download:
            resp = API_CLIENT.get_cache_file(service, plugin_id, job_name, file_name, download=True)
            # The API looks the row up with the database collation, so it may carry other spellings than the request (case,
            # trailing spaces): decide again on the stored names it reports, before any byte leaves.
            if not super_admin and is_sensitive_job_cache_file(
                unquote(resp.headers.get("X-BW-Cache-File", file_name)),
                unquote(resp.headers.get("X-BW-Cache-Plugin", plugin_id)),
                unquote(resp.headers.get("X-BW-Cache-Job", job_name)),
            ):
                return Response("Forbidden", status=403)
            return send_file(BytesIO(resp.content), as_attachment=True, download_name=file_name)

        data = API_CLIENT.get_cache_file(service, plugin_id, job_name, file_name)
        cache_file = data.get("file", {})
        if not super_admin and is_sensitive_job_cache_file(
            cache_file.get("file_name", file_name), cache_file.get("plugin", plugin_id), cache_file.get("job_name", job_name)
        ):
            return Response("Forbidden", status=403)
        cache_content = cache_file.get("data", "")
        return render_template("cache_view.html", cache_file=cache_content)
    except ApiClientError as e:
        if e.status_code == 404:
            # One whole sentence with and without the service: a translated fragment is still a fragment.
            flash(
                translated(
                    "cache.flash.cache_file_job_plugin_not_found_service" if service != "global" else "cache.flash.cache_file_job_plugin_not_found",
                    file_name=file_name,
                    job_name=job_name,
                    plugin_id=plugin_id,
                    service=service,
                )
                or f"Cache file {file_name} from job {job_name}, plugin {plugin_id}{f', service {service}' if service != 'global' else ''} not found",
                "error",
                save=False,
            )
            return redirect(url_for("cache.cache_page"))
        flash(translated("cache.flash.error_fetching_cache_file", message=e.message) or f"Error fetching cache file: {e.message}", "error", save=False)
        return redirect(url_for("cache.cache_page"))
    except ApiUnavailableError as e:
        flash(translated("cache.flash.api_unavailable", message=e.message) or f"API unavailable: {e.message}", "error", save=False)
        return redirect(url_for("cache.cache_page"))


@cache.route("/cache/delete", methods=["POST"])
@login_required
def cache_delete_bulk():
    if API_CLIENT.readonly:
        return Response(translated("flash.database_read_only_mode") or "Database is in read-only mode", status=403)
    if is_readonly_request(API_CLIENT.readonly):
        return Response(translated("flash.do_not_have_write_permission") or "You do not have the write permission", status=403)

    try:
        cache_files = loads(request.form.get("cache_files", "[]"))
    except JSONDecodeError:
        return Response(translated("cache.flash.invalid_cache_files_parameter") or "Invalid cache files parameter", status=400)

    if not cache_files:
        return Response(translated("cache.flash.no_cache_files_selected") or "No cache files selected", status=400)

    if not isinstance(cache_files, list) or not all(
        isinstance(item, dict) and all(isinstance(item.get(key, ""), str) for key in ("fileName", "jobName", "plugin")) for item in cache_files
    ):
        return Response(translated("cache.flash.invalid_cache_files_parameter") or "Invalid cache files parameter", status=400)

    # Sensitive files are deleted by super administrators only, as on 1.6: the names the request sent are checked here, the
    # stored rows by the API (`include_sensitive`), since the database collation can match other spellings.
    super_admin = bool(current_user.admin)
    allowed, restricted = [], []
    for item in cache_files:
        file_name = item.get("fileName", "")
        if file_name.startswith("folder:"):
            file_name = file_name.replace("_", "/")
        if not super_admin and is_sensitive_job_cache_file(file_name, item.get("plugin", ""), item.get("jobName", "")):
            restricted.append(translated("cache.flash.cache_file_restricted", file_name=file_name) or f"Cache file {file_name} is restricted to administrators")
        else:
            allowed.append(item)

    try:
        result = API_CLIENT.delete_cache_files(allowed, include_sensitive=super_admin) if allowed else {}
        deleted_count = result.get("deleted", 0)
        errors = restricted + result.get("errors", [])

        if errors:
            flash(
                translated("cache.flash.deleted_files_errors", deleted_count=deleted_count, len=len(errors), value="; ".join(errors))
                or f"Deleted {deleted_count} files with {len(errors)} errors: {'; '.join(errors)}",
                "warning",
                save=False,
            )
        else:
            # `flash()`, not `flask_flash(..., "success")`: see the identical fix in
            # `routes/web_cache.py` (M24) -- there is no `flash.success` catalog key.
            flash(
                translated(
                    "cache.flash.successfully_deleted_cache_file" if deleted_count == 1 else "cache.flash.successfully_deleted_cache_files",
                    deleted_count=deleted_count,
                )
                or f"Successfully deleted {deleted_count} cache file{'s' if deleted_count != 1 else ''}"
            )
    except (ApiClientError, ApiUnavailableError) as e:
        flash(translated("cache.flash.error_deleting_cache_files", message=e.message) or f"Error deleting cache files: {e.message}", "error", save=False)

    return redirect(url_for("cache.cache_page"))
