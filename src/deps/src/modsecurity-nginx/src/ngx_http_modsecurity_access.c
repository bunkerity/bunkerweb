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

#define NGX_HTTP_MODSECURITY_FILE_READ_SIZE  65536


/*
 * Set by bw_modsec_refuse() in a process that does not have the current rules:
 * a request that would start a transaction here is ended with a 503 instead.
 */
static ngx_uint_t  ngx_http_modsecurity_refusing;


void
bw_modsec_refuse(int on)
{
    ngx_http_modsecurity_refusing = (on != 0);
}

void
ngx_http_modsecurity_request_read(ngx_http_request_t *r)
{
    ngx_http_modsecurity_ctx_t *ctx;

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (ctx == NULL) {
        ngx_log_error(NGX_LOG_ALERT, r->connection->log, 0,
                      "ModSecurity: no context in the request body "
                      "post handler");
        ngx_http_finalize_request(r, NGX_HTTP_INTERNAL_SERVER_ERROR);
        return;
    }

    if (ctx->waiting_more_body)
    {
        ctx->waiting_more_body = 0;
        r->write_event_handler = ngx_http_core_run_phases;
        ngx_http_core_run_phases(r);
    }
}


/*
 * The HTTP/1.x parser sets r->method as soon as it has read a known method,
 * and r->method_name only once the request line is complete: a request line
 * rejected after the method keeps only the former (HTTP/2 and HTTP/3 store
 * the name first).  Empty for NGX_HTTP_UNKNOWN, e.g. HTTP/2 without :method.
 */
static ngx_str_t
ngx_http_modsecurity_method_name(ngx_http_request_t *r)
{
    ngx_uint_t  i;
    static struct {
        ngx_uint_t  method;
        ngx_str_t   name;
    } methods[] = {
        { NGX_HTTP_GET, ngx_string("GET") },
        { NGX_HTTP_HEAD, ngx_string("HEAD") },
        { NGX_HTTP_POST, ngx_string("POST") },
        { NGX_HTTP_PUT, ngx_string("PUT") },
        { NGX_HTTP_DELETE, ngx_string("DELETE") },
        { NGX_HTTP_MKCOL, ngx_string("MKCOL") },
        { NGX_HTTP_COPY, ngx_string("COPY") },
        { NGX_HTTP_MOVE, ngx_string("MOVE") },
        { NGX_HTTP_OPTIONS, ngx_string("OPTIONS") },
        { NGX_HTTP_PROPFIND, ngx_string("PROPFIND") },
        { NGX_HTTP_PROPPATCH, ngx_string("PROPPATCH") },
        { NGX_HTTP_LOCK, ngx_string("LOCK") },
        { NGX_HTTP_UNLOCK, ngx_string("UNLOCK") },
        { NGX_HTTP_PATCH, ngx_string("PATCH") },
        { NGX_HTTP_TRACE, ngx_string("TRACE") },
#ifdef NGX_HTTP_CONNECT
        { NGX_HTTP_CONNECT, ngx_string("CONNECT") },
#endif
    };

    if (r->method_name.len) {
        return r->method_name;
    }

    for (i = 0; i < sizeof(methods) / sizeof(methods[0]); i++) {
        if (r->method == methods[i].method) {
            return methods[i].name;
        }
    }

    return r->method_name;
}


/*
 * With "satisfy any" the access phase checker takes a 401 or 403 (and,
 * since nginx 1.31.0, a 407) returned by a handler as one vote only and
 * serves the request if another access module (allow, auth_basic,
 * auth_request) admits the client.  An intervention is final, so under
 * "satisfy any" finalize the request here instead of returning its status
 * to the checker; auth_delay does not apply to a 401 or 407 from a rule
 * there.  Under "satisfy all" return the status: the checker finalizes the
 * request with it, after auth_delay for a 401 or 407.
 */
static ngx_int_t
ngx_http_modsecurity_access_intervention(ngx_http_request_t *r,
    ngx_int_t status)
{
    ngx_http_core_loc_conf_t  *clcf;

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);

    if (clcf->satisfy == NGX_HTTP_SATISFY_ALL) {
        return status;
    }

    ngx_http_finalize_request(r, status);

    return NGX_DONE;
}


/*
 * nginx did not accept the request line (an invalid or too long request
 * line, an invalid URI, an unsupported version: 400, 414, 505) and serves
 * its error_page for it.  The
 * rules then run, on the error page pass, for a request of which they see
 * neither the URI (REQUEST_URI is empty) nor the headers the client sent,
 * and whose target nginx never serves: nginx has answered it already.
 * Their phase 1 and 2 interventions are logged but not enforced, and the
 * client gets nginx's response.  Otherwise rules that check the request
 * line, such as the CRS rules on an empty URI or a missing Host header
 * (920100, 920280), would replace nginx's 400 with a 403 and the custom
 * error page with the built-in one.
 *
 * nginx stores r->unparsed_uri only once it has accepted the request line,
 * and it is never empty then: an absolute URI with an empty path keeps the
 * "/".  r->http_protocol is no sign of it: nginx sets it before it checks
 * the URI.  For such a request the phases run only through an internal
 * redirect: r->internal, not r->error_page, which nginx does not set with
 * recursive_error_pages.  A request that nginx rejects after it has stored
 * the URI (an invalid host in the request line, no Host header, an invalid
 * or too large header: 400, 494) is inspected and blocked as any other.
 *
 * HTTP/2 and HTTP/3 have no r->request_start, and their interventions stay
 * enforced: nginx may have read the headers of a request whose
 * pseudo-headers it rejects, and an error_page to a proxied URI would pass
 * them on.
 */
static ngx_uint_t
ngx_http_modsecurity_request_line_rejected(ngx_http_request_t *r)
{
    return r->internal && r->request_start != NULL
           && r->unparsed_uri.len == 0;
}


