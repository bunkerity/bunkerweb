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


void
ngx_http_modsecurity_log(void *log, const void* data)
{
    const char *msg;
    if (log == NULL) {
        return;
    }
    msg = (const char *) data;

    ngx_log_error(NGX_LOG_WARN, (ngx_log_t *)log, 0, "%s", msg);
}


/*
 * Runs the native logging phase (phase 5 rules and the audit log) of the
 * request's transaction. It is called from the NGINX LOG phase and, for an
 * intervention in the access phase, from
 * ngx_http_modsecurity_process_intervention() ("early logging").
 *
 * msc_process_logging() runs at most once per transaction, whether the first
 * attempt succeeded or not; later calls return the stored result. NGX_ERROR
 * means that the native logging phase did not report success. NGX_OK only
 * means that it returned 1: libModSecurity does not report whether an audit
 * log record was written. NGINX ignores the result of LOG phase handlers, so
 * a failure here never changes a response.
 */
ngx_int_t
ngx_http_modsecurity_log_handler(ngx_http_request_t *r)
{
    int                           ret;
    ngx_pool_t                   *old_pool;
    ngx_http_modsecurity_ctx_t   *ctx;

    dd("catching a new _log_ phase handler");

    /*
    if (r->method != NGX_HTTP_GET &&
        r->method != NGX_HTTP_POST && r->method != NGX_HTTP_HEAD) {
        dd("ModSecurity is not ready to deal with anything different from " \
            "POST, GET or HEAD");
        return NGX_OK;
    }
    */
    ctx = ngx_http_modsecurity_get_module_ctx(r);

    dd("recovering ctx: %p", ctx);

    if (ctx == NULL) {
        dd("ModSecurity not enabled or error occurred");
        return NGX_OK;
    }

    if (ctx->logged) {
        dd("already logged earlier");
        return ctx->native_logging_failed ? NGX_ERROR : NGX_OK;
    }

    /*
     * Claim the attempt before the native call, so that a call re-entering
     * from a libModSecurity callback cannot run the logging phase again. Until
     * msc_process_logging() returns 1 the attempt counts as failed.
     */
    ctx->logged = 1;
    ctx->native_logging_failed = 1;

    if (ctx->modsec_transaction == NULL) {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: no transaction to run the logging "
                      "phase for");
        return NGX_ERROR;
    }

    /*
     * The body filter runs the response body phase when it sees the last
     * buffer. A response which ends without one (the upstream closed the
     * connection prematurely, the client went away) never gets there,
     * although what was received so far has already been passed on to the
     * client. It is too late to block, but the data still has to be
     * inspected and logged.
     *
     * As before, there is no response body phase for a response which
     * nginx marks header only (HEAD, and a 204 or 304: over HTTP/1 only
     * one without a status line, e.g. one that nginx itself makes), for a
     * response replaced after a phase 1
     * intervention, for an upgraded connection (101: a clean close passes
     * the last buffer through the body filter, a timeout or an error does
     * not), nor when the request has sent no response at all
     * (r->header_sent: no_response_body is only recorded once a header
     * went out, e.g. not for "return 444").
     *
     * Header only and the 101 come from ctx->no_response_body, which the
     * header filter records after nginx's own header filters: a post_action
     * sets r->header_only and may change the status and r->upstream before
     * the log phase, so neither can be read here.
     *
     * A subrequest gets no ctx (ngx_http_modsecurity_get_module_ctx()),
     * also when logged with "log_subrequest on": r == r->main is only a
     * safeguard.
     *
     * After a post_action, r has the loc conf of the post_action location:
     * modsecurity_use_error_log is the one saved by the header filter.
     */
    if (r == r->main && ctx->processed && !ctx->response_body_processed
        && r->header_sent && !ctx->no_response_body
        && !ctx->intervention_triggered)
    {
        ModSecurityIntervention       intervention;

        dd("response body was not processed, calling "
           "msc_process_response_body for %p", ctx);

        old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
        msc_process_response_body(ctx->modsec_transaction);
        ngx_http_modsecurity_pcre_malloc_done(old_pool);
        ctx->response_body_processed = 1;

        /*
         * A pending intervention would stop the rules of the logging phase:
         * take it, and log it.  It cannot be applied, so it must not change
         * the status the transaction logs either, as
         * ngx_http_modsecurity_process_intervention() would.
         */
        ngx_memzero(&intervention, sizeof(ModSecurityIntervention));
        intervention.status = 200;

        if (msc_intervention(ctx->modsec_transaction, &intervention) > 0) {
            if (ctx->use_error_log) {
                ngx_log_error(NGX_LOG_ERR, r->connection->log, 0, "%s",
                              intervention.log ? intervention.log
                              : "(no log message was specified)");
            }

            ngx_log_error(NGX_LOG_WARN, r->connection->log, 0,
                          "ModSecurity: the response body phase ran after "
                          "the response was sent, the intervention could "
                          "not be applied");
        }

        if (intervention.log != NULL) {
            free(intervention.log);
        }

        if (intervention.url != NULL) {
            free(intervention.url);
        }
    }

    dd("calling msc_process_logging for %p", ctx);
    old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
    ret = msc_process_logging(ctx->modsec_transaction);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

    /* 1 is success and 0 failure; anything else is outside the API contract */
    if (ret != 1) {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: the logging phase %s (%d)",
                      ret == 0 ? "failed" : "returned an unexpected result",
                      ret);
        return NGX_ERROR;
    }

    ctx->native_logging_failed = 0;

    return NGX_OK;
}
