/*
 * ModSecurity connector for nginx, http://www.modsecurity.org/
 * Copyright (c) 2015 Trustwave Holdings, Inc. (http://www.trustwave.com/)
 * Copyright (c) 2026 OWASP Foundation (http://www.owasp.org/)
 *
 * You may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * If any of the files related to licensing are missing or if you have any
 * other questions related to licensing please contact Trustwave Holdings, Inc.
 * directly using the email address security@modsecurity.org.
 *
 */

#include <ngx_config.h>

#ifndef MODSECURITY_DDEBUG
#define MODSECURITY_DDEBUG 0
#endif
#include "ddebug.h"

#include "ngx_http_modsecurity_common.h"
#include "stdio.h"
#include <ngx_core.h>
#include <ngx_http.h>
#if defined(__GLIBC__)
#include <malloc.h>
#endif

static ngx_int_t ngx_http_modsecurity_init(ngx_conf_t *cf);
static void *ngx_http_modsecurity_create_main_conf(ngx_conf_t *cf);
static char *ngx_http_modsecurity_init_main_conf(ngx_conf_t *cf, void *conf);
static void *ngx_http_modsecurity_create_conf(ngx_conf_t *cf);
static char *ngx_http_modsecurity_merge_conf(ngx_conf_t *cf, void *parent, void *child);
static char *ngx_http_modsecurity_set_enable(ngx_conf_t *cf,
    ngx_command_t *cmd, void *conf);
static void ngx_http_modsecurity_cleanup_instance(void *data);
static void ngx_http_modsecurity_cleanup_rules(void *data);
#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
static ngx_flag_t ngx_http_modsecurity_early_hints_off(ngx_array_t *predicates);
#endif


static ngx_int_t ngx_http_modsecurity_get_variable(ngx_http_request_t *r, ngx_http_variable_value_t *v, uintptr_t data);
static ngx_int_t ngx_http_modsecurity_add_variables(ngx_conf_t *cf);