/*
 * nginx refused the body of an HTTP/1.x request after it had parsed its
 * Content-Length, in ngx_http_process_request_header(): its framing (a
 * Content-Length together with Transfer-Encoding, Transfer-Encoding on
 * HTTP/1.0: 400; an unknown Transfer-Encoding: 501), or the request itself
 * (TRACE: 405; CONNECT with a body: 405 unless the tunnel module allows
 * it, 400 then since nginx 1.31.3), whether its body comes by
 * Content-Length or chunked.  It serves the error_page of such a request
 * without discarding the body
 * (ngx_http_special_response_handler() does so only when there is no
 * error_page), and r->headers_in.content_length_n still holds the length
 * it has refused: reading that body would wait, with no response, until
 * client_body_timeout, for a body the client may never send in that form.
 *
 * An HTTP/1.x request with a Transfer-Encoding nginx accepts is chunked:
 * r->headers_in.transfer_encoding without r->headers_in.chunked is left
 * only by these requests, and by those that nginx rejected before it
 * checked Transfer-Encoding (no Host header, an invalid Content-Length, a
 * bad header line), which have no length to read.  Not so before nginx
 * 1.17.9, which accepts "Transfer-Encoding: identity".  The method is
 * taken from the request line, as an error_page to a URI changes r->method
 * to GET; nginx refuses TRACE in every version, and CONNECT since 1.21.1
 * (before, it serves it as any other method).  The body of a CONNECT that
 * nginx 1.31.0 to 1.31.2 accepts through the tunnel module is dropped too
 * on an internal redirect: it is not passed on uninspected.  HTTP/2 and
 * HTTP/3 frame the body themselves: keep reading the body there.  Which
 * Transfer-Encoding header nginx accepts over HTTP/2 depends on its version
 * (see tests/modsecurity-request-body-h2.t).
 */
static ngx_uint_t
ngx_http_modsecurity_body_refused(ngx_http_request_t *r)
{
    ngx_str_t         line;
    ngx_table_elt_t  *te;

    if (!r->internal || r->http_version > NGX_HTTP_VERSION_11) {
        return 0;
    }

    te = r->headers_in.transfer_encoding;

    if (te != NULL && !r->headers_in.chunked
#if defined(nginx_version) && nginx_version < 1017009
        && !(te->value.len == 8
             && ngx_strncasecmp(te->value.data, (u_char *) "identity", 8)
                == 0)
#endif
       )
    {
        return 1;
    }

    if ((r->headers_in.content_length_n <= 0 && !r->headers_in.chunked)
        || r->request_start == NULL || r->http_protocol.len == 0)
    {
        return 0;
    }

    line = r->request_line;

    if (line.len > 6 && ngx_strncmp(line.data, "TRACE ", 6) == 0) {
        return 1;
    }

#if defined(nginx_version) && nginx_version >= 1021001
    if (line.len > 8 && ngx_strncmp(line.data, "CONNECT ", 8) == 0) {
        return 1;
    }
#endif

    return 0;
}


/*
 * ngx_http_modsecurity_process_intervention() for phases 1 and 2: logs, but
 * does not enforce, an intervention for a request line nginx rejected.
 */
static int
ngx_http_modsecurity_access_process_intervention(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_int_t early_log)
{
    int  ret;

    ctx->log_interventions_only =
        ngx_http_modsecurity_request_line_rejected(r);

    ret = ngx_http_modsecurity_process_intervention(ctx->modsec_transaction,
                                                    r, early_log);

    ctx->log_interventions_only = 0;

    return ret;
}


/*
 * Pass the part of the request body that nginx saved to a temporary file to
 * the library.  The file is read through the descriptor nginx holds: opening
 * it again by name can fail (no free descriptors, or the file was already
 * unlinked), and the body would then pass uninspected.
 *
 * Returns NGX_OK, NGX_DONE when the library takes no more of the body or
 * the file was closed after the response header was sent, NGX_ERROR or the
 * status of an intervention.
 */
static ngx_int_t
ngx_http_modsecurity_append_request_body_file(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_buf_t *b)
{
    off_t       offset;
    size_t      size;
    u_char     *data;
    ssize_t     n;
    ngx_int_t   rc;

    if (b->file->fd == NGX_INVALID_FILE) {
        /*
         * Closed by ngx_http_upstream_send_response() once the response
         * header is sent, e.g. this is a post_action after a location
         * without ModSecurity: nothing could be enforced any more.  Closed
         * before that, the body must not pass uninspected.
         */
        if (r->header_sent) {
            ngx_log_error(NGX_LOG_INFO, r->connection->log, 0,
                          "ModSecurity: request body file \"%V\" already "
                          "closed, not inspected", &b->file->name);
            return NGX_DONE;
        }

        ngx_log_error(NGX_LOG_ALERT, r->connection->log, 0,
                      "ModSecurity: request body file \"%V\" closed before "
                      "the response", &b->file->name);
        return NGX_ERROR;
    }

    data = ngx_palloc(r->pool, NGX_HTTP_MODSECURITY_FILE_READ_SIZE);
    if (data == NULL) {
        return NGX_ERROR;
    }

    rc = NGX_OK;

    for (offset = b->file_pos; offset < b->file_last; offset += n) {
        size = (size_t) ngx_min(b->file_last - offset,
                                NGX_HTTP_MODSECURITY_FILE_READ_SIZE);

        n = ngx_read_file(b->file, data, size, offset);

        if (n == NGX_ERROR) {
            rc = NGX_ERROR;
            break;
        }

        if ((size_t) n != size) {
            ngx_log_error(NGX_LOG_ALERT, r->connection->log, 0,
                          ngx_read_file_n " read only %z of %uz from \"%V\"",
                          n, size, &b->file->name);
            rc = NGX_ERROR;
            break;
        }

        /*
         * Over SecRequestBodyLimit, the library keeps the part within the
         * limit and returns 0 under SecRequestBodyLimitAction ProcessPartial:
         * stop reading, here and in the caller.  Under Reject it raises the
         * 403 intervention checked below, but only when the rule engine is
         * On.  Otherwise (Reject in DetectionOnly, or no action set) it
         * discards the chunk and returns 1, and the file is read to its end
         * (as the in-memory buffers are all passed); a later, smaller chunk
         * that still fits is kept, so the library can see the body with a
         * gap.  The limit is the library's: it has to handle that.
         */
        if (msc_append_request_body(ctx->modsec_transaction, data, n) != 1) {
            rc = NGX_DONE;
            break;
        }

        /*
         * ModSecurity may perform stream inspection on this buffer,
         * it may ask for a intervention in consequence of that.
         */
        rc = ngx_http_modsecurity_access_process_intervention(r, ctx, 0);
        if (rc > 0) {
            break;
        }

        if (rc < 0) {
            /*
             * The headers are out and the intervention cannot be applied:
             * the caller closes the request, as for an in-memory body.
             */
            rc = NGX_ERROR;
            break;
        }

        rc = NGX_OK;
    }

    ngx_pfree(r->pool, data);

    return rc;
}


/*
 * End the request with a 500 that no rule asked for.  Mark the transaction
 * the way an intervention does, so that neither a later run of this handler
 * nor the header and body filters process it; the log phase still runs.  The
 * header filter is where the library learns the status of the response, so
 * record the 500 for the audit log here, as
 * ngx_http_modsecurity_process_intervention() does for an intervention.
 * Once the response header is sent no 500 can follow: NGX_ERROR closes the
 * request instead, and the sent status stands.
 */
