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


#ifndef _NGX_HTTP_MODSECURITY_COMMON_H_INCLUDED_
#define _NGX_HTTP_MODSECURITY_COMMON_H_INCLUDED_

#include <nginx.h>
#include <ngx_config.h>
#include <ngx_core.h>
#include <ngx_http.h>

#include <modsecurity/modsecurity.h>
#include <modsecurity/transaction.h>


/* #define MSC_USE_RULES_SET 1 */

#if defined(MODSECURITY_CHECK_VERSION)
#if MODSECURITY_VERSION_NUM >= 304010
#define MSC_USE_RULES_SET 1
#endif
#endif

#if defined(MSC_USE_RULES_SET)
#include <modsecurity/rules_set.h>
#else
#include <modsecurity/rules.h>
#endif


/**
 * TAG_NUM:
 *
 * Alpha  - 001
 * Beta   - 002
 * Dev    - 010
 * Rc1    - 051
 * Rc2    - 052
 * ...    - ...
 * Release- 100
 *
 */

#define MODSECURITY_NGINX_MAJOR "1"
#define MODSECURITY_NGINX_MINOR "0"
#define MODSECURITY_NGINX_PATCHLEVEL "5"
#define MODSECURITY_NGINX_TAG ""
#define MODSECURITY_NGINX_TAG_NUM "100"

#define MODSECURITY_NGINX_VERSION MODSECURITY_NGINX_MAJOR "." \
    MODSECURITY_NGINX_MINOR "." MODSECURITY_NGINX_PATCHLEVEL \
    MODSECURITY_NGINX_TAG

#define MODSECURITY_NGINX_VERSION_NUM MODSECURITY_NGINX_MAJOR \
    MODSECURITY_NGINX_MINOR MODSECURITY_NGINX_PATCHLEVEL \
    MODSECURITY_NGINX_TAG_NUM

#define MODSECURITY_NGINX_WHOAMI "ModSecurity-nginx v" \
    MODSECURITY_NGINX_VERSION

typedef struct {
    ngx_str_t name;
    ngx_str_t value;
} ngx_http_modsecurity_header_t;


typedef struct {
    ngx_http_request_t *r;
    Transaction *modsec_transaction;
    ModSecurityIntervention *delayed_intervention;

    /* rules_origin of the location the transaction was created in */
    void *rules_origin;

#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    /*
     * Should be filled with the headers that were sent to ModSecurity.
     *
     * The idea is to compare this set of headers with the headers that were
     * sent to the client. This check was placed because we don't have control
     * over other modules, thus, we may partially inspect the headers.
     *
     */
    ngx_array_t *sanity_headers_out;
#endif

    unsigned waiting_more_body:1;
    unsigned body_requested:1;
    unsigned processed:1;
    /*
     * State of the native logging phase, msc_process_logging(), which
     * ngx_http_modsecurity_log_handler() runs at most once per transaction:
     *
     *   logged  native_logging_failed
     *     0       0                    not attempted yet
     *     1       1                    attempt in progress, or it failed
     *     1       0                    attempt completed successfully
     *
     * "logged" is set before the native call and never cleared, so neither a
     * repeated call nor a call re-entering from libModSecurity runs the
     * logging phase again. An attempt only counts as successful once
     * msc_process_logging() has returned 1.
     */
    unsigned logged:1;
    unsigned native_logging_failed:1;
    unsigned intervention_triggered:1;
    unsigned request_body_processed:1;
    unsigned request_body_error:1;
    /*
     * Set by ngx_http_modsecurity_process_intervention() when the
     * intervention it applied was a redirect, i.e. it installed the
     * Location header. The header filter branches on this, not on
     * r->headers_out.location, which the response may carry anyway.
     */
    unsigned intervention_redirect:1;
    unsigned request_headers_processed:1;
    unsigned log_interventions_only:1;
    /*
     * Set by the header filter when a phase 3 intervention has replaced
     * the response with an error or redirect page that could not be sent
     * at once, and the content handler goes on: the body filter drops the
     * body of the original response.
     */
    unsigned response_replaced:1;
    /*
     * msc_process_response_body() ran: the response-body phase is a one-shot
     * finalize, so later body filter invocations for the same transaction
     * (a subrequest sharing the pool, or nginx re-entering the filter chain
     * after a finalize) must not append to or re-process it.
     */
    unsigned response_body_processed:1;
    /*
     * The transaction was started by ngx_http_modsecurity_precontent_handler()
     * because the access phase ended before the access phase handler ran
     * ("satisfy any"); the precontent handler goes on with it.
     */
    unsigned access_fallback:1;
    /* modsecurity_use_error_log of the location that sent the response */
    unsigned use_error_log:1;
    /*
     * What nginx decided for the response just sent: header only (HEAD, a
     * 204 or 304, r->header_only set by a module) or a 101 status (an
     * upgraded connection). Recorded by the header filter after the next
     * header filters ran, so a later post_action cannot change it.
     */
    unsigned no_response_body:1;
    unsigned response_body_encoded:1;
} ngx_http_modsecurity_ctx_t;