static ngx_http_variable_t modsecurity_variables[] = {
    { ngx_string("modsecurity_reason"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_reason", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_unique_id"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_unique_id", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_rules"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_rules", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_msgs"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_msgs", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_matched_vars"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_matched_vars", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_matched_var_names"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_matched_var_names", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    { ngx_string("modsecurity_anomaly_score"), NULL, ngx_http_modsecurity_get_variable, (uintptr_t) "tx:bunkerweb_anomaly_score", NGX_HTTP_VAR_CHANGEABLE|NGX_HTTP_VAR_NOCACHEABLE },
    ngx_http_null_variable
};

static ngx_int_t
ngx_http_modsecurity_get_variable(ngx_http_request_t *r,
                                ngx_http_variable_value_t *v,
                                uintptr_t data)
{
    ngx_http_modsecurity_ctx_t *ctx;
    const char *var_name = (const char *)data;
    size_t len = 0;
    u_char *p;
    int rc;

    ctx = ngx_http_modsecurity_get_module_ctx(r);
    if (ctx == NULL || ctx->modsec_transaction == NULL) {
        v->not_found = 1;
        return NGX_OK;
    }

    rc = msc_get_transaction_variable(ctx->modsec_transaction, var_name, NULL, &len);

    if (rc == 0) {
        v->not_found = 1;
        return NGX_OK;
    }

    if (rc < 0) {
        return NGX_ERROR;
    }

    p = len == 0 ? (u_char *) "" : ngx_pnalloc(r->pool, len);
    if (p == NULL) {
        return NGX_ERROR;
    }

    if (len > 0) {
        rc = msc_get_transaction_variable(ctx->modsec_transaction, var_name, (char *) p, &len);
        if (rc <= 0) {
            return NGX_ERROR;
        }
    }

    v->data = p;
    v->len = len;
    v->valid = 1;
    v->no_cacheable = 1;
    v->not_found = 0;

    return NGX_OK;
}

static ngx_int_t
ngx_http_modsecurity_add_variables(ngx_conf_t *cf)
{
    ngx_http_variable_t  *var, *v;

    for (v = modsecurity_variables; v->name.len; v++) {
        var = ngx_http_add_variable(cf, &v->name, v->flags);
        if (var == NULL) {
            return NGX_ERROR;
        }

        var->get_handler = v->get_handler;
        var->data = v->data;
    }

    return NGX_OK;
}

/*
 * PCRE malloc/free workaround, based on
 * https://github.com/openresty/lua-nginx-module/blob/master/src/ngx_http_lua_pcrefix.c
 */

#if !(NGX_PCRE2)
static void *(*old_pcre_malloc)(size_t);
static void (*old_pcre_free)(void *ptr);
static ngx_pool_t *ngx_http_modsec_pcre_pool = NULL;

static void *
ngx_http_modsec_pcre_malloc(size_t size)
{
    if (ngx_http_modsec_pcre_pool) {
        return ngx_palloc(ngx_http_modsec_pcre_pool, size);
    }

    fprintf(stderr, "error: modsec pcre malloc failed due to empty pcre pool");

    return NULL;
}

static void
ngx_http_modsec_pcre_free(void *ptr)
{
    if (ngx_http_modsec_pcre_pool) {
        ngx_pfree(ngx_http_modsec_pcre_pool, ptr);
        return;
    }

#if 0
    /* this may happen when called from cleanup handlers */
    fprintf(stderr, "error: modsec pcre free failed due to empty pcre pool");
#endif

    return;
}

ngx_pool_t *
ngx_http_modsecurity_pcre_malloc_init(ngx_pool_t *pool)
{
    ngx_pool_t  *old_pool;

    if (pcre_malloc != ngx_http_modsec_pcre_malloc) {
        ngx_http_modsec_pcre_pool = pool;

        old_pcre_malloc = pcre_malloc;
        old_pcre_free = pcre_free;

        pcre_malloc = ngx_http_modsec_pcre_malloc;
        pcre_free = ngx_http_modsec_pcre_free;

        return NULL;
    }

    old_pool = ngx_http_modsec_pcre_pool;
    ngx_http_modsec_pcre_pool = pool;

    return old_pool;
}

void
ngx_http_modsecurity_pcre_malloc_done(ngx_pool_t *old_pool)
{
    ngx_http_modsec_pcre_pool = old_pool;

    if (old_pool == NULL) {
        pcre_malloc = old_pcre_malloc;
        pcre_free = old_pcre_free;
    }
}
#endif

/*
 * Release the error message handed out by msc_rules_add(), msc_rules_add_file(),
 * msc_rules_add_remote() and msc_rules_merge(). libmodsecurity allocates it with
 * strdup() and transfers the ownership to the caller; msc_rules_error_cleanup()
 * is the documented release call, available since libmodsecurity v3.0.13.
 */
static ngx_inline void
ngx_http_modsecurity_rules_error_free(const char *error)
{
    if (error == NULL) {
        return;
    }
#if defined(MODSECURITY_CHECK_VERSION)
#if MODSECURITY_VERSION_NUM >= 30130100
    msc_rules_error_cleanup(error);
#else
    free((void *) error);
#endif
#else
    free((void *) error);
#endif
}

/*
 * Copy a libmodsecurity error message into cf->pool, NUL-terminated as
 * ngx_conf_handler() prints it with "%s", and release the original.
 */
static char *
ngx_http_modsecurity_rules_error(ngx_conf_t *cf, const char *error)
{
    size_t   len;
    u_char  *rv;

    if (error == NULL) {
        return NGX_CONF_ERROR;
    }

    len = ngx_strlen(error);
    rv = ngx_pnalloc(cf->pool, len + 1);

    if (rv != NULL) {
        ngx_cpystrn(rv, (u_char *) error, len + 1);
    }

    ngx_http_modsecurity_rules_error_free(error);

    return rv != NULL ? (char *) rv : NGX_CONF_ERROR;
}

/*
 * ngx_string's are not null-terminated in common case, so we need to convert
 * them into null-terminated ones before passing to ModSecurity
 */
ngx_inline char *ngx_str_to_char(ngx_str_t a, ngx_pool_t *p)
{
    char *str = NULL;

    if (a.len == 0) {
        return NULL;
    }

    str = ngx_pnalloc(p, a.len+1);
    if (str == NULL) {
        dd("failed to allocate memory to convert space ngx_string to C string");
        /* We already returned NULL for an empty string, so return -1 here to indicate allocation error */
        return (char *)-1;
    }
    ngx_memcpy(str, a.data, a.len);
    str[a.len] = '\0';

    return str;
}


/*
 * A redirect that ngx_http_modsecurity_process_intervention() cannot apply
 * (CR or LF in the URL, which the rule may take from the request, or an
 * allocation failure) is replaced with a 500, which nginx answers with its
 * own error page: r->error_page keeps nginx from using an error_page for it
 * (ngx_http_special_response_handler()).  Otherwise a client could turn the
 * redirect into a 500 (with CR or LF) and, with an error_page for 500 to a
 * proxied location, have the request the rule matched passed on (phase 1 or
 * 2), or its response fetched again (phase 3), with no inspection: as after
 * any enforced intervention, the access handler and the filters do not
 * inspect the request again (intervention_triggered).
 */
static ngx_int_t
ngx_http_modsecurity_redirect_failed(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx)
{
    msc_update_status_code(ctx->modsec_transaction,
                           NGX_HTTP_INTERNAL_SERVER_ERROR);
    ctx->intervention_triggered = 1;
    r->error_page = 1;

    return NGX_HTTP_INTERNAL_SERVER_ERROR;
}


/*
 * Applies the intervention libModSecurity holds for the transaction.
 *
 * Returns 0 when there is nothing to do, or the HTTP status to finalize the
 * request with: the status of the rule, or 500 when the intervention cannot
 * be processed.  Once the response header is sent neither can be applied,
 * and NGX_ERROR is returned instead.  A negative value therefore means
 * r->header_sent is set.
 *
 * A post_action runs the request through the phases again after its
 * response, with r->header_sent still set from that response.  Nothing is
 * sent to the client in that pass (ngx_http_send_header() returns at once
 * for it), so the status is returned there too: it only ends the pass, as
 * "deny all" does, and its content handler does not get the request.
 *
 * A status > 0 is also kept in ctx->intervention_status.
 */
int
ngx_http_modsecurity_process_intervention (Transaction *transaction, ngx_http_request_t *r, ngx_int_t early_log)
{
    int                           rc;
    int                           status;
    ngx_uint_t                    header_sent;
    size_t                        len;
    u_char                       *url;
    ngx_table_elt_t              *location;
    ngx_http_modsecurity_ctx_t   *ctx;
    ngx_http_modsecurity_conf_t  *mcf;
    ModSecurityIntervention       intervention;

    dd("processing intervention");

    header_sent = r->header_sent && !r->post_action;

    ctx = ngx_http_modsecurity_get_module_ctx(r);
    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);

    if (ctx != NULL) {
        /* Set only when this call installs a redirect. */
        ctx->intervention_redirect = 0;
    }

    if (ctx == NULL || mcf == NULL || transaction == NULL) {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: no context, configuration or "
                      "transaction to process the intervention");
        return header_sent ? NGX_ERROR : NGX_HTTP_INTERNAL_SERVER_ERROR;
    }

    /*
     * msc_intervention() writes to the structure only when it returns 1.
     * Up to libModSecurity 3.0.12 it returns the "disruptive" field it was
     * given and sets "url" and "log" only when the rule has them, so every
     * field starts with the value libModSecurity resets it to.
     */
    ngx_memzero(&intervention, sizeof(ModSecurityIntervention));
    intervention.status = 200;

    rc = msc_intervention(transaction, &intervention);

    if (rc != 0 && rc != 1) {
        /* libModSecurity returns a C++ bool here, 0 or 1 */
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: invalid intervention result %d", rc);
        status = header_sent ? NGX_ERROR : NGX_HTTP_INTERNAL_SERVER_ERROR;
        if (status > 0) {
            /*
             * as for any status this function returns, see below, and as
             * for the 500 of ngx_http_modsecurity_redirect_failed(): nginx
             * answers it with its own page, not an error_page
             */
            msc_update_status_code(transaction, status);
            ctx->intervention_triggered = 1;
            r->error_page = 1;
        }
        goto done;
    }

    if (rc == 0 || !intervention.disruptive) {
        dd("nothing to do");
        status = 0;
        goto done;
    }

    // logging to nginx error log can be disable by setting `modsecurity_use_error_log` to off
    if (mcf->use_error_log && ctx->log_interventions_only) {
        ngx_log_error(NGX_LOG_ERR, (ngx_log_t *)r->connection->log, 0,
                      "%s (not enforced: nginx did not accept the request line)",
                      intervention.log != NULL
                      ? intervention.log : "(no log message was specified)");

    } else if (mcf->use_error_log) {
        ngx_log_error(NGX_LOG_ERR, (ngx_log_t *)r->connection->log, 0, "%s",
                      intervention.log != NULL
                      ? intervention.log : "(no log message was specified)");
    }

    if (ctx->log_interventions_only) {
        /*
         * See ngx_http_modsecurity_access_process_intervention(): logged
         * above, not enforced.  The transaction keeps the status of the
         * response nginx sends, for the audit log.
         */
        status = 0;
        goto done;
    }

    if (intervention.url != NULL)
    {
        dd("intervention -- redirecting to: %s with status code: %d", intervention.url, intervention.status);

        /*
         * libmodsecurity expands the redirect URL at run time, e.g. from
         * %{ARGS.to}, whose value is URL-decoded, and does not check it.
         * nginx writes the Location value into the response as it is, so
         * a CR or LF would end the header there. Refuse such a URL before
         * any response header is changed, and do not log it, as it would
         * carry the CR or LF into the error log. The URL is a C string:
         * this check, like the strlen() below, sees the bytes up to its
         * terminating NUL, which are all that can reach the header.
         */
        if (strpbrk(intervention.url, "\r\n") != NULL)
        {
            if (mcf->use_error_log) {
                ngx_log_error(NGX_LOG_ERR, (ngx_log_t *)r->connection->log, 0,
                    "ModSecurity: the redirect URL contains CR or LF, not redirecting");
            }
            status = header_sent
                     ? NGX_ERROR : ngx_http_modsecurity_redirect_failed(r, ctx);
            goto done;
        }

        if (header_sent)
        {
            dd("Headers are already sent. Cannot perform the redirection at this point.");
            status = NGX_ERROR;
            goto done;
        }

        /*
         * intervention.url is freed below, but the header is sent later:
         * give the header a copy from the request pool.
         */
        len = ngx_strlen(intervention.url);

        url = ngx_pnalloc(r->pool, len);
        if (url == NULL) {
            status = ngx_http_modsecurity_redirect_failed(r, ctx);
            goto done;
        }

        ngx_memcpy(url, intervention.url, len);

        /**
         * Not sure if it sane to do this indepent of the phase
         * but, here we go...
         *
         * This code cames from: http/ngx_http_special_response.c
         * function: ngx_http_send_error_page
         * src/http/ngx_http_core_module.c
         * From src/http/ngx_http_core_module.c (line 1910) i learnt
         * that location->hash should be set to 1.
         *
         */
        location = ngx_list_push(&r->headers_out.headers);
        if (location == NULL) {
            status = ngx_http_modsecurity_redirect_failed(r, ctx);
            goto done;
        }

        location->hash = 1;
#if defined(nginx_version) && nginx_version >= 1023000
        location->next = NULL;
#endif
        ngx_str_set(&location->key, "Location");
        location->value.len = len;
        location->value.data = url;

        ngx_http_clear_location(r);

        r->headers_out.location = location;

#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
        ngx_http_modsecurity_store_ctx_header(r, &location->key, &location->value);
#endif

        /*
         * The header filter does not pass the response of an intervention
         * to the library (intervention_triggered): give it the status here,
         * as for a status without a URL below, for a redirect raised before
         * the header filter, or in place of the status the filter passed.
         */
        msc_update_status_code(transaction, intervention.status);

        ctx->intervention_redirect = 1;
        ctx->intervention_triggered = 1;

        status = intervention.status;
        goto done;
    }

    if (intervention.status != 200)
    {
        /**
         * FIXME: this will bring proper response code to audit log in case
         * when e.g. error_page redirect was triggered, but there still won't be another
         * required pieces like response headers etc.
         *
         */
        msc_update_status_code(transaction, intervention.status);

        if (early_log) {
            dd("intervention -- calling log handler manually with code: %d", intervention.status);
            /*
             * The handler marks the transaction as logged before the native
             * call, so the LOG phase does not run it again, and it logs a
             * failure itself. A failed logging phase does not change the
             * intervention: the status below is returned either way.
             */
            (void) ngx_http_modsecurity_log_handler(r);
        }

        if (header_sent)
        {
            dd("Headers are already sent. Cannot perform the redirection at this point.");
            status = NGX_ERROR;
            goto done;
        }
        dd("intervention -- returning code: %d", intervention.status);

        /*
         * Every caller enforces a status > 0: when nginx serves the request
         * again (error_page), there is nothing more to inspect.  The same
         * holds for the redirect above; for the 500 that replaces a redirect
         * this function cannot apply, see
         * ngx_http_modsecurity_redirect_failed().
         */
        ctx->intervention_triggered = 1;

        status = intervention.status;
        goto done;
    }

    status = 0;

done:

    if (status > 0) {
        ctx->intervention_status = status;
    }

    /*
     * libModSecurity hands out strdup() copies of "url" and "log": the
     * caller frees them, whatever the result.  Nothing above keeps a
     * pointer to them.
     */
    if (intervention.log != NULL) {
        free(intervention.log);
    }

    if (intervention.url != NULL) {
        free(intervention.url);
    }

    return status;
}