static ngx_int_t
ngx_http_modsecurity_internal_error(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx)
{
    ctx->intervention_triggered = 1;
    ctx->intervention_status = NGX_HTTP_INTERNAL_SERVER_ERROR;

    if (r->header_sent) {
        return NGX_ERROR;
    }

    /*
     * As for a redirect that cannot be applied
     * (ngx_http_modsecurity_redirect_failed()): nginx answers the 500 with
     * its own error page, not an error_page, which would pass the request
     * that was not inspected on (intervention_triggered keeps the access
     * handler from running again there).
     */
    r->error_page = 1;

    msc_update_status_code(ctx->modsec_transaction,
                           NGX_HTTP_INTERNAL_SERVER_ERROR);

    return NGX_HTTP_INTERNAL_SERVER_ERROR;
}


/*
 * msc_process_connection(), msc_process_uri(),
 * msc_process_request_headers() and msc_process_request_body() return 1
 * when they processed the phase and 0 when they failed; no other value is
 * defined.  Anything but 1 means the
 * request was not inspected, so it must not be served.  A rule of the phase
 * may have matched before the failure: enforce its intervention, with its
 * message, status and Location, on an error page too, as that is not served
 * either (only logged for a request line nginx rejected, see
 * ngx_http_modsecurity_access_process_intervention()).  Otherwise end the
 * request with a 500, see ngx_http_modsecurity_internal_error().  Either
 * way mark the transaction the way an intervention does.  The access phase
 * checker finalizes a 500 or NGX_ERROR under "satisfy any" as well: it
 * takes only a 401, 403 or 407 as a vote.
 */
static ngx_int_t
ngx_http_modsecurity_request_phase_failed(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, const char *phase, int ret)
{
    int  status;

    if (ret == 0) {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: %s phase processing failed", phase);

    } else {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: %s phase processing returned "
                      "an unexpected result: %d", phase, ret);
    }

    ctx->intervention_triggered = 1;

    status = ngx_http_modsecurity_access_process_intervention(r, ctx, 1);
    if (status > 0) {
        return ngx_http_modsecurity_access_intervention(r, status);
    }

    return ngx_http_modsecurity_internal_error(r, ctx);
}


/*
 * An internal redirect brought the request into a location whose rules
 * differ from the ones the transaction was created with, and the
 * transaction can still be replaced by one with the rules of this location:
 * see ngx_http_modsecurity_request_phases().
 */
static ngx_uint_t
ngx_http_modsecurity_rules_changed(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_http_modsecurity_conf_t *mcf)
{
    return ctx->rules_origin != mcf->rules_origin
           && !ctx->intervention_triggered
           && !r->header_sent;
}


/*
 * Maps a ngx_http_modsecurity_process_intervention() result to an access
 * handler return code. 0 means "nothing to do"; anything else marks the
 * transaction as finished (so later filters don't re-run the WAF on it) and
 * yields either the intervention's own status, through
 * ngx_http_modsecurity_access_intervention(), or, for -1 (headers already
 * sent, cannot intervene), NGX_ERROR, which closes the request: no 500 can
 * follow headers that went out.
 */
static ngx_int_t
ngx_http_modsecurity_intervention_rc(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_int_t ret)
{
    if (ret == 0) {
        return 0;
    }

    ctx->intervention_triggered = 1;

    if (ret < 0) {
        return NGX_ERROR;
    }

    return ngx_http_modsecurity_access_intervention(r, ret);
}


/*
 * Drop the body of the request that nobody has read: nginx refused it
 * (ngx_http_modsecurity_body_refused()), or this module ended the request
 * before it read it.  See ngx_http_modsecurity_request_phases() and
 * ngx_http_modsecurity_served_again().  Only while nobody has read the body
 * or discards it: nginx discards it by content_length_n (the 413 of
 * client_max_body_size on a recursive error_page pass), and a body already
 * read keeps the length it was read with.
 *
 * As nginx does when it serves no error_page, no "100 Continue" is sent.
 * The connection is not kept alive, and the lingering close reads and
 * drops what the client still sends, instead of a reset over the unread
 * body: this overrides nginx, which does not linger after a 400
 * (ngx_http_special_response_handler()).  Over HTTP/2 its DATA frames are
 * skipped, as ngx_http_discard_request_body() does.
 */
static void
ngx_http_modsecurity_drop_unread_body(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx)
{
#if (NGX_HTTP_V2)
    if (r->stream) {
        r->stream->skip_data = 1;
    }
#endif

    ctx->body_requested = 1;
    r->expect_tested = 1;
    r->keepalive = 0;
    r->headers_in.content_length = NULL;
    r->headers_in.content_length_n = -1;
    r->headers_in.chunked = 0;
    r->lingering_close = 1;
}


/*
 * "modsecurity off" in this location itself, or in a location that
 * encloses it, not only at the server or http level
 */
static ngx_uint_t
ngx_http_modsecurity_off_in_location(ngx_http_modsecurity_conf_t *mcf)
{
    return mcf->enable == 0 && mcf->enable_in_location == 1;
}


/*
 * nginx runs the phases again for a request that this module has ended
 * (ctx->intervention_status > 0): through an error_page for the status, to
 * a named location or a URI, or through a post_action, to a named location
 * or a URI.  The request is then the one the module ended, and a content
 * handler there (proxy_pass, fastcgi_pass, ...) would send it on.  This
 * runs in every location the request gets to, with ModSecurity on or off
 * there, from the access phase handler or its precontent phase fallback.
 *
 * Once the request has entered a named location (ctx->intervention_named,
 * set in its rewrite phase, also when "rewrite ... last", "if" or try_files
 * takes it on into another location), or in a post_action pass, it keeps
 * its method, URI, headers and body: it is ended again with the same
 * status, in every location but one that sets "modsecurity off" itself (or
 * in a location that encloses it).  "modsecurity off" at the server or
 * http level does not count: it is often the default, with "modsecurity
 * on" only in the locations to protect, and the named location would then
 * pass on what such a location ended.  A "return" in the named location
 * still answers: it runs before the access phase.
 *
 * An error_page to a URI is how a custom error page is served, and nginx
 * changes the method to GET and the URI to the page's there, but keeps the
 * body: it is dropped in every location, whether read and inspected (a
 * deny in phase 2 or 3) or not (phase 1).  A location that sends the
 * request on to a named location from there (try_files) marks it as above.
 *
 * Returns NGX_DECLINED to go on, or the result of the access phase
 * handler that ends the request.
 */