/*
 * nginx 1.29.0 sends a 103 (Early Hints) through its own filter chain.
 * freenginx shares the nginx_version numbering but has no Early Hints and
 * no ngx_http_top_early_hints_filter: revisit if it adds them.
 */
#if defined(nginx_version) && nginx_version >= 1029000 && !defined(freenginx)
#define NGX_HTTP_MODSECURITY_EARLY_HINTS  1
#else
#define NGX_HTTP_MODSECURITY_EARLY_HINTS  0
#endif

typedef struct {
    void                      *pool;
    ModSecurity               *modsec;
    ngx_uint_t                 rules_inline;
    ngx_uint_t                 rules_file;
    ngx_uint_t                 rules_remote;
#if (NGX_HTTP_MODSECURITY_EARLY_HINTS)
    /*
     * the first location{} that has "early_hints" and "modsecurity on"
     * and drops the 103 by default, and its server{}, for the warning of
     * ngx_http_modsecurity_init()
     */
    u_char                    *early_hints_drop_file;
    ngx_uint_t                 early_hints_drop_line;
    ngx_str_t                  early_hints_drop_location;
#endif
} ngx_http_modsecurity_main_conf_t;


typedef struct {
    void                      *pool;
    /* RulesSet or Rules */
    void                      *rules_set;
    /*
     * rules_set of the nearest block (this one or an enclosing one) that
     * has modsecurity_rules* directives of its own: blocks with the same
     * rules_origin have the same rules.  NULL when no block has any.
     */
    void                      *rules_origin;

    ngx_flag_t                 enable;
    ngx_flag_t                 use_error_log;
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    ngx_flag_t                 sanity_checks_enabled;
#endif

    ngx_http_complex_value_t  *transaction_id;

    /* modsecurity_early_hints: NGX_HTTP_MODSECURITY_EARLY_HINTS_* */
    ngx_uint_t                 early_hints;
    /* early_hints is the default, set at no level */
    ngx_flag_t                 early_hints_default;
} ngx_http_modsecurity_conf_t;


#define NGX_HTTP_MODSECURITY_EARLY_HINTS_DROP  0
#define NGX_HTTP_MODSECURITY_EARLY_HINTS_PASS  1


typedef ngx_int_t (*ngx_http_modsecurity_resolv_header_pt)(ngx_http_request_t *r, ngx_str_t name, off_t offset);

typedef struct {
    ngx_str_t name;
    ngx_uint_t offset;
    ngx_http_modsecurity_resolv_header_pt resolver;
} ngx_http_modsecurity_header_out_t;


extern ngx_module_t ngx_http_modsecurity_module;

/* ngx_http_modsecurity_module.c */
int ngx_http_modsecurity_process_intervention (Transaction *transaction, ngx_http_request_t *r, ngx_int_t early_log);
ngx_http_modsecurity_ctx_t *ngx_http_modsecurity_create_ctx(ngx_http_request_t *r);
ngx_http_modsecurity_ctx_t *ngx_http_modsecurity_get_module_ctx(ngx_http_request_t *r);
char *ngx_str_to_char(ngx_str_t a, ngx_pool_t *p);
#if (NGX_PCRE2)
#define ngx_http_modsecurity_pcre_malloc_init(x) NULL
#define ngx_http_modsecurity_pcre_malloc_done(x) (void)x
#else
ngx_pool_t *ngx_http_modsecurity_pcre_malloc_init(ngx_pool_t *pool);
void ngx_http_modsecurity_pcre_malloc_done(ngx_pool_t *old_pool);
#endif

/* ngx_http_modsecurity_body_filter.c */
ngx_int_t ngx_http_modsecurity_body_filter_init(void);
ngx_int_t ngx_http_modsecurity_body_filter(ngx_http_request_t *r, ngx_chain_t *in);

/* ngx_http_modsecurity_header_filter.c */
ngx_int_t ngx_http_modsecurity_header_filter_init(void);
ngx_int_t ngx_http_modsecurity_header_filter(ngx_http_request_t *r);
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
int ngx_http_modsecurity_store_ctx_header(ngx_http_request_t *r, ngx_str_t *name, ngx_str_t *value);
#endif

/* ngx_http_modsecurity_log.c */
void ngx_http_modsecurity_log(void *log, const void* data);
ngx_int_t ngx_http_modsecurity_log_handler(ngx_http_request_t *r);

/* ngx_http_modsecurity_access.c */
ngx_int_t ngx_http_modsecurity_access_handler(ngx_http_request_t *r);
#if defined(nginx_version) && nginx_version >= 1013004
ngx_int_t ngx_http_modsecurity_precontent_handler(ngx_http_request_t *r);
#endif

#endif /* _NGX_HTTP_MODSECURITY_COMMON_H_INCLUDED_ */