void
ngx_http_modsecurity_cleanup(void *data)
{
    ngx_http_modsecurity_ctx_t *ctx;

    ctx = (ngx_http_modsecurity_ctx_t *) data;

    msc_transaction_cleanup(ctx->modsec_transaction);

#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    /*
     * Purge stored context headers.  Memory allocated for individual stored header
     * name/value pair will be freed automatically when r->pool is destroyed.
     */
    ngx_array_destroy(ctx->sanity_headers_out);
#endif
}


/*
 * Evaluates modsecurity_transaction_id.  A request has one set of numbered
 * regex captures ($1, $2, ...), left by the regexes run before ModSecurity
 * starts the transaction (location, server_name, "if" or "rewrite"); that
 * happens in the access phase, or in the precontent fallback.  A variable
 * in the id that runs a regex of its own (a "map" with regex keys, for
 * instance) stores its match in the same set, so a $1 read later by
 * proxy_pass, alias, proxy_set_header and others would return the map's
 * capture.  The captures are saved before the id is evaluated and
 * restored afterwards.  Named captures of the map are variables and are not
 * affected.
 */
static ngx_int_t
ngx_http_modsecurity_transaction_id(ngx_http_request_t *r,
    ngx_http_complex_value_t *id, ngx_str_t *value)
{
#if (NGX_PCRE)
    int                        *captures;
    u_char                     *captures_data;
    ngx_int_t                   rc;
    ngx_uint_t                  ncaptures;
#if defined(nginx_version) && nginx_version >= 1015008
    ngx_uint_t                  realloc_captures;
#endif
    ngx_http_core_main_conf_t  *cmcf;

    captures = r->captures;
    captures_data = r->captures_data;
    ncaptures = r->ncaptures;
#if defined(nginx_version) && nginx_version >= 1015008
    realloc_captures = r->realloc_captures;
#endif

    /*
     * A regex writes its offsets into the vector r->captures points to, in
     * place, so the vector is copied, not only the pointer.  Without
     * captures (ncaptures 0, for instance on a new request after a regex
     * location with groups that did not match) there is nothing in it to
     * keep, and nothing is copied.  The copy has the full size nginx
     * allocates (cmcf->ncaptures, see ngx_http_regex_exec()), as it becomes
     * the request's vector and later regexes write into it.
     *
     * Setting r->realloc_captures, as nginx does for cloned subrequests,
     * would avoid the copy, but a regex that then does not match leaves no
     * captures for a $1 later in the id (and before nginx 1.31.3, 0cca8e055,
     * backported to 1.30.4, a stale r->ncaptures over an uninitialized
     * vector), while nginx itself keeps the request's.  The flag (nginx
     * 1.15.8 and later) is restored all the same: a cloned subrequest may
     * share the vector and have set it, and a regex in the id clears it when
     * it allocates a vector of its own.
     */
    if (captures != NULL && ncaptures > 0) {
        cmcf = ngx_http_get_module_main_conf(r, ngx_http_core_module);

        captures = ngx_palloc(r->pool, cmcf->ncaptures * sizeof(int));
        if (captures == NULL) {
            return NGX_ERROR;
        }

        ngx_memcpy(captures, r->captures, ncaptures * sizeof(int));
    }

    rc = ngx_http_complex_value(r, id, value);

    r->captures = captures;
    r->captures_data = captures_data;
    r->ncaptures = ncaptures;
#if defined(nginx_version) && nginx_version >= 1015008
    r->realloc_captures = realloc_captures ? 1 : 0;
#endif

    return rc;
#else
    return ngx_http_complex_value(r, id, value);
#endif
}