static ngx_int_t
ngx_http_modsecurity_served_again(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_http_modsecurity_conf_t *mcf)
{
    ngx_uint_t  unread;

    unread = !ctx->body_requested && r->request_body == NULL
             && !r->discard_body
             && (r->headers_in.content_length_n > 0
                 || r->headers_in.chunked);

    if (ctx->intervention_named || r->post_action) {

        if (ngx_http_modsecurity_off_in_location(mcf)) {
            ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                           "ModSecurity: the request was ended before, "
                           "\"modsecurity off\" in this location serves it");
            return NGX_DECLINED;
        }

        if (unread) {
            ngx_http_modsecurity_drop_unread_body(r, ctx);
        }

        /*
         * nginx answers with its own page for the status, not an
         * error_page: with recursive_error_pages, that would bring the
         * request here again until nginx gave up with a 500.
         */
        ngx_log_debug1(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                       "ModSecurity: the request was ended with %i before, "
                       "ending it again", ctx->intervention_status);

        r->error_page = 1;

        return ngx_http_modsecurity_access_intervention(r,
                                                    ctx->intervention_status);
    }

    if (unread) {
        ngx_http_modsecurity_drop_unread_body(r, ctx);

    } else if (r->request_body != NULL && !r->reading_body
               && (r->request_body->bufs != NULL
                   || r->request_body->temp_file != NULL))
    {
        /*
         * The body was read (and inspected, if the module is on in the
         * location that ended the request).  It stays in the audit log;
         * the error page does not get it, nor its length.  The temporary
         * file, if any, is removed by the cleanup nginx registered for it.
         * The Content-Length or Transfer-Encoding header line itself stays
         * in r->headers_in.headers: fastcgi_pass, uwsgi_pass and scgi_pass
         * pass it on as HTTP_CONTENT_LENGTH or HTTP_TRANSFER_ENCODING.
         */
        ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                       "ModSecurity: the request was ended before, "
                       "dropping its body for the error page");

        r->request_body->bufs = NULL;
        r->request_body->temp_file = NULL;
        r->headers_in.content_length = NULL;
        r->headers_in.content_length_n = 0;
        r->headers_in.chunked = 0;
    }

    ngx_http_modsecurity_flush_body_variables(r);

    return NGX_DECLINED;
}


/*
 * Ends, while bw_modsec_refuse() is on, a request that needs a new transaction.
 * nginx answers with its own 503 page and not an error_page, which would pass
 * the request that was not inspected on, or come back here.  A transaction
 * that an internal redirect would have replaced is kept, for its audit log,
 * and is ended the way an intervention ends one.
 */
static ngx_int_t
ngx_http_modsecurity_refuse_request(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx)
{
    ngx_log_error(NGX_LOG_INFO, r->connection->log, 0,
                  "ModSecurity: request refused, this process does not have "
                  "the current rules");

    r->error_page = 1;

    if (ctx != NULL) {
        ctx->intervention_triggered = 1;
        ctx->intervention_status = NGX_HTTP_SERVICE_UNAVAILABLE;
        msc_update_status_code(ctx->modsec_transaction,
                               NGX_HTTP_SERVICE_UNAVAILABLE);
    }

    return NGX_HTTP_SERVICE_UNAVAILABLE;
}


/*
 * Runs the request phases, 1 and 2, of the transaction.  It is entered
 * again after an NGX_DONE, from the phase it returned it in: when the
 * request body arrives, ngx_http_modsecurity_request_read() resumes the
 * phase handlers there.  "fallback" says which handler started the
 * transaction: 0 for the access phase handler, 1 for the precontent phase
 * fallback; a transaction the fallback started is marked so, that the
 * fallback goes on with it when it is entered again.
 */
static ngx_int_t
ngx_http_modsecurity_request_phases(ngx_http_request_t *r,
    ngx_uint_t fallback)
{

    ngx_int_t                     rc;
    ngx_pool_t                   *old_pool;
    ngx_http_modsecurity_ctx_t   *ctx;
    ngx_http_modsecurity_conf_t  *mcf;

    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);
    if (mcf == NULL) {
        return NGX_DECLINED;
    }

    if (mcf->enable != 1) {
        dd("ModSecurity not enabled... returning");

        /* only an internal redirect brings a request ended before here */
        if (!r->internal) {
            return NGX_DECLINED;
        }

        ctx = ngx_http_modsecurity_get_module_ctx(r);
        if (ctx == NULL || ctx->intervention_status <= 0) {
            return NGX_DECLINED;
        }

        return ngx_http_modsecurity_served_again(r, ctx, mcf);
    }

    /*
    if (r->method != NGX_HTTP_GET &&
        r->method != NGX_HTTP_POST && r->method != NGX_HTTP_HEAD) {
        dd("ModSecurity is not ready to deal with anything different from " \
            "POST, GET or HEAD");
        return NGX_DECLINED;
    }
    */

    dd("catching a new _access_ phase handler");

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    dd("recovering ctx: %p", ctx);

    /* both cases below would create a transaction */
    if (ngx_http_modsecurity_refusing
        && (ctx == NULL || ngx_http_modsecurity_rules_changed(r, ctx, mcf)))
    {
        return ngx_http_modsecurity_refuse_request(r, ctx);
    }

    if (ctx != NULL && ngx_http_modsecurity_rules_changed(r, ctx, mcf)) {
        ngx_pool_cleanup_t  *cln;

        /*
         * An internal redirect (try_files, index, X-Accel-Redirect,
         * error_page) brought the request into a location whose rules
         * differ from the ones the transaction was created with: start a
         * new transaction with the rules of this location.  The request
         * body was already read and is inspected again.  The rules both
         * locations inherit are evaluated once in each transaction.
         *
         * The old transaction is finished first: its audit log record is
         * written (what it matched without an intervention would be lost
         * otherwise), and it is freed, so that the filters and the log
         * handler only find the new one.
         */
        dd("rules changed after an internal redirect, new transaction");

        if (!ctx->logged) {
            ngx_http_modsecurity_log_handler(r);
            ctx->logged = 1;
        }

        for (cln = r->pool->cleanup; cln; cln = cln->next) {
            if (cln->data == ctx && cln->handler != NULL) {
                cln->handler(cln->data);
                cln->handler = NULL;
                break;
            }
        }

        ctx = NULL;
    }

    if (ctx == NULL)
    {
        int ret = 0;

        ngx_connection_t *connection = r->connection;
        /**
         * FIXME: We may want to use struct sockaddr instead of addr_text.
         *
         */
        ngx_str_t addr_text = connection->addr_text;

        ctx = ngx_http_modsecurity_create_ctx(r);

        dd("ctx was NULL, creating new context: %p", ctx);

        if (ctx == NULL) {
            ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                          "ModSecurity: failed to set up the transaction");
            return NGX_HTTP_INTERNAL_SERVER_ERROR;
        }

        if (fallback) {
            ctx->access_fallback = 1;
        }

        /**
         * FIXME: Check if it is possible to hook on nginx on a earlier phase.
         *
         * At this point we are doing an late connection process. Maybe
         * we have to hook into NGX_HTTP_FIND_CONFIG_PHASE, it seems to be the
         * erliest phase that nginx allow us to attach those kind of hooks.
         *
         */
        int client_port = ngx_inet_get_port(connection->sockaddr);
        int server_port = ngx_inet_get_port(connection->local_sockaddr);

        const char *client_addr = ngx_str_to_char(addr_text, r->pool);
        if (client_addr == (char*)-1 || client_addr == NULL) {
            return NGX_HTTP_INTERNAL_SERVER_ERROR;
        }

