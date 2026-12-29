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

static ngx_http_output_header_filter_pt ngx_http_next_header_filter;
#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
static ngx_http_output_header_filter_pt ngx_http_next_early_hints_filter;

static ngx_int_t ngx_http_modsecurity_early_hints_filter(ngx_http_request_t *r);
#endif

static ngx_int_t ngx_http_modsecurity_resolv_header_server(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_date(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_content_length(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_content_type(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_last_modified(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_connection(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_transfer_encoding(ngx_http_request_t *r, ngx_str_t name, off_t offset);
static ngx_int_t ngx_http_modsecurity_resolv_header_vary(ngx_http_request_t *r, ngx_str_t name, off_t offset);

ngx_http_modsecurity_header_out_t ngx_http_modsecurity_headers_out[] = {

    { ngx_string("Server"),
            offsetof(ngx_http_headers_out_t, server),
            ngx_http_modsecurity_resolv_header_server },

    { ngx_string("Date"),
            offsetof(ngx_http_headers_out_t, date),
            ngx_http_modsecurity_resolv_header_date },

    { ngx_string("Content-Length"),
            offsetof(ngx_http_headers_out_t, content_length_n),
            ngx_http_modsecurity_resolv_header_content_length },

    { ngx_string("Content-Type"),
            offsetof(ngx_http_headers_out_t, content_type),
            ngx_http_modsecurity_resolv_header_content_type },

    { ngx_string("Last-Modified"),
            offsetof(ngx_http_headers_out_t, last_modified),
            ngx_http_modsecurity_resolv_header_last_modified },

    { ngx_string("Connection"),
            0,
            ngx_http_modsecurity_resolv_header_connection },

    { ngx_string("Transfer-Encoding"),
            0,
            ngx_http_modsecurity_resolv_header_transfer_encoding },

    { ngx_string("Vary"),
            0,
            ngx_http_modsecurity_resolv_header_vary },

#if 0
    { ngx_string("Content-Encoding"),
            offsetof(ngx_http_headers_out_t, content_encoding),
            NGX_TABLE },

    { ngx_string("Cache-Control"),
            offsetof(ngx_http_headers_out_t, cache_control),
            NGX_ARRAY },

    { ngx_string("Location"),
            offsetof(ngx_http_headers_out_t, location),
            NGX_TABLE },

    { ngx_string("Content-Range"),
            offsetof(ngx_http_headers_out_t, content_range),
            NGX_TABLE },

    { ngx_string("Accept-Ranges"),
            offsetof(ngx_http_headers_out_t, accept_ranges),
            NGX_TABLE },

    returiders_out[i].name 1;
    { ngx_string("WWW-Authenticate"),
            offsetof(ngx_http_headers_out_t, www_authenticate),
            NGX_TABLE },

    { ngx_string("Expires"),
            offsetof(ngx_http_headers_out_t, expires),
            NGX_TABLE },
#endif
    { ngx_null_string, 0, 0 }
};


#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
int
ngx_http_modsecurity_store_ctx_header(ngx_http_request_t *r, ngx_str_t *name, ngx_str_t *value)
{
    ngx_http_modsecurity_ctx_t     *ctx;
    ngx_http_modsecurity_conf_t    *mcf;
    ngx_http_modsecurity_header_t  *hdr;

    ctx = ngx_http_modsecurity_get_module_ctx(r);
    if (ctx == NULL || ctx->sanity_headers_out == NULL) {
        return NGX_ERROR;
    }

    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);
    if (mcf == NULL || mcf->sanity_checks_enabled == NGX_CONF_UNSET)
    {
        return NGX_OK;
    }

    hdr = ngx_array_push(ctx->sanity_headers_out);
    if (hdr == NULL) {
        return NGX_ERROR;
    }

    hdr->name.data = ngx_pnalloc(r->pool, name->len);
    hdr->value.data = ngx_pnalloc(r->pool, value->len);
    if (hdr->name.data == NULL || hdr->value.data == NULL) {
        return NGX_ERROR;
    }

    ngx_memcpy(hdr->name.data, name->data, name->len);
    hdr->name.len = name->len;
    ngx_memcpy(hdr->value.data, value->data, value->len);
    hdr->value.len = value->len;

    return NGX_OK;
}
#endif


/*
 * Hands one response header to libmodsecurity, recording it for the sanity
 * check build and warning if the library refused it. Current libmodsecurity
 * releases always accept a header (Transaction::addResponseHeader() ends in
 * an unconditional return 1), so the warning is a belt-and-braces check on
 * the documented C API contract rather than a path we expect to hit.
 */
static ngx_int_t
ngx_http_modsecurity_add_response_header(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx, ngx_str_t *name, ngx_str_t *value)
{
    ngx_int_t  rc;

#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    ngx_http_modsecurity_store_ctx_header(r, name, value);
#endif

    rc = msc_add_n_response_header(ctx->modsec_transaction,
        (const unsigned char *) name->data, name->len,
        (const unsigned char *) value->data, value->len);

    if (rc != 1) {
        ngx_log_error(NGX_LOG_WARN, r->connection->log, 0,
            "ModSecurity: failed to add response header \"%V\" "
            "for inspection", name);
    }

    return rc;
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_server(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    static char ngx_http_server_full_string[] = NGINX_VER;
    static char ngx_http_server_string[] = "nginx";
#if defined(nginx_version) && nginx_version >= 1011010
    static char ngx_http_server_build_string[] = NGINX_VER_BUILD;
#endif

    ngx_http_core_loc_conf_t *clcf = NULL;
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    ngx_str_t value;

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);
    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (r->headers_out.server == NULL) {
#if defined(nginx_version) && nginx_version >= 1011010
        if (clcf->server_tokens == NGX_HTTP_SERVER_TOKENS_BUILD) {
            value.data = (u_char *)ngx_http_server_build_string;
            value.len = sizeof(ngx_http_server_build_string) - 1;
        } else
#endif
        if (clcf->server_tokens) {
            value.data = (u_char *)ngx_http_server_full_string;
            value.len = sizeof(ngx_http_server_full_string) - 1;
        } else {
            value.data = (u_char *)ngx_http_server_string;
            value.len = sizeof(ngx_http_server_string) - 1;
        }
    } else {
        ngx_table_elt_t *h = r->headers_out.server;

        /* deleted (e.g. more_clear_headers Server): nginx sends no Server */
        if (h->hash == 0) {
            return 1;
        }

        /* the key as sent: lowercase from an HTTP/2 or gRPC upstream */
        name = h->key;
        value.data = h->value.data;
        value.len =  h->value.len;
    }

    return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_date(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    ngx_str_t date;

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (r->headers_out.date == NULL) {
        date.data = ngx_cached_http_time.data;
        date.len = ngx_cached_http_time.len;
    } else {
        ngx_table_elt_t *h = r->headers_out.date;

        /* deleted: nginx sends no Date */
        if (h->hash == 0) {
            return 1;
        }

        name = h->key;
        date.data = h->value.data;
        date.len = h->value.len;
    }

    return ngx_http_modsecurity_add_response_header(r, ctx, &name, &date);
}


/*
 * nginx drops Content-Length and Content-Type from a 204 in its terminal
 * header filters, which run after this one: always for HTTP/2 and HTTP/3,
 * and for HTTP/1 when it builds the status line itself (a status line passed
 * through from an upstream keeps the headers as received).  The rules must
 * not see headers that are not sent.
 */
static ngx_int_t
ngx_http_modsecurity_204_stripped(ngx_http_request_t *r)
{
    if (r->headers_out.status != NGX_HTTP_NO_CONTENT) {
        return 0;
    }

#if defined(nginx_version) && nginx_version >= 1009005
    if (r->http_version >= NGX_HTTP_VERSION_20) {
        return 1;
    }
#endif

    return r->headers_out.status_line.len == 0;
}


/*
 * nginx's chunked header filter runs after this one, so r->chunked is not
 * set yet when the rules see the headers.  Mirror its decision so that the
 * rules see what goes on the wire: 1 when it will send the body chunked, -1
 * when it cannot chunk a body of unknown length and closes the connection
 * instead (r->keepalive = 0), and 0 when it leaves the response alone.
 *
 * The HTTP/2 and HTTP/3 header filters end the chain before the chunked
 * filter runs, and a filter running after this one (gzip) can still drop
 * the length; that case is not covered here.
 */
static ngx_int_t
ngx_http_modsecurity_chunked_outcome(ngx_http_request_t *r)
{
    ngx_http_core_loc_conf_t *clcf;
    ngx_uint_t trailers = 0;

#if defined(nginx_version) && nginx_version >= 1009005
    if (r->http_version >= NGX_HTTP_VERSION_20) {
        return 0;
    }
#endif

    if (r->headers_out.status == NGX_HTTP_NOT_MODIFIED
        || r->headers_out.status == NGX_HTTP_NO_CONTENT
        || r->headers_out.status < NGX_HTTP_OK
        || r != r->main
        || r->method == NGX_HTTP_HEAD
#if defined(nginx_version) && nginx_version >= 1029003
        || (r->method == NGX_HTTP_CONNECT
            && r->headers_out.status < NGX_HTTP_SPECIAL_RESPONSE)
#endif
       )
    {
        return 0;
    }

#if defined(nginx_version) && nginx_version >= 1013002
    trailers = r->expect_trailers;
#endif

    if (r->headers_out.content_length_n != -1 && !trailers) {
        return 0;
    }

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);

    if (r->http_version >= NGX_HTTP_VERSION_11
        && clcf->chunked_transfer_encoding)
    {
        return 1;
    }

    return r->headers_out.content_length_n == -1 ? -1 : 0;
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_content_length(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    ngx_str_t value;
    char buf[NGX_INT64_LEN+2];

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    /* a 204 built by nginx (try_files =204, a DAV PUT) has a zero length */
    if (ngx_http_modsecurity_204_stripped(r)) {
        return 1;
    }

#if defined(nginx_version) && nginx_version >= 1013002
    /* The chunked filter drops the length when it sends trailers. */
    if (r->expect_trailers && ngx_http_modsecurity_chunked_outcome(r) == 1) {
        return 1;
    }
#endif

    if (r->headers_out.content_length_n >= 0)
    {
        ngx_sprintf((u_char *)buf, "%O%Z", r->headers_out.content_length_n);
        value.data = (unsigned char *)buf;
        value.len = strlen(buf);

        return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
    }

    return 1;
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_content_type(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (ngx_http_modsecurity_204_stripped(r)) {
        return 1;
    }

    if (r->headers_out.content_type.len > 0)
    {

        return ngx_http_modsecurity_add_response_header(r, ctx, &name,
            &r->headers_out.content_type);
    }

    return 1;
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_last_modified(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    u_char buf[1024], *p;
    ngx_str_t value;

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    if (r->headers_out.last_modified_time == -1) {
        return 1;
    }

    /*
     * A Last-Modified entry in the header list (an upstream's) is sent as
     * is, whatever the status: nginx's terminal header filters only reset
     * the dedicated field, and still write the list entry.  The list walk
     * skips that entry, so submit its value here.
     */
    if (r->headers_out.last_modified != NULL) {
        if (r->headers_out.last_modified->hash == 0) {
            return 1;
        }

        name = r->headers_out.last_modified->key;
        value = r->headers_out.last_modified->value;

        return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
    }

    /*
     * A Last-Modified built from last_modified_time is only sent with 200,
     * 206 and 304 (the terminal header filters, which run after this one,
     * drop it otherwise).
     */
    if (r->headers_out.status != NGX_HTTP_OK
        && r->headers_out.status != NGX_HTTP_PARTIAL_CONTENT
        && r->headers_out.status != NGX_HTTP_NOT_MODIFIED)
    {
        return 1;
    }

    p = ngx_http_time(buf, r->headers_out.last_modified_time);

    value.data = buf;
    value.len = (int)(p-buf);

    return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
}


static ngx_int_t
ngx_http_modsecurity_resolv_header_connection(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    ngx_http_core_loc_conf_t *clcf = NULL;
    char *connection = NULL;
    ngx_str_t value;

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);
    ctx = ngx_http_modsecurity_get_module_ctx(r);

    /*
     * Connection and Keep-Alive are HTTP/1 only: HTTP/2 and HTTP/3 forbid
     * connection-specific header fields (RFC 9113 8.2.2, RFC 9114 4.2) and
     * nginx does not send them there. An HTTP/2 stream is recognised by
     * r->stream, as nginx's HTTP/2 header filter does: r->http_version
     * drops to HTTP/0.9 when an upstream (or a cached entry) has no status
     * line. For HTTP/0.9, nginx's HTTP/1 header filter sends no header at
     * all.
     */
#if (NGX_HTTP_V2)
    if (r->stream) {
        return 1;
    }
#endif

#if defined(NGX_HTTP_VERSION_20)
    if (r->http_version >= NGX_HTTP_VERSION_20) {
        return 1;
    }
#endif

    if (r->http_version < NGX_HTTP_VERSION_10) {
        return 1;
    }

    /*
     * The chunked filter and, while the worker shuts down, the HTTP/1 header
     * filter clear r->keepalive after this filter has run.
     */
    if (r->headers_out.status == NGX_HTTP_SWITCHING_PROTOCOLS) {
        connection = "upgrade";
    } else if (r->keepalive && !ngx_terminate && !ngx_exiting
               && ngx_http_modsecurity_chunked_outcome(r) != -1)
    {
        connection = "keep-alive";
        if (clcf->keepalive_header)
        {
            u_char buf[1024];
            ngx_sprintf(buf, "timeout=%T%Z", clcf->keepalive_header);
            ngx_str_t name2 = ngx_string("Keep-Alive");

            value.data = buf;
            value.len = strlen((char *)buf);

            (void) ngx_http_modsecurity_add_response_header(r, ctx, &name2, &value);
        }
    } else {
        connection = "close";
    }

    value.data = (u_char *) connection;
    value.len = strlen(connection);

    return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
}

static ngx_int_t
ngx_http_modsecurity_resolv_header_transfer_encoding(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
    ngx_http_modsecurity_ctx_t *ctx = NULL;

    if (ngx_http_modsecurity_chunked_outcome(r) == 1) {
        ngx_str_t value = ngx_string("chunked");

        ctx = ngx_http_modsecurity_get_module_ctx(r);

        return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
    }

    return 1;
}

static ngx_int_t
ngx_http_modsecurity_resolv_header_vary(ngx_http_request_t *r, ngx_str_t name, off_t offset)
{
#if (NGX_HTTP_GZIP)
    ngx_http_modsecurity_ctx_t *ctx = NULL;
    ngx_http_core_loc_conf_t *clcf = NULL;

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);
    if (r->gzip_vary && clcf->gzip_vary) {
        ngx_str_t value = ngx_string("Accept-Encoding");

        ctx = ngx_http_modsecurity_get_module_ctx(r);

        return ngx_http_modsecurity_add_response_header(r, ctx, &name, &value);
    }
#endif

    return 1;
}

/*
 * Replace the response with the redirect that
 * ngx_http_modsecurity_process_intervention() set up.
 *
 * This is ngx_http_filter_finalize_request(), except that the Location
 * header survives: nginx's ngx_http_clean_header() (static, so it is
 * copied here) drops every response header, Location included, and the
 * client would get a 302 without one. Everything else is cleared the
 * same way, so no header of the replaced response (Set-Cookie,
 * Cache-Control, ...) reaches the client, and the response then goes
 * through ngx_http_special_response_handler() like a redirect returned
 * from the access phase: error_page and msie_refresh apply, and nginx
 * sends its own redirect page. As for ngx_http_filter_finalize_request(),
 * filter_finalize and the NGX_ERROR result stop the content handler from
 * sending the original body; the caller handles NGX_AGAIN the same way for
 * both.
 */
ngx_int_t
ngx_http_modsecurity_finalize_redirect(ngx_http_request_t *r, ngx_int_t status)
{
    void             *ctx;
    ngx_int_t         rc;
    ngx_str_t         url;
    ngx_table_elt_t  *location;

    url = r->headers_out.location->value;

    ngx_memzero(&r->headers_out.status,
                sizeof(ngx_http_headers_out_t)
                    - offsetof(ngx_http_headers_out_t, status));

    r->headers_out.headers.part.nelts = 0;
    r->headers_out.headers.part.next = NULL;
    r->headers_out.headers.last = &r->headers_out.headers.part;

#if defined(nginx_version) && nginx_version >= 1013002
    r->headers_out.trailers.part.nelts = 0;
    r->headers_out.trailers.part.next = NULL;
    r->headers_out.trailers.last = &r->headers_out.trailers.part;
#endif

    r->headers_out.content_length_n = -1;
    r->headers_out.last_modified_time = -1;

    location = ngx_list_push(&r->headers_out.headers);
    if (location == NULL) {
        return NGX_ERROR;
    }
    location->hash = 1;
    ngx_str_set(&location->key, "Location");
    location->value = url;
#if defined(nginx_version) && nginx_version >= 1023000
    location->next = NULL;
#endif
    r->headers_out.location = location;

    ctx = r->ctx[ngx_http_modsecurity_module.ctx_index];
    ngx_memzero(r->ctx, sizeof(void *) * ngx_http_max_module);
    r->ctx[ngx_http_modsecurity_module.ctx_index] = ctx;

    r->filter_finalize = 1;

    rc = ngx_http_special_response_handler(r, status);

    switch (rc) {

    case NGX_OK:
    case NGX_DONE:
        return NGX_ERROR;

    default:
        return rc;
    }
}


/*
 * nginx's terminal header filters (HTTP/1, HTTP/2 and HTTP/3), which run
 * after this one, turn a relative Location into an absolute URL when
 * absolute_redirect is on.  Build the same value so that the rules see the
 * Location that is sent.  Returns the value as it is when nginx leaves it
 * alone.
 */
static ngx_int_t
ngx_http_modsecurity_location(ngx_http_request_t *r, ngx_str_t *value)
{
    ngx_http_core_loc_conf_t  *clcf;
    ngx_http_core_srv_conf_t  *cscf;
    ngx_connection_t          *c;
    ngx_str_t                  host;
    ngx_uint_t                 port;
    ngx_uint_t                 https;
    u_char                    *p;
    u_char                     addr[NGX_SOCKADDR_STRLEN];

    *value = r->headers_out.location->value;

    if (value->len == 0 || value->data[0] != '/') {
        return NGX_OK;
    }

    clcf = ngx_http_get_module_loc_conf(r, ngx_http_core_module);

#if defined(nginx_version) && nginx_version >= 1011008
    if (!clcf->absolute_redirect) {
        return NGX_OK;
    }
#endif

    c = r->connection;

    if (clcf->server_name_in_redirect) {
        cscf = ngx_http_get_module_srv_conf(r, ngx_http_core_module);
        host = cscf->server_name;

    } else if (r->headers_in.server.len) {
        host = r->headers_in.server;

    } else {
        host.len = NGX_SOCKADDR_STRLEN;
        host.data = addr;

        if (ngx_connection_local_sockaddr(c, &host, 0) != NGX_OK) {
            return NGX_ERROR;
        }
    }

    https = 0;

#if defined(nginx_version) && nginx_version >= 1025000
    if (r->http_version >= NGX_HTTP_VERSION_30) {
        https = 1;
    }
#endif

#if (NGX_HTTP_SSL)
    if (c->ssl) {
        https = 1;
    }
#endif

    port = 0;

    if (clcf->port_in_redirect) {
        port = ngx_inet_get_port(c->local_sockaddr);
        if (port == (https ? 443 : 80)) {
            port = 0;
        }
    }

    p = ngx_pnalloc(r->pool, sizeof("https://:65535") - 1 + host.len
                             + r->headers_out.location->value.len);
    if (p == NULL) {
        return NGX_ERROR;
    }

    value->data = p;

    p = ngx_sprintf(p, "%s://%V", https ? "https" : "http", &host);

    if (port) {
        p = ngx_sprintf(p, ":%ui", port);
    }

    p = ngx_cpymem(p, r->headers_out.location->value.data,
                   r->headers_out.location->value.len);

    value->len = p - value->data;

    return NGX_OK;
}


/*
 * Whether the response comes from the cache of the current upstream.
 * r->cached alone is not enough: it is cleared only on a cache miss, so it
 * stays set after an X-Accel-Redirect from a cached response.  r->cache is
 * reset by ngx_http_internal_redirect() and by a new upstream, but a new
 * upstream with a cache of its own sets it again, also on a cache bypass.
 * The cache status of the current upstream tells these apart: it is 0 on a
 * new upstream and BYPASS on a bypass.
 */

ngx_uint_t
ngx_http_modsecurity_cache_hit(ngx_http_request_t *r)
{
#if (NGX_HTTP_CACHE)
    if (r->upstream == NULL || !r->cached || r->cache == NULL) {
        return 0;
    }

    switch (r->upstream->cache_status) {

    case NGX_HTTP_CACHE_HIT:
    case NGX_HTTP_CACHE_STALE:
    case NGX_HTTP_CACHE_UPDATING:
    case NGX_HTTP_CACHE_REVALIDATED:
        return 1;

    default:
        return 0;
    }
#else
    return 0;
#endif
}


ngx_int_t
ngx_http_modsecurity_header_filter_init(void)
{
    ngx_http_next_header_filter = ngx_http_top_header_filter;
    ngx_http_top_header_filter = ngx_http_modsecurity_header_filter;

#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
    ngx_http_next_early_hints_filter = ngx_http_top_early_hints_filter;
    ngx_http_top_early_hints_filter = ngx_http_modsecurity_early_hints_filter;
#endif

    return NGX_OK;
}


static ngx_table_elt_t *
ngx_http_modsecurity_response_encoding(ngx_http_request_t *r)
{
    u_char           *p, *last, *start;
    ngx_str_t        *c;
    ngx_uint_t        i;
    ngx_list_part_t  *part;
    ngx_table_elt_t  *h;

    static ngx_str_t  codings[] = {
        ngx_string("gzip"),
        ngx_string("x-gzip"),
        ngx_string("deflate"),
        ngx_string("br"),
        ngx_string("zstd"),
        ngx_string("dcb"),
        ngx_string("dcz"),
        ngx_string("pack200-gzip"),
        ngx_string("compress"),
        ngx_string("x-compress"),
        ngx_null_string
    };

    part = &r->headers_out.headers.part;
    h = part->elts;

    for (i = 0; /* void */; i++) {

        if (i >= part->nelts) {
            if (part->next == NULL) {
                break;
            }

            part = part->next;
            h = part->elts;
            i = 0;
        }

        if (h[i].hash == 0
            || h[i].key.len != sizeof("Content-Encoding") - 1
            || ngx_strncasecmp(h[i].key.data, (u_char *) "Content-Encoding",
                               sizeof("Content-Encoding") - 1) != 0)
        {
            continue;
        }

        p = h[i].value.data;
        last = p + h[i].value.len;

        while (p < last) {

            while (p < last && (*p == ' ' || *p == '\t' || *p == ',')) {
                p++;
            }

            start = p;

            while (p < last && *p != ' ' && *p != '\t' && *p != ',') {
                p++;
            }

            for (c = codings; c->len; c++) {
                if ((size_t) (p - start) == c->len
                    && ngx_strncasecmp(start, c->data, c->len) == 0)
                {
                    return &h[i];
                }
            }
        }
    }

    return NULL;
}


/*
 * Pass a main request's response header on, and record whether nginx sends
 * a body after it. The core, HTTP/2 and HTTP/3 header filters run inside
 * this call and set r->header_only for HEAD, 204 and 304 as they see fit
 * (HTTP/1 not for a 204 or 304 that carries a status line), so the log
 * phase uses what they decided. ngx_http_send_header() returns before the
 * header filters for a post_action, so the value of the response the
 * client got stays.
 */
static ngx_int_t
ngx_http_modsecurity_next_header_filter_main(ngx_http_request_t *r,
    ngx_http_modsecurity_ctx_t *ctx)
{
    ngx_int_t  rc;

    rc = ngx_http_next_header_filter(r);

    ctx->no_response_body = r->header_only
        || r->headers_out.status == NGX_HTTP_SWITCHING_PROTOCOLS;

    return rc;
}


#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
/*
 * A 103 (Early Hints) response leaves nginx through its own filter chain,
 * not through the header filter, and nginx clears r->headers_out after
 * sending it: phase 3 and the audit log never see its headers.  Phase 3
 * describes the final response, and libmodsecurity cannot inspect an
 * interim response on its own, so by default a request with a transaction
 * does not forward the 103.  "modsecurity_early_hints pass" forwards it
 * uninspected, as nginx does without ModSecurity.
 *
 * The connector cannot read the effective rule engine state (ctl:ruleEngine
 * can change it per transaction), so "drop" applies under DetectionOnly and
 * SecRuleEngine Off as well, whenever a transaction exists.
 */
static ngx_int_t
ngx_http_modsecurity_early_hints_filter(ngx_http_request_t *r)
{
    ngx_http_modsecurity_ctx_t   *ctx;
    ngx_http_modsecurity_conf_t  *mcf;

    /* nginx sends no 103 for a subrequest */
    if (r != r->main) {
        return ngx_http_next_early_hints_filter(r);
    }

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    dd("early hints filter, recovering ctx: %p", ctx);

    if (ctx == NULL) {
        return ngx_http_next_early_hints_filter(r);
    }

    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);

    if (mcf->early_hints == NGX_HTTP_MODSECURITY_EARLY_HINTS_PASS) {
        dd("forwarding the early hints response uninspected");
        return ngx_http_next_early_hints_filter(r);
    }

    ngx_log_debug0(NGX_LOG_DEBUG_HTTP, r->connection->log, 0,
                   "modsecurity: early hints not forwarded");

    return NGX_OK;
}
#endif


ngx_int_t
ngx_http_modsecurity_header_filter(ngx_http_request_t *r)
{
    ngx_http_modsecurity_ctx_t *ctx;
    ngx_http_modsecurity_conf_t *mcf;
    ngx_list_part_t *part = &r->headers_out.headers.part;
    ngx_table_elt_t *data = part->elts;
    ngx_str_t key;
    ngx_str_t value;
    ngx_uint_t i = 0;
    int ret = 0;
    int processed;
    ngx_int_t rc;
    ngx_uint_t status;
    char *http_response_ver;
    ngx_pool_t *old_pool;
    ngx_table_elt_t *encoding;


/* XXX: if NOT_MODIFIED, do we need to process it at all?  see xslt_header_filter() */

    /*
     * subrequest output reaches the body filter as part of the main
     * response; keep it in memory so that file buffers are inspected too
     */
    if (r != r->main) {
        if (ngx_http_modsecurity_get_module_ctx(r->main) != NULL) {
            r->filter_need_in_memory = 1;
        }

        return ngx_http_next_header_filter(r);
    }

    ctx = ngx_http_modsecurity_get_module_ctx(r);

    dd("header filter, recovering ctx: %p", ctx);

    if (ctx == NULL)
    {
        dd("something really bad happened or ModSecurity is disabled. going to the next filter.");
        return ngx_http_next_header_filter(r);
    }

    if (ctx->intervention_triggered) {
        return ngx_http_modsecurity_next_header_filter_main(r, ctx);
    }

/* XXX: can it happen ?  already processed i mean */
/* XXX: check behaviour on 'ModSecurity off' */

    if (ctx && ctx->processed)
    {
        /*
         * FIXME: verify if this request is already processed.
         */
        dd("Already processed... going to the next header...");
        return ngx_http_modsecurity_next_header_filter_main(r, ctx);
    }

    /*
     * Lets ask nginx to keep the response body in memory
     *
     * FIXME: I don't see a reason to keep it `1' when SecResponseBody is disabled.
     */
    encoding = ngx_http_modsecurity_response_encoding(r);

    if (encoding != NULL) {
        /* the library would only see compressed bytes; leave the body out */
        ctx->response_body_encoded = 1;

    } else {
        r->filter_need_in_memory = 1;
    }

    /*
     * Do not advertise Accept-Ranges for a response the library inspects.
     * The macro also clears r->allow_ranges, so the range filter leaves the
     * response alone even if the client's range is still set.
     */
    ngx_http_clear_accept_ranges(r);

    ctx->processed = 1;

    mcf = ngx_http_get_module_loc_conf(r, ngx_http_modsecurity_module);
    ctx->use_error_log = mcf->use_error_log;
    /*
     *
     * Assuming ModSecurity module is running immediately before the
     * ngx_http_header_filter, we will be able to populate ModSecurity with
     * headers from the headers_out structure.
     *
     * As ngx_http_header_filter place a direct call to the
     * ngx_http_write_filter_module, we cannot hook between those two. In order
     * to enumerate all headers, we first look at the headers_out structure,
     * and later we look into the ngx_list_part_t. The ngx_list_part_t must be
     * checked. Other module(s) in the chain may added some content to it.
     *
     */
    for (i = 0; ngx_http_modsecurity_headers_out[i].name.len; i++)
    {
        dd(" Sending header to ModSecurity - header: `%.*s'.",
            (int) ngx_http_modsecurity_headers_out[i].name.len,
            ngx_http_modsecurity_headers_out[i].name.data);

        /* The resolver warns itself if libmodsecurity refused the header. */
        (void) ngx_http_modsecurity_headers_out[i].resolver(r,
            ngx_http_modsecurity_headers_out[i].name,
            ngx_http_modsecurity_headers_out[i].offset);
    }

    for (i = 0 ;; i++)
    {
        if (i >= part->nelts)
        {
            if (part->next == NULL) {
                break;
            }

            part = part->next;
            data = part->elts;
            i = 0;
        }

        /*
         * A header deleted by another filter (ssi, sub_filter, headers-more,
         * ...) has its hash set to 0 and is not sent; nginx's own header
         * filter skips it the same way.
         */
        if (data[i].hash == 0) {
            continue;
        }

        /*
         * Server, Date and Last-Modified were submitted by the resolvers
         * above.  When they come from an upstream or another module, the
         * dedicated fields point at entries of this very list, so skip those
         * entries (by identity, not by name: a second header of the same name
         * is still sent and must still be inspected).
         */
        if (&data[i] == r->headers_out.server
            || &data[i] == r->headers_out.date
            || (&data[i] == r->headers_out.last_modified
                && r->headers_out.last_modified_time != -1))
        {
            continue;
        }

        key = data[i].key;
        value = data[i].value;

        if (&data[i] == r->headers_out.location) {
            if (ngx_http_modsecurity_location(r, &value) != NGX_OK) {
                return NGX_ERROR;
            }

            /* nginx sends an absolute Location under this name */
            if (value.data != data[i].value.data) {
                ngx_str_set(&key, "Location");
            }
        }

        (void) ngx_http_modsecurity_add_response_header(r, ctx, &key, &value);
    }

    /* prepare extra paramters for msc_process_response_headers() */
    if (r->err_status) {
        status = r->err_status;
    } else {
        status = r->headers_out.status;
    }

    /*
     * nginx answers HTTP/1.x requests with HTTP/1.1, and HTTP/2 and HTTP/3
     * requests with their own version. An HTTP/2 stream is recognised by
     * r->stream, as nginx's HTTP/2 header filter does: r->http_version
     * drops to HTTP/0.9 when an upstream has no status line.
     */
    http_response_ver = "HTTP 1.1";
#if (NGX_HTTP_V2)
    if (r->stream) {
        http_response_ver = "HTTP 2.0";
    }
#endif
#if defined(NGX_HTTP_VERSION_30)
    if (r->http_version == NGX_HTTP_VERSION_30) {
        http_response_ver = "HTTP 3.0";
    }
#endif

    old_pool = ngx_http_modsecurity_pcre_malloc_init(r->pool);
    processed = msc_process_response_headers(ctx->modsec_transaction, status,
                                             http_response_ver);
    ngx_http_modsecurity_pcre_malloc_done(old_pool);

    /*
     * An intervention the rules asked for comes first, even if the phase
     * also reported a failure.  A failed phase without one is answered with
     * nginx's own 500 page, not an error_page, which would serve another
     * response that the phase did not inspect.
     */
    ret = ngx_http_modsecurity_process_intervention(ctx->modsec_transaction, r, 0);
    if (ret == 0 && processed != 1) {
        ngx_log_error(NGX_LOG_ERR, r->connection->log, 0,
                      "ModSecurity: response headers phase processing "
                      "failed");
        r->error_page = 1;
        msc_update_status_code(ctx->modsec_transaction,
                               NGX_HTTP_INTERNAL_SERVER_ERROR);
        /*
         * as ngx_http_modsecurity_internal_error() does on the access side:
         * a post_action pass of this request is then ended again with the
         * 500 (ngx_http_modsecurity_served_again())
         */
        ctx->intervention_status = NGX_HTTP_INTERNAL_SERVER_ERROR;
        ret = NGX_HTTP_INTERNAL_SERVER_ERROR;
    }
    if (ret > 0) {
        /*
         * the error page is not inspected, and an internal redirect to it
         * (error_page) does not start a new transaction
         */
        ctx->intervention_triggered = 1;
        if (ctx->intervention_redirect) {
            rc = ngx_http_modsecurity_finalize_redirect(r, ret);

        } else {
            rc = ngx_http_filter_finalize_request(r,
                                                  &ngx_http_modsecurity_module,
                                                  ret);
        }

        /*
         * The response has been replaced by the error page (or the redirect
         * page), and the contexts of the other modules are gone.  If the
         * page could not be written at once (HTTP/2 flow control, a full
         * socket, limit_rate), this is NGX_AGAIN, and the rest of the page
         * is sent later; NGX_ERROR would drop it.  But the content handler
         * goes on after ngx_http_send_header(), and one that uses its own
         * context there (fastcgi, grpc, njs) would crash.
         *
         * Keep NGX_AGAIN only for handlers known to stop on r->header_only
         * and not to use a module context: the content phase handlers of
         * nginx (static, index, random_index, autoindex, gzip_static, dav:
         * no r->content_handler) and a cache hit of the current upstream.
         * Any other handler is stopped with NGX_ERROR, and the client may
         * get the page cut short; for an upstream response nginx closes the
         * connection (with HTTP/2, the stream) at its end after the page
         * anyway.
         *
         * Two cases still take the NGX_AGAIN path although the context of
         * the module that sends the response is gone: a third-party phase
         * handler, before or in the content phase, in a location with no
         * content handler (for example access_by_lua with ngx.say()), and
         * a content handler other than an upstream one in a named location
         * reached by an X-Accel-Redirect from a cached response, since
         * ngx_http_named_location() keeps r->upstream and r->cache.
         *
         * The body filter drops the body of the original response only on
         * the NGX_AGAIN path, where its handler goes on.  On NGX_ERROR (also
         * NGX_OK and NGX_DONE, which both calls above map to it) the handler
         * is stopped, and a response that still comes is the one of the
         * error page: an error_page to a proxied location answers after
         * this returns, and must be sent whole.
         */
        if (rc == NGX_AGAIN) {
            if (r->content_handler == NULL
                || ngx_http_modsecurity_cache_hit(r))
            {
                r->header_only = 1;
                ctx->response_replaced = 1;

            } else {
                return NGX_ERROR;
            }
        }

        return rc;
    }
    else if (ret < 0) {
        /*
         * Defensive: -1 means r->header_sent was already set, which cannot
         * happen on the ngx_http_send_header() path (it refuses to run the
         * header filters once headers went out). Should it ever happen,
         * NGX_ERROR aborts the connection instead of letting
         * ngx_http_filter_finalize_request() resend headers.
         */
        ctx->intervention_triggered = 1;
        return NGX_ERROR;
    }

    /*
     * header_only for HEAD, 204 and 304 is set by the header filters that
     * run after this one
     */
    if (encoding != NULL
        && !r->header_only
        && r->method != NGX_HTTP_HEAD
        && r->headers_out.status != NGX_HTTP_NO_CONTENT
        && r->headers_out.status != NGX_HTTP_NOT_MODIFIED)
    {
        ngx_log_error(NGX_LOG_INFO, r->connection->log, 0,
                      "ModSecurity: response body not inspected, "
                      "Content-Encoding is \"%V\"", &encoding->value);
    }

    /*
     * Proxies will not like this... but it is necessary to unset
     * the content length in order to manipulate the content of
     * response body in ModSecurity.
     *
     * This header may arrive at the client before ModSecurity had
     * a change to make any modification. That is why it is necessary
     * to set this to -1 here.
     *
     * We need to have some kind of flag the decide if ModSecurity
     * will make a modification or not. If not, keep the content and
     * make the proxy servers happy.
     *
     */

    /*
     * The line below is commented to make the spdy test to work
     */
     //r->headers_out.content_length_n = -1;

    return ngx_http_modsecurity_next_header_filter_main(r, ctx);
}