ngx_http_modsecurity_ctx_t *
ngx_http_modsecurity_create_ctx(ngx_http_request_t *r)
{
    ngx_str_t                          s;
    u_char                            *id;
    ngx_pool_cleanup_t                *cln;
    ngx_http_modsecurity_ctx_t        *ctx;
    ngx_http_modsecurity_conf_t       *mcf;
    ngx_http_modsecurity_main_conf_t  *mmcf;

    ctx = ngx_pcalloc(r->pool, sizeof(ngx_http_modsecurity_ctx_t));
    if (ctx == NULL)
    {
        dd("failed to allocate memory for the context.");
        return NULL;
    }

    /*
     * Allocate everything that can fail before the transaction exists, so
     * that a failure leaves neither a transaction nobody frees nor a
     * half-initialised context in r->ctx.
     */
    cln = ngx_pool_cleanup_add(r->pool, 0);
    if (cln == NULL)
    {
        dd("failed to create the ModSecurity context cleanup");
        return NULL;
    }

#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    ctx->sanity_headers_out = ngx_array_create(r->pool, 12, sizeof(ngx_http_modsecurity_header_t));
    if (ctx->sanity_headers_out == NULL) {
        return NULL;
    }
#endif

    mmcf = ngx_http_get_module_main_conf(r, ngx_http_modsecurity_module);
    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);

    dd("creating transaction with the following rules: '%p' -- ms: '%p'", mcf->rules_set, mmcf->modsec);

    if (mcf->transaction_id) {
        if (ngx_http_modsecurity_transaction_id(r, mcf->transaction_id, &s)
            != NGX_OK)
        {
            return NULL;
        }

        /*
         * ngx_http_complex_value() does not NUL-terminate a value that
         * contains variables, but libmodsecurity takes a C string.
         */
        id = ngx_pnalloc(r->pool, s.len + 1);
        if (id == NULL) {
            return NULL;
        }
        ngx_memcpy(id, s.data, s.len);
        id[s.len] = '\0';

        ctx->modsec_transaction = msc_new_transaction_with_id(mmcf->modsec, mcf->rules_set, (char *) id, r->connection->log);

    } else {
        ctx->modsec_transaction = msc_new_transaction(mmcf->modsec, mcf->rules_set, r->connection->log);
    }

    if (ctx->modsec_transaction == NULL) {
        dd("failed to create the transaction");
        return NULL;
    }

    dd("transaction created");

    ctx->rules_origin = mcf->rules_origin;

    cln->handler = ngx_http_modsecurity_cleanup;
    cln->data = ctx;

    ngx_http_set_ctx(r, ctx, ngx_http_modsecurity_module);

    return ctx;
}

ngx_inline ngx_http_modsecurity_ctx_t *
ngx_http_modsecurity_get_module_ctx(ngx_http_request_t *r)
{
    ngx_http_modsecurity_ctx_t *ctx;

    /* subrequests share r->pool; the cleanup walk would find the parent's ctx */
    if (r != r->main) {
        return NULL;
    }

    ctx = ngx_http_get_module_ctx(r, ngx_http_modsecurity_module);
    if (ctx == NULL) {
        /*
         * refer <nginx>/src/http/modules/ngx_http_realip_module.c
         * if module context was reset, the original address
         * can still be found in the cleanup handler
         */
        ngx_pool_cleanup_t *cln;
        for (cln = r->pool->cleanup; cln; cln = cln->next) {
            if (cln->handler == ngx_http_modsecurity_cleanup) {
                ctx = cln->data;
                break;
            }
        }
    }
    return ctx;
}