#if defined(MODSECURITY_CHECK_VERSION)
#if MODSECURITY_VERSION_NUM >= 30130100
        ngx_str_t hostname;
        hostname.len = 0;
        // first check if Nginx received a Host header and it's usable
        // (i.e. not empty)
        // if yes, we can use that
        if (r->headers_in.server.len > 0) {
            hostname.len = r->headers_in.server.len;
            hostname.data = r->headers_in.server.data;
        }
        else {
            // otherwise we try to use the server config, namely the
            // server_name $SERVER_NAME
            // directive
            // for eg. in default config, server_name is "_"
            // possible all requests without a Host header will be
            // handled by this server block
            ngx_http_core_srv_conf_t  *cscf;
            cscf = ngx_http_get_module_srv_conf(r, ngx_http_core_module);
            if (cscf->server_name.len > 0) {
                hostname.len = cscf->server_name.len;
                hostname.data = cscf->server_name.data;
            }
        }
        if (hostname.len > 0) {
            const char *host_name = ngx_str_to_char(hostname, r->pool);
            if (host_name == (char*)-1 || host_name == NULL) {
                return NGX_HTTP_INTERNAL_SERVER_ERROR;
            }
            else {
                // set the hostname in the transaction
                // this function is only available in ModSecurity 3.0.13 and later
                msc_set_request_hostname(ctx->modsec_transaction, (const unsigned char *)host_name);
            }
        }
#endif
#endif

        ngx_str_t s;
        u_char addr[NGX_SOCKADDR_STRLEN];
        s.len = NGX_SOCKADDR_STRLEN;
        s.data = addr;
        if (ngx_connection_local_sockaddr(r->connection, &s, 0) != NGX_OK) {
            return NGX_HTTP_INTERNAL_SERVER_ERROR;
        }

        const char *server_addr = ngx_str_to_char(s, r->pool);
        if (server_addr == (char*)-1 || server_addr == NULL) {
            return NGX_HTTP_INTERNAL_SERVER_ERROR;
        }

        old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
        ret = msc_process_connection(ctx->modsec_transaction,
            client_addr, client_port,
            server_addr, server_port);
        ngx_http_modsecurity_pcre_malloc_done(old_pool);
        if (ret != 1) {
            return ngx_http_modsecurity_request_phase_failed(r, ctx,
                                                             "connection",
                                                             ret);
        }
        /*
         * An intervention is enforced through
         * ngx_http_modsecurity_access_intervention(): under "satisfy any"
         * it finalizes the request here, under "satisfy all" the access
         * phase checker finalizes it with the returned status.
         */
        dd("Processing intervention with the connection information filled in");
        ret = ngx_http_modsecurity_access_process_intervention(r, ctx, 1);
        rc = ngx_http_modsecurity_intervention_rc(r, ctx, ret);
        if (rc != 0) {
            return rc;
        }

        /*
         * ngx_http_post_action() sets r->http_version to HTTP/0.9 for the
         * post_action request, so that no response is sent for it.  The
         * protocol the client used is still in r->http_protocol: HTTP/1.x
         * from the request line, HTTP/2.0 and HTTP/3.0 as the v2 and v3
         * modules set it.  It is empty for an HTTP/0.9 request, whose
         * request line has none, and for a request line nginx rejected
         * before the protocol: r->http_version is used then.
         */
        ngx_uint_t version = r->http_version;

        if (r->post_action && r->http_protocol.len) {
            version = 0;
        }

        const char *http_version;
        switch (version) {
            case NGX_HTTP_VERSION_9 :
                http_version = "0.9";
                break;
            case NGX_HTTP_VERSION_10 :
                http_version = "1.0";
                break;
            case NGX_HTTP_VERSION_11 :
                http_version = "1.1";
                break;
#if defined(nginx_version) && nginx_version >= 1009005
            case NGX_HTTP_VERSION_20 :
                http_version = "2.0";
                break;
#endif
            default : {
                /* also a post_action request, see above */
                char *protocol = ngx_str_to_char(r->http_protocol, r->pool);
                if (protocol == (char*)-1) {
                    return NGX_HTTP_INTERNAL_SERVER_ERROR;
                }
                if ((protocol != NULL) && (strlen(protocol) > 5) && (!strncmp("HTTP/", protocol, 5))) {
                    /*
                     * r->http_protocol runs to the end of the request
                     * line, so it keeps the spaces nginx allows after the
                     * version: pass the version only.
                     */
                    protocol += 5;
                    protocol[strspn(protocol, "0123456789.")] = '\0';
                    http_version = protocol;
                } else {
                    http_version = "1.0";
                }
                break;
            }
        }

        ngx_str_t method = ngx_http_modsecurity_method_name(r);

        if (r->internal && r->request_line.len
            && (r->request_start == NULL || r->http_protocol.len))
        {
            /*
             * An internal redirect may have changed the method to GET
             * (error_page to a URI, X-Accel-Redirect): pass the method of
             * the request line, as the URI is the one of the request line
             * too.  Only a request line that nginx has parsed: for one it
             * rejected, ngx_http_log_error_handler() fills r->request_line
             * from r->request_start when it logs the error, so it would
             * depend on the error_log level.  r->request_end is no sign of
             * a parsed line (nginx sets it before it rejects a CR without
             * LF, or an HTTP/0.9 method other than GET); r->http_protocol.len
             * is set only once the line parsed.  HTTP/2 and HTTP/3 have no
             * r->request_start, and build the request line only once the
             * pseudo-headers parsed.
             */
            u_char *p = ngx_strlchr(r->request_line.data,
                r->request_line.data + r->request_line.len, ' ');

            if (p != NULL) {
                method.data = r->request_line.data;
                method.len = p - r->request_line.data;
            }
        }

        if (ngx_http_modsecurity_request_line_rejected(r)
            && r->method_end != NULL)
        {
            /*
             * A request line nginx did not accept: for the error_page to a
             * URI that serves it, ngx_http_send_error_page() changes any
             * method but HEAD to GET (nginx refuses a named location while
             * the URI is empty), and r->request_line is filled only if the
             * error is logged.  When the parser reaches the space after the
             * method, known or not, it points r->method_end at the method's
             * last character, and ngx_http_alloc_large_header_buffer() moves
             * it with the line: the client's method runs from
             * r->request_start to there, however far the parser got.
             */
            method.data = r->request_start;
            method.len = r->method_end - r->request_start + 1;
        }

        const char *n_uri = ngx_str_to_char(r->unparsed_uri, r->pool);
        const char *n_method = ngx_str_to_char(method, r->pool);
        if (n_uri == (char*)-1 || n_method == (char*)-1) {
            return NGX_HTTP_INTERNAL_SERVER_ERROR;
        }
        /*
         * nginx can reject a request (400, 414, 505, ...) before it has
         * stored the method name or the URI, and still run the phases for
         * it through an error_page or a post_action.  The method name is
         * then taken from r->method, and stays empty only when nginx has
         * not parsed a known method either: e.g. an HTTP/2 request without
         * :method sent on to a named location or by a post_action (an
         * error_page redirect to a URI sets the method to GET, or keeps
         * HEAD).  @within is true for an empty REQUEST_METHOD: a method
         * allow list rule (!@within) does not flag it.  The URI can be
         * empty as well: nginx refuses a named location while r->uri is
         * empty, but an internal redirect to a URI sets r->uri, not
         * r->unparsed_uri.  msc_process_uri() requires C strings: pass
         * them empty.  The empty URI is deliberate: REQUEST_URI is what
         * nginx kept of the client's request line (r->unparsed_uri), as on
         * any other error_page pass, and not the error_page target.  It
         * can be empty even when nginx parsed the request line and rejected
         * only its URI (for example "GET /../x HTTP/1.0"): the rules do not
         * see the target the client sent then.
         *
         * For a request line nginx did not accept
         * (ngx_http_modsecurity_request_line_rejected()), the rules see what
         * nginx kept of it: no URI, and the client's method (see above).  A
         * line nginx rejected before the space after the method (an invalid
         * character, a method too long for the buffer) keeps the method nginx
         * set for the error page (GET).
         */
        if (n_uri == NULL) {
            dd("uri is of length zero");
            n_uri = "";
        }
        if (n_method == NULL) {
            dd("method is of length zero");
            n_method = "";
        }
        old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
        ret = msc_process_uri(ctx->modsec_transaction, n_uri, n_method,
                              http_version);
        ngx_http_modsecurity_pcre_malloc_done(old_pool);
        if (ret != 1) {
            return ngx_http_modsecurity_request_phase_failed(r, ctx, "URI",
                                                             ret);
        }

        dd("Processing intervention with the transaction information filled in (uri, method and version)");
        ret = ngx_http_modsecurity_access_process_intervention(r, ctx, 1);
        rc = ngx_http_modsecurity_intervention_rc(r, ctx, ret);
        if (rc != 0) {
            return rc;
        }

        /**
         * Since incoming request headers are already in place, lets send it to ModSecurity
         *
         */
        ngx_list_part_t *part = &r->headers_in.headers.part;
        ngx_table_elt_t *data = part->elts;
        ngx_uint_t i = 0;

#if defined(NGX_HTTP_VERSION_30)
        /* nginx stores HTTP/3 :authority in server, outside the header list. */
        if (r->http_version == NGX_HTTP_VERSION_30
            && r->headers_in.host == NULL && r->headers_in.server.len > 0
            && msc_add_n_request_header(ctx->modsec_transaction,
                (const unsigned char *) "Host", 4,
                r->headers_in.server.data, r->headers_in.server.len) != 1)
        {
            ngx_log_error(NGX_LOG_WARN, r->connection->log, 0,
                          "ModSecurity: failed to add HTTP/3 Host header for inspection");
        }
#endif

        for (i = 0 ; /* void */ ; i++) {
            if (i >= part->nelts) {
                if (part->next == NULL) {
                    break;
                }

                part = part->next;
                data = part->elts;
                i = 0;
            }

            /**
             * By using u_char (utf8_t) I believe nginx is hoping to deal
             * with utf8 strings.
             * Casting those into to unsigned char * in order to pass
             * it to ModSecurity, it will handle with those later.
             *
             */

            dd("Adding request header: %.*s with value %.*s", (int)data[i].key.len, data[i].key.data, (int) data[i].value.len, data[i].value.data);
            if (msc_add_n_request_header(ctx->modsec_transaction,
                (const unsigned char *) data[i].key.data,
                data[i].key.len,
                (const unsigned char *) data[i].value.data,
                data[i].value.len) != 1)
            {
                ngx_log_error(NGX_LOG_WARN, r->connection->log, 0,
                    "ModSecurity: failed to add request header \"%V\" "
                    "for inspection", &data[i].key);
            }
        }

        /**
         * Since ModSecurity already knew about all headers, i guess it is safe
         * to process this information.
         */

        old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
        ret = msc_process_request_headers(ctx->modsec_transaction);
        ngx_http_modsecurity_pcre_malloc_done(old_pool);

        /*
         * The library has seen the request headers, Range included. Drop the
         * client's range, so that the range filter, slice and the cache all
         * answer with the complete response the library inspects.
         */
        r->headers_in.range = NULL;
        r->headers_in.if_range = NULL;
        if (ret != 1) {
            return ngx_http_modsecurity_request_phase_failed(r, ctx,
                                                             "request headers",
                                                             ret);
        }
        dd("Processing intervention with the request headers information filled in");
        ret = ngx_http_modsecurity_access_process_intervention(r, ctx, 1);
        rc = ngx_http_modsecurity_intervention_rc(r, ctx, ret);
        if (rc != 0) {
            return rc;
        }

        ctx->request_headers_processed = 1;
    }