char *
ngx_conf_set_rules(ngx_conf_t *cf, ngx_command_t *cmd, void *conf)
{
    int                                res;
    char                              *rules;
    ngx_str_t                         *value;
    const char                        *error;
    ngx_pool_t                        *old_pool;
    ngx_http_modsecurity_conf_t       *mcf = conf;
    ngx_http_modsecurity_main_conf_t  *mmcf;

    value = cf->args->elts;
    rules = ngx_str_to_char(value[1], cf->pool);

    if (rules == (char *)-1) {
        return NGX_CONF_ERROR;
    }

    old_pool = ngx_http_modsecurity_pcre_malloc_init(cf->pool);
    res = msc_rules_add(mcf->rules_set, rules, &error);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

    if (res < 0) {
        if (error == NULL) {
            return NGX_CONF_ERROR;
        }

        dd("Failed to load the rules: '%s' - reason: '%s'", rules, error);
        return ngx_http_modsecurity_rules_error(cf, error);
    }

    mmcf = ngx_http_conf_get_module_main_conf(cf, ngx_http_modsecurity_module);
    mmcf->rules_inline += res;
    mcf->rules_origin = mcf->rules_set;

    return NGX_CONF_OK;
}


char *
ngx_conf_set_rules_file(ngx_conf_t *cf, ngx_command_t *cmd, void *conf)
{
    int                                res;
    char                              *rules_set;
    ngx_str_t                         *value;
    const char                        *error;
    ngx_pool_t                        *old_pool;
    ngx_http_modsecurity_conf_t       *mcf = conf;
    ngx_http_modsecurity_main_conf_t  *mmcf;

    value = cf->args->elts;
    rules_set = ngx_str_to_char(value[1], cf->pool);

    if (rules_set == (char *)-1) {
        return NGX_CONF_ERROR;
    }

    old_pool = ngx_http_modsecurity_pcre_malloc_init(cf->pool);
    res = msc_rules_add_file(mcf->rules_set, rules_set, &error);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

    if (res < 0) {
        if (error == NULL) {
            return NGX_CONF_ERROR;
        }

        dd("Failed to load the rules from: '%s' - reason: '%s'", rules_set, error);
        return ngx_http_modsecurity_rules_error(cf, error);
    }

    mmcf = ngx_http_conf_get_module_main_conf(cf, ngx_http_modsecurity_module);
    mmcf->rules_file += res;
    mcf->rules_origin = mcf->rules_set;

    return NGX_CONF_OK;
}


char *
ngx_conf_set_rules_remote(ngx_conf_t *cf, ngx_command_t *cmd, void *conf)
{
    int                                res;
    ngx_str_t                         *value;
    const char                        *error;
    const char                        *rules_remote_key, *rules_remote_server;
    ngx_pool_t                        *old_pool;
    ngx_http_modsecurity_conf_t       *mcf = conf;
    ngx_http_modsecurity_main_conf_t  *mmcf;

    value = cf->args->elts;
    rules_remote_key = ngx_str_to_char(value[1], cf->pool);
    rules_remote_server = ngx_str_to_char(value[2], cf->pool);

    if (rules_remote_server == (char *)-1) {
        return NGX_CONF_ERROR;
    }

    if (rules_remote_key == (char *)-1) {
        return NGX_CONF_ERROR;
    }

    old_pool = ngx_http_modsecurity_pcre_malloc_init(cf->pool);
    res = msc_rules_add_remote(mcf->rules_set, rules_remote_key, rules_remote_server, &error);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

    if (res < 0) {
        if (error == NULL) {
            return NGX_CONF_ERROR;
        }

        dd("Failed to load the rules from: '%s'  - reason: '%s'", rules_remote_server, error);
        return ngx_http_modsecurity_rules_error(cf, error);
    }

    mmcf = ngx_http_conf_get_module_main_conf(cf, ngx_http_modsecurity_module);
    mmcf->rules_remote += res;
    mcf->rules_origin = mcf->rules_set;

    return NGX_CONF_OK;
}


char *ngx_conf_set_transaction_id(ngx_conf_t *cf, ngx_command_t *cmd, void *conf) {
    ngx_str_t                         *value;
    ngx_http_complex_value_t           cv;
    ngx_http_compile_complex_value_t   ccv;
    ngx_http_modsecurity_conf_t *mcf = conf;

    value = cf->args->elts;

    ngx_memzero(&ccv, sizeof(ngx_http_compile_complex_value_t));

    ccv.cf = cf;
    ccv.value = &value[1];
    ccv.complex_value = &cv;
    ccv.zero = 1;

    if (ngx_http_compile_complex_value(&ccv) != NGX_OK) {
        return NGX_CONF_ERROR;
    }

    mcf->transaction_id = ngx_palloc(cf->pool, sizeof(ngx_http_complex_value_t));
    if (mcf->transaction_id == NULL) {
        return NGX_CONF_ERROR;
    }

    *mcf->transaction_id = cv;

    return NGX_CONF_OK;
}


static ngx_conf_enum_t ngx_http_modsecurity_early_hints[] = {
    { ngx_string("drop"), NGX_HTTP_MODSECURITY_EARLY_HINTS_DROP },
    { ngx_string("pass"), NGX_HTTP_MODSECURITY_EARLY_HINTS_PASS },
    { ngx_null_string, 0 }
};