#if 1

    /*
     * FIXME:
     * In order to perform some tests, let's accept everything.
     *
    if (r->method != NGX_HTTP_GET &&
        r->method != NGX_HTTP_POST && r->method != NGX_HTTP_HEAD) {
        dd("ModSecurity is not ready to deal with anything different from " \
            "POST, GET or HEAD");
        return NGX_DECLINED;
    }
    */

    if (ctx == NULL)
    {
        dd("ctx is null; Nothing we can do, returning an error.");
        return NGX_HTTP_INTERNAL_SERVER_ERROR;
    }

    if (!ctx->body_requested
        && r->request_body == NULL && !r->discard_body
        && ngx_http_modsecurity_body_refused(r))
    {
        /*
         * Drop the length of the body nginx refused, so that neither this
         * module nor the error_page target reads a body by it: a proxied
         * named location would send the refused Content-Length upstream,
         * with a body that may never come.  The rules of phase 2 run
         * without a body.  ngx_http_discard_request_body() is no help: it
         * keeps r->headers_in.content_length_n until it has read the body.
         * This is done before the checks below, so that it also covers a
         * further error_page pass (recursive_error_pages) after an
         * intervention.  Only while nobody has read the body or discards
         * it: nginx discards it by content_length_n (the 413 of
         * client_max_body_size on a recursive error_page pass), and a body
         * already read keeps the length it was read with.
         */
        ngx_http_modsecurity_drop_unread_body(r, ctx);
    }

    if (ctx->intervention_status > 0) {
        /* see ngx_http_modsecurity_served_again() */
        rc = ngx_http_modsecurity_served_again(r, ctx, mcf);
        if (rc != NGX_DECLINED) {
            return rc;
        }
    }

    if (ctx->request_body_error) {
        /*
         * The saved request body could not be read on an earlier pass, and
         * nginx serves the request again (error_page 500): do not pass it on
         * with its body partly inspected.  This also applies to a custom
         * 500 page in a location with ModSecurity on, which is then
         * replaced by nginx's built-in one.  Checked before the flags below:
         * intervention_triggered is set too.
         */
        return NGX_HTTP_INTERNAL_SERVER_ERROR;
    }

    if (ctx->request_body_processed) {
        // should we use r->internal or r->filter_finalize?
        return NGX_DECLINED;
    }

    /*
     * The request is served again after an intervention this module has
     * raised, and is not ended again (see above): an error_page to a URI.
     * Nothing more to inspect.
     */
    if (ctx->intervention_triggered) {
        return NGX_DECLINED;
    }

    /*
     * An internal error stopped phase 1 on an earlier pass, and nginx serves
     * the request again (error_page 500): do not pass it on uninspected.
     */
    if (!ctx->request_headers_processed) {
        return NGX_HTTP_INTERNAL_SERVER_ERROR;
    }

    if (ctx->waiting_more_body == 1)
    {
        /*
         * While the body is awaited only the post handler resumes the phases,
         * and it clears this flag first.  Getting here with the flag set means
         * that nginx gave up reading the body and has redirected the request:
         * through error_page (400, 413, 500) or, after a client abort or
         * timeout, through post_action.  No more data will come and nobody
         * would resume the request: inspect what was read, and enforce the
         * verdict even on an error_page pass, since the redirect target may
         * hand the partial body to a backend.
         */
        dd("reading the request body has failed. / count: %d",
            r->main->count);

        ctx->waiting_more_body = 0;
    }

    if (ctx->body_requested == 0)
    {
        ctx->body_requested = 1;

        dd("asking for the request body, if any. Count: %d",
            r->main->count);
        /**
         * TODO: Check if there is any benefit to use request_body_in_single_buf set to 1.
         *
         *       saw some module using this request_body_in_single_buf
         *       but not sure what exactly it does, same for the others options below.
         *
         * r->request_body_in_single_buf = 1;
         */
        r->request_body_in_single_buf = 1;
        r->request_body_in_persistent_file = 1;
        if (!r->request_body_in_file_only) {
            // If the above condition fails, then the flag below will have been
            // set correctly elsewhere. We need to set the flag here for other
            // conditions (client_body_in_file_only not used but
            // client_body_buffer_size is)
            r->request_body_in_clean_file = 1;
        }

        rc = ngx_http_read_client_request_body(r,
            ngx_http_modsecurity_request_read);
        if (rc == NGX_ERROR || rc >= NGX_HTTP_SPECIAL_RESPONSE) {
#if (nginx_version < 1002006) ||                                             \
    (nginx_version >= 1003000 && nginx_version < 1003009)
            r->main->count--;
#endif

            return rc;
        }

        /**
         * Give back the reference taken by ngx_http_read_client_request_body()
         * right here rather than in the post handler: nginx does not call the
         * post handler when it rejects the body while reading it (a malformed
         * or too large chunk, a short, long or too large HTTP/2 body), and the
         * access phase, unlike the content phase, does not finalize the
         * request on NGX_DONE. The request would then be finalized with a
         * reference nobody owns, and it, its connection and the transaction
         * would never be freed nor logged. This is the decrement that
         * ngx_http_finalize_request(r, NGX_DONE) makes for content handlers
         * (and ngx_http_mirror_module); calling it here instead would also
         * reset the handlers of a request whose body is being discarded.
         */
#if defined(nginx_version) && nginx_version >= 8011
        r->main->count--;
#endif

        if (rc == NGX_AGAIN)
        {
            dd("nginx is asking us to wait for more data.");

            ctx->waiting_more_body = 1;
            return NGX_DONE;
        }
    }

    if (ctx->waiting_more_body == 0)
    {
        int ret = 0;
        int processed;

        dd("request body is ready to be processed");

        r->write_event_handler = ngx_http_core_run_phases;

        ngx_chain_t *chain = r->request_body != NULL
                             ? r->request_body->bufs : NULL;

        /**
         * TODO: Speed up the analysis by sending chunk while they arrive.
         *
         * Notice that we are waiting for the full request body to
         * start to process it, it may not be necessary. We may send
         * the chunks to ModSecurity while nginx keep calling this
         * function.
         */

        if (r->request_body == NULL) {
            /*
             * ngx_http_read_client_request_body() returns NGX_OK without
             * allocating r->request_body while nginx is already discarding
             * the body (r->discard_body), e.g. when the error_page of a 413
             * raised on Content-Length is processed; nor is there a body
             * once this module has dropped the length of a body nginx
             * refused (ngx_http_modsecurity_body_refused()).  Nothing to
             * inspect.
             */
            dd("request body is being discarded, nothing to inspect.");

        } else if (r->request_body->temp_file != NULL
            && r->request_body->temp_file->file.fd != NGX_INVALID_FILE
            && r->request_body->temp_file->file.offset > 0
            && (chain == NULL || !chain->buf->in_file))
        {
            ngx_buf_t  b;
            off_t      written;

            /*
             * The body read failed after a part of it was written to the
             * temporary file (h468: the request goes on to an error_page or
             * post_action target): nginx adds the buffer in the file only once
             * the body is complete, so the part written is in no buffer.  Read
             * it first; the part after the last write is still in memory, in
             * bufs, and follows in the loop below.
             */

            ngx_memzero(&b, sizeof(ngx_buf_t));
            b.in_file = 1;
            b.file = &r->request_body->temp_file->file;
            written = r->request_body->temp_file->file.offset;
            b.file_last = written;

            ret = ngx_http_modsecurity_append_request_body_file(r, ctx, &b);

            /* ngx_read_file() advances it; a 3456 restart reads it again */
            r->request_body->temp_file->file.offset = written;

            if (ret == NGX_ERROR) {
                /* the 500 page is not inspected as a response */
                ctx->request_body_error = 1;
                return ngx_http_modsecurity_internal_error(r, ctx);
            }
            if (ret > 0) {
                ctx->intervention_triggered = 1;
                return ngx_http_modsecurity_access_intervention(r, ret);
            }
            if (ret == NGX_DONE) {
                /* ProcessPartial: the library takes no more of the body */
                chain = NULL;
            }
        }

        while (chain)
        {
            if (chain->buf->in_file) {
                /*
                 * This part of the request body was saved to a file: read
                 * it through the descriptor nginx holds.
                 */
                dd("request body inspection: file -- %s",
                    chain->buf->file->name.data);

                ret = ngx_http_modsecurity_append_request_body_file(r, ctx,
                    chain->buf);
                if (ret == NGX_ERROR) {
                    /* the 500 page is not inspected as a response */
                    ctx->request_body_error = 1;
                    return ngx_http_modsecurity_internal_error(r, ctx);
                }
                if (ret > 0) {
                    ctx->intervention_triggered = 1;
                    return ngx_http_modsecurity_access_intervention(r, ret);
                }
                if (ret == NGX_DONE) {
                    break;
                }

            } else {
                u_char *data = chain->buf->pos;

                dd("inspection request body in memory.");

                /* as for a file: ProcessPartial takes no more of the body */
                if (msc_append_request_body(ctx->modsec_transaction, data,
                        chain->buf->last - data) != 1)
                {
                    break;
                }
            }

            /*
             * Over SecRequestBodyLimit, SecRequestBodyLimitAction Reject
             * leaves a 403 pending in the transaction (rule engine On).
             * Take it here, also for the last buffer (usually the only one
             * when the body is in memory): phase 2 evaluates a rule before
             * it looks at a pending intervention, and that rule could
             * replace or clear it.
             */
            ret = ngx_http_modsecurity_access_process_intervention(r, ctx, 0);
            rc = ngx_http_modsecurity_intervention_rc(r, ctx, ret);
            if (rc != 0) {
                return rc;
            }

            if (chain->buf->last_buf) {
                break;
            }
            chain = chain->next;
        }

        /**
         * At this point, all the request body was sent to ModSecurity
         * and we want to make sure that all the request body inspection
         * happened; consequently we have to check if ModSecurity have
         * returned any kind of intervention.
         */

/* XXX: once more -- is body can be modified ?  content-length need to be adjusted ? */

        old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
        processed = msc_process_request_body(ctx->modsec_transaction);
        ngx_http_modsecurity_pcre_malloc_done(old_pool);
        ctx->request_body_processed = 1;

        /*
         * An intervention the rules asked for comes first, even if the
         * phase also reported a failure: it carries the rule's status and
         * goes through error_page like any other.
         */
        ret = ngx_http_modsecurity_access_process_intervention(r, ctx, 0);
        rc = ngx_http_modsecurity_intervention_rc(r, ctx, ret);
        if (rc != 0) {
            return rc;
        }

        if (processed != 1) {
            return ngx_http_modsecurity_request_phase_failed(r, ctx,
                                                             "request body",
                                                             processed);
        }
    }

    dd("Nothing to add on the body inspection, reclaiming a NGX_DECLINED");
#endif
    return NGX_DECLINED;
}


ngx_int_t
ngx_http_modsecurity_access_handler(ngx_http_request_t *r)
{
    return ngx_http_modsecurity_request_phases(r, 0);
}


/*
 * A named location starts with its rewrite phase, and its "rewrite ...
 * last" or "if" can take the request into another location before the
 * access phase, as try_files can after it: mark a request that this module
 * has ended (ctx->intervention_status) when it enters a named location,
 * with ModSecurity on or off there, so that it is ended again in every
 * location it gets to but one with "modsecurity off" of its own.  See
 * ngx_http_modsecurity_served_again().
 */
ngx_int_t
ngx_http_modsecurity_rewrite_handler(ngx_http_request_t *r)
{
    ngx_http_core_loc_conf_t     *clcf;
    ngx_http_modsecurity_ctx_t   *ctx;

    if (r != r->main) {
        return NGX_DECLINED;
    }

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);
    if (!clcf->named) {
        return NGX_DECLINED;
    }

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (ctx != NULL && ctx->intervention_status > 0) {
        ctx->intervention_named = 1;
    }

    return NGX_DECLINED;
}


#if defined(nginx_version) && nginx_version >= 1013004

/*
 * Under "satisfy any" the access phase ends at the first access handler
 * that returns NGX_OK, so an access module whose handler runs before
 * ngx_http_modsecurity_access_handler(), such as one loaded with
 * "load_module" after this module, can grant access before ModSecurity has
 * seen the request.  Within a phase nginx runs the handlers in the reverse
 * order of their modules, and that order is not ours to choose, so this
 * handler, in the precontent phase, runs the request phases when the
 * access phase handler did not: "satisfy" does not apply to this phase,
 * and the limit_req and limit_conn handlers, in the preaccess phase, still
 * run before ModSecurity.
 *
 * Subrequests skip the access phase and are not inspected; neither are
 * they here.  A transaction the access phase handler started is left to
 * it, unless an internal redirect of any kind (try_files, index,
 * error_page, X-Accel-Redirect, a named location) brought the request into
 * a location with other rules and the access phase there ended before its
 * handler ran: the transaction is then replaced here, as that handler
 * would have replaced it.  This handler never returns NGX_OK, which would
 * end the precontent phase before try_files and mirror run.
 */
ngx_int_t
ngx_http_modsecurity_precontent_handler(ngx_http_request_t *r)
{
    ngx_http_modsecurity_ctx_t   *ctx;
    ngx_http_modsecurity_conf_t  *mcf;

    if (r != r->main) {
        return NGX_DECLINED;
    }

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (ctx != NULL && !ctx->access_fallback) {
        mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);

        if (ctx->intervention_status > 0) {
            /*
             * nginx runs the phases again for a request this module has
             * ended, and the access phase may have ended before its
             * handler ran: end the request again, or drop its body, as
             * that handler would have, also where ModSecurity is off.
             * When it did run, this does nothing more.
             */
            ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                           "ModSecurity: the request was ended before, "
                           "checking it in the precontent phase");

        } else if (mcf == NULL || mcf->enable != 1
                   || !ngx_http_modsecurity_rules_changed(r, ctx, mcf))
        {
            return NGX_DECLINED;

        } else {
            ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                           "ModSecurity: the access phase ended before "
                           "its handler ran after an internal redirect, "
                           "inspecting the request with the rules of this "
                           "location in the precontent phase");
        }

    } else if (ctx == NULL) {
        ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                       "ModSecurity: the access phase ended before "
                       "its handler ran, inspecting the request in the "
                       "precontent phase");
    }

    return ngx_http_modsecurity_request_phases(r, 1);
}

#endif