static ngx_command_t ngx_http_modsecurity_commands[] =  {
  {
    ngx_string("modsecurity"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_FLAG,
    ngx_http_modsecurity_set_enable,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, enable),
    NULL
  },
  {
    ngx_string("modsecurity_rules"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_TAKE1,
    ngx_conf_set_rules,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, enable),
    NULL
  },
  {
    ngx_string("modsecurity_rules_file"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_TAKE1,
    ngx_conf_set_rules_file,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, enable),
    NULL
  },
  {
    ngx_string("modsecurity_rules_remote"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_TAKE2,
    ngx_conf_set_rules_remote,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, enable),
    NULL
  },
  {
    ngx_string("modsecurity_transaction_id"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_TAKE1,
    ngx_conf_set_transaction_id,
    NGX_HTTP_LOC_CONF_OFFSET,
    0,
    NULL
  },
  {
    ngx_string("modsecurity_use_error_log"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_FLAG,
    ngx_conf_set_flag_slot,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, use_error_log),
    NULL
  },
  {
    ngx_string("modsecurity_early_hints"),
    NGX_HTTP_LOC_CONF|NGX_HTTP_SRV_CONF|NGX_HTTP_MAIN_CONF|NGX_CONF_TAKE1,
    ngx_conf_set_enum_slot,
    NGX_HTTP_LOC_CONF_OFFSET,
    offsetof(ngx_http_modsecurity_conf_t, early_hints),
    &ngx_http_modsecurity_early_hints
  },
  ngx_null_command
};


static ngx_http_module_t ngx_http_modsecurity_ctx = {
    NULL,                                  /* preconfiguration */
    ngx_http_modsecurity_init,             /* postconfiguration */

    ngx_http_modsecurity_create_main_conf, /* create main configuration */
    ngx_http_modsecurity_init_main_conf,   /* init main configuration */

    NULL,                                  /* create server configuration */
    NULL,                                  /* merge server configuration */

    ngx_http_modsecurity_create_conf,      /* create location configuration */
    ngx_http_modsecurity_merge_conf        /* merge location configuration */
};


ngx_module_t ngx_http_modsecurity_module = {
    NGX_MODULE_V1,
    &ngx_http_modsecurity_ctx,             /* module context */
    ngx_http_modsecurity_commands,         /* module directives */
    NGX_HTTP_MODULE,                       /* module type */
    NULL,                                  /* init master */
    NULL,                                  /* init module */
    NULL,                                  /* init process */
    NULL,                                  /* init thread */
    NULL,                                  /* exit thread */
    NULL,                                  /* exit process */
    NULL,                                  /* exit master */
    NGX_MODULE_V1_PADDING
};


/*
 * Forget the values of the variables of the request body that nginx may
 * have cached for the request (they are cacheable, and an internal redirect
 * keeps r->variables), after ngx_http_modsecurity_served_again() dropped the
 * body: so that an error_page location gets neither the body nor its length
 * through them.  A value already copied into another variable ("set") keeps
 * it.
 */
void
ngx_http_modsecurity_flush_body_variables(ngx_http_request_t *r)
{
    ngx_uint_t                  i, k;
    ngx_http_variable_t        *v;
    ngx_http_core_main_conf_t  *cmcf;
    static ngx_str_t            names[] = {
        ngx_string("content_length"),
        ngx_string("request_body"),
        ngx_string("request_body_file")
    };

    /*
     * Only a variable that the configuration uses is indexed, and only an
     * indexed one has a cached value: look the names up here, on this rare
     * path, instead of indexing them at configuration time, which would
     * make nginx cache them for every request (ngx_http_get_variable()).
     */
    cmcf = ngx_http_get_module_main_conf(r, ngx_http_core_module);
    v = cmcf->variables.elts;

    for (i = 0; i < cmcf->variables.nelts; i++) {
        for (k = 0; k < sizeof(names) / sizeof(names[0]); k++) {
            if (v[i].name.len == names[k].len
                && ngx_strncmp(v[i].name.data, names[k].data,
                               names[k].len) == 0)
            {
                r->variables[i].valid = 0;
                r->variables[i].not_found = 0;
                break;
            }
        }
    }
}


static ngx_int_t
ngx_http_modsecurity_init(ngx_conf_t *cf)
{
    ngx_http_handler_pt *h_access;
    ngx_http_handler_pt *h_rewrite;
#if defined(nginx_version) && nginx_version >= 1013004
    ngx_http_handler_pt *h_precontent;
#endif
    ngx_http_handler_pt *h_log;
    ngx_http_core_main_conf_t *cmcf;
    int rc = 0;

    cmcf = ngx_http_conf_get_module_main_conf(cf, ngx_http_core_module);
    if (cmcf == NULL)
    {
        dd("We are not sure how this returns, NGINX doesn't seem to think it will ever be null");
        return NGX_ERROR;
    }
    /**
     *
     * We want to process everything in the NGX_HTTP_ACCESS_PHASE because we need to allow 
     * ngx_http_limit_*_module to run
     *
     */

    h_access = ngx_array_push(&cmcf->phases[NGX_HTTP_ACCESS_PHASE].handlers);
    if (h_access == NULL)
    {
        dd("Not able to create a new NGX_HTTP_ACCESS_PHASE handle");
        return NGX_ERROR;
    }
    *h_access = ngx_http_modsecurity_access_handler;

    /*
     * Marks a request that enters a named location after this module has
     * ended it, see ngx_http_modsecurity_rewrite_handler().  nginx runs the
     * handlers of a phase in the reverse order of their modules, and this
     * module always comes after ngx_http_rewrite_module: a static build
     * lists it with the filter modules, which follow all other HTTP
     * modules, and ngx_module_order places a dynamic one among the filter
     * modules too.  The mark is therefore set before "rewrite", "if" or
     * "return" of the named location run.  A rewrite phase handler of a
     * third-party filter module listed after this one, or of a dynamic
     * HTTP module without a module order, runs before it, though.
     */
    h_rewrite = ngx_array_push(&cmcf->phases[NGX_HTTP_REWRITE_PHASE].handlers);
    if (h_rewrite == NULL)
    {
        dd("Not able to create a new NGX_HTTP_REWRITE_PHASE handle");
        return NGX_ERROR;
    }
    *h_rewrite = ngx_http_modsecurity_rewrite_handler;

#if defined(nginx_version) && nginx_version >= 1013004
    /*
     * Under "satisfy any" another access module can end the access phase
     * before the handler above runs; the precontent phase handler then
     * runs the request phases.  See ngx_http_modsecurity_precontent_handler().
     */
    h_precontent = ngx_array_push(
        &cmcf->phases[NGX_HTTP_PRECONTENT_PHASE].handlers);
    if (h_precontent == NULL)
    {
        dd("Not able to create a new NGX_HTTP_PRECONTENT_PHASE handle");
        return NGX_ERROR;
    }
    *h_precontent = ngx_http_modsecurity_precontent_handler;
#endif


    /**
     * Process the log phase.
     *
     * TODO: check if the log phase happens like it happens on Apache.
     *       check if last phase will not hold the request.
     *
     */
    h_log = ngx_array_push(&cmcf->phases[NGX_HTTP_LOG_PHASE].handlers);
    if (h_log == NULL)
    {
        dd("Not able to create a new NGX_HTTP_LOG_PHASE handle");
        return NGX_ERROR;
    }
    *h_log = ngx_http_modsecurity_log_handler;


#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
    {
        ngx_http_modsecurity_main_conf_t  *mmcf;

        mmcf = ngx_http_conf_get_module_main_conf(cf,
                                                  ngx_http_modsecurity_module);

        /*
         * Once per configuration, not for each level that inherits it.
         * "nginx -t" always shows it; a reload by SIGHUP logs it only
         * through the running error_log, so only at level warn, notice,
         * info or debug.
         */
        if (mmcf->early_hints_drop_file != NULL) {
            ngx_log_error(NGX_LOG_WARN, cf->log, 0,
                          "\"early_hints\" has no effect with "
                          "\"modsecurity on\" in location \"%V\" of the "
                          "server at %s:%ui "
                          "and possibly elsewhere: 103 responses are not "
                          "forwarded; set \"modsecurity_early_hints pass\" "
                          "to forward them uninspected, or "
                          "\"modsecurity_early_hints drop\" to silence "
                          "this warning",
                          &mmcf->early_hints_drop_location,
                          mmcf->early_hints_drop_file,
                          mmcf->early_hints_drop_line);
        }
    }
#endif

    rc = ngx_http_modsecurity_header_filter_init();
    if (rc != NGX_OK) {
        return rc;
    }

    rc = ngx_http_modsecurity_body_filter_init();
    if (rc != NGX_OK) {
        return rc;
    }

    return ngx_http_modsecurity_add_variables(cf);
}


static void *
ngx_http_modsecurity_create_main_conf(ngx_conf_t *cf)
{
    ngx_pool_cleanup_t                *cln;
    ngx_http_modsecurity_main_conf_t  *conf;

    conf = (ngx_http_modsecurity_main_conf_t *) ngx_pcalloc(cf->pool,
                                    sizeof(ngx_http_modsecurity_main_conf_t));

    if (conf == NULL)
    {
        return NGX_CONF_ERROR;
    }

    /*
     * set by ngx_pcalloc():
     *
     *     conf->modsec = NULL;
     *     conf->pool = NULL;
     *     conf->rules_inline = 0;
     *     conf->rules_file = 0;
     *     conf->rules_remote = 0;
     *     conf->early_hints_drop_file = NULL;
     *     conf->early_hints_drop_line = 0;
     *     conf->early_hints_drop_location = { 0, NULL };
     */

    cln = ngx_pool_cleanup_add(cf->pool, 0);
    if (cln == NULL) {
        return NGX_CONF_ERROR;
    }

    cln->handler = ngx_http_modsecurity_cleanup_instance;
    cln->data = conf;

    conf->pool = cf->pool;

    /* Create our ModSecurity instance */
    conf->modsec = msc_init();
    if (conf->modsec == NULL)
    {
        dd("failed to create the ModSecurity instance");
        return NGX_CONF_ERROR;
    }

    /* Provide our connector information to LibModSecurity */
    msc_set_connector_info(conf->modsec, MODSECURITY_NGINX_WHOAMI);
    msc_set_log_cb(conf->modsec, ngx_http_modsecurity_log);

    dd ("main conf created at: '%p', instance is: '%p'", conf, conf->modsec);

    return conf;
}


static char *
ngx_http_modsecurity_init_main_conf(ngx_conf_t *cf, void *conf)
{
    ngx_http_modsecurity_main_conf_t  *mmcf;
    mmcf = (ngx_http_modsecurity_main_conf_t *) conf;

    ngx_log_error(NGX_LOG_NOTICE, cf->log, 0,
                  "%s (rules loaded inline/local/remote: %ui/%ui/%ui)",
                  MODSECURITY_NGINX_WHOAMI, mmcf->rules_inline,
                  mmcf->rules_file, mmcf->rules_remote);
    ngx_log_error(NGX_LOG_NOTICE, cf->log, 0,
                  "libmodsecurity3 version %s.%s.%s",
                  MODSECURITY_MAJOR, MODSECURITY_MINOR, MODSECURITY_PATCHLEVEL);

    return NGX_CONF_OK;
}


static void *
ngx_http_modsecurity_create_conf(ngx_conf_t *cf)
{
    ngx_pool_cleanup_t           *cln;
    ngx_http_modsecurity_conf_t  *conf;

    conf = (ngx_http_modsecurity_conf_t *) ngx_pcalloc(cf->pool,
                                         sizeof(ngx_http_modsecurity_conf_t));

    if (conf == NULL)
    {
        dd("Failed to allocate space for ModSecurity configuration");
        return NGX_CONF_ERROR;
    }

    /*
     * set by ngx_pcalloc():
     *
     *     conf->enable = 0;
     *     conf->sanity_checks_enabled = 0;
     *     conf->rules_set = NULL;
     *     conf->rules_origin = NULL;
     *     conf->pool = NULL;
     *     conf->transaction_id = NULL;
     *     conf->early_hints_default = 0;
     */

    conf->enable = NGX_CONF_UNSET;
    conf->enable_in_location = NGX_CONF_UNSET;
    conf->rules_set = msc_create_rules_set();
    conf->pool = cf->pool;
    conf->transaction_id = NGX_CONF_UNSET_PTR;
    conf->use_error_log = NGX_CONF_UNSET;
    conf->early_hints = NGX_CONF_UNSET_UINT;
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    conf->sanity_checks_enabled = NGX_CONF_UNSET;
#endif

    cln = ngx_pool_cleanup_add(cf->pool, 0);
    if (cln == NULL) {
        dd("failed to create the ModSecurity configuration cleanup");
        return NGX_CONF_ERROR;
    }

    cln->handler = ngx_http_modsecurity_cleanup_rules;
    cln->data = conf;

    dd ("conf created at: '%p'", conf);

    return conf;
}


#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)

/*
 * nginx sends a 103 if any "early_hints" value is neither empty nor "0";
 * a value without variables is known at configuration time
 */

static ngx_flag_t
ngx_http_modsecurity_early_hints_off(ngx_array_t *predicates)
{
    ngx_uint_t                 i;
    ngx_http_complex_value_t  *cv;

    cv = predicates->elts;

    for (i = 0; i < predicates->nelts; i++) {
        if (cv[i].lengths != NULL) {
            return 0;
        }

        if (cv[i].value.len != 0
            && (cv[i].value.len != 1 || cv[i].value.data[0] != '0'))
        {
            return 0;
        }
    }

    return 1;
}

#endif


/*
 * "modsecurity": also records whether it is set in a location{} (or in a
 * location{} that encloses this one, through the merge), not only at the
 * server{} or http{} level, see enable_in_location
 */
static char *
ngx_http_modsecurity_set_enable(ngx_conf_t *cf, ngx_command_t *cmd,
    void *conf)
{
    char                         *rv;
    ngx_http_modsecurity_conf_t  *mcf = conf;

    rv = ngx_conf_set_flag_slot(cf, cmd, conf);
    if (rv != NGX_CONF_OK) {
        return rv;
    }

    if (cf->cmd_type == NGX_HTTP_LOC_CONF) {
        mcf->enable_in_location = 1;
    }

    return NGX_CONF_OK;
}


static char *
ngx_http_modsecurity_merge_conf(ngx_conf_t *cf, void *parent, void *child)
{
    ngx_http_modsecurity_conf_t *p = parent;
    ngx_http_modsecurity_conf_t *c = child;
#if defined(MODSECURITY_DDEBUG) && (MODSECURITY_DDEBUG)
    ngx_http_core_loc_conf_t *clcf = ngx_http_conf_get_module_loc_conf(cf, ngx_http_core_module);
#endif
    int rules;
    const char *error = NULL;

    dd("merging loc config [%s] - parent: '%p' child: '%p'",
        ngx_str_to_char(clcf->name, cf->pool), parent,
        child);

    dd("                  state - parent: '%d' child: '%d'",
        (int) c->enable, (int) p->enable);

    ngx_conf_merge_value(c->enable, p->enable, 0);
    ngx_conf_merge_value(c->enable_in_location, p->enable_in_location, 0);
    ngx_conf_merge_ptr_value(c->transaction_id, p->transaction_id, NULL);
    ngx_conf_merge_value(c->use_error_log, p->use_error_log, 1);

    /*
     * the http{} level is never merged itself: an unset value there is the
     * default as well
     */
    if (c->early_hints == NGX_CONF_UNSET_UINT) {
        c->early_hints_default = p->early_hints == NGX_CONF_UNSET_UINT
                                 || p->early_hints_default;
    }

    ngx_conf_merge_uint_value(c->early_hints, p->early_hints,
                              NGX_HTTP_MODSECURITY_EARLY_HINTS_DROP);

#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
    if (c->enable && c->early_hints_default) {
        ngx_http_core_srv_conf_t          *cscf;
        ngx_http_core_loc_conf_t          *eh_clcf;
        ngx_http_modsecurity_main_conf_t  *mmcf;

        /*
         * the core module is merged before this one, and nginx sets
         * cf->ctx to the server{} or location{} being merged
         */
        eh_clcf = ngx_http_conf_get_module_loc_conf(cf, ngx_http_core_module);
        mmcf = ngx_http_conf_get_module_main_conf(cf,
                                                  ngx_http_modsecurity_module);

        /*
         * only the upstream module sends a 103, for proxy_pass and
         * grpc_pass, which set the content handler while the
         * configuration is parsed: a location without one (a container
         * of nested locations, "return", static files) and the server{}
         * level itself send no 103; other handlers, such as
         * fastcgi_pass, still match, as the proxy handler is not
         * visible here
         */
        if (eh_clcf->early_hints != NULL
            && eh_clcf->handler != NULL
            && !ngx_http_modsecurity_early_hints_off(eh_clcf->early_hints)
            && mmcf->early_hints_drop_file == NULL)
        {
            cscf = ngx_http_conf_get_module_srv_conf(cf, ngx_http_core_module);

            mmcf->early_hints_drop_file = cscf->file_name;
            mmcf->early_hints_drop_line = cscf->line;
            mmcf->early_hints_drop_location = eh_clcf->name;
        }
    }
#endif
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    ngx_conf_merge_value(c->sanity_checks_enabled, p->sanity_checks_enabled, 0);
#endif

#if defined(MODSECURITY_DDEBUG) && (MODSECURITY_DDEBUG)
    dd("PARENT RULES");
    msc_rules_dump(p->rules_set);
    dd("CHILD RULES");
    msc_rules_dump(c->rules_set);
#endif
    rules = msc_rules_merge(c->rules_set, p->rules_set, &error);

    if (rules < 0) {
        return ngx_http_modsecurity_rules_error(cf, error);
    }

    if (c->rules_origin == NULL) {
        c->rules_origin = p->rules_origin;
    }

#if defined(MODSECURITY_DDEBUG) && (MODSECURITY_DDEBUG)
    dd("NEW CHILD RULES");
    msc_rules_dump(c->rules_set);
#endif
    return NGX_CONF_OK;
}


static void
ngx_http_modsecurity_cleanup_instance(void *data)
{
    ngx_pool_t                        *old_pool;
    ngx_http_modsecurity_main_conf_t  *mmcf;

    mmcf = (ngx_http_modsecurity_main_conf_t *) data;

    dd("deleting a main conf -- instance is: \"%p\"", mmcf->modsec);

    old_pool = ngx_http_modsecurity_pcre_malloc_init(mmcf->pool);
    msc_cleanup(mmcf->modsec);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

#if defined(__GLIBC__)
    /*
     * This cleanup was added first, so it runs last: the rules of the replaced
     * cycle are all freed. glibc keeps them in its bins, where each new worker
     * would rewrite, and so copy, those pages; give them back before it forks.
     * Trimmed chunks are still unsorted: the first large malloc() of each child
     * would sort them and write every header, one private page per chunk, more
     * at each reload. Sort them here; one call places at most 10000 of them.
     */
    if (ngx_process != NGX_PROCESS_WORKER && ngx_process != NGX_PROCESS_HELPER) {
        ngx_uint_t  i;

        malloc_trim(0);

        for (i = 0; i < 64; i++) {
            void *volatile chunk = malloc(4096);
            free(chunk);
        }
    }
#endif
}


static void
ngx_http_modsecurity_cleanup_rules(void *data)
{
    ngx_pool_t                   *old_pool;
    ngx_http_modsecurity_conf_t  *mcf;

    mcf = (ngx_http_modsecurity_conf_t *) data;

    /*
     * An exiting worker keeps its rules. Their pages are shared with the
     * master, and freeing them would copy them into every old worker just
     * before the kernel takes the whole process back. The master (and a
     * single process) still frees them when a reload replaces the cycle.
     */
    if (ngx_process == NGX_PROCESS_WORKER
        || ngx_process == NGX_PROCESS_HELPER)
    {
        return;
    }

    dd("deleting a loc conf -- RuleSet is: \"%p\"", mcf->rules_set);

    old_pool = ngx_http_modsecurity_pcre_malloc_init(mcf->pool);
    msc_rules_cleanup(mcf->rules_set);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);
}


/* vi:set ft=c ts=4 sw=4 et fdm=marker: */
