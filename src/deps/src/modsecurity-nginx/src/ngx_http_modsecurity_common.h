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
#define MODSECURITY_NGINX_PATCHLEVEL "6"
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


/*
 * A rule set this process built itself (bw_modsec_stage_*()), freed once no
 * configuration block and no transaction uses it.  The sets built at
 * configuration time are not counted: a worker never frees them.
 */
typedef struct {
    ngx_queue_t                queue;
    void                      *rules;
    /* blocks that give it to new transactions, or have it staged */
    ngx_uint_t                 holders;
    /* transactions that were created with it */
    ngx_uint_t                 users;
} ngx_http_modsecurity_set_t;


typedef struct {
    ngx_http_request_t *r;
    Transaction *modsec_transaction;
    ModSecurityIntervention *delayed_intervention;

    /* the set of the transaction, NULL for one built at configuration time */
    ngx_http_modsecurity_set_t *set;

    /* rules_origin of the location the transaction was created in */
    void *rules_origin;

    /*
     * The status this module ended the request with: the status of an
     * enforced intervention (a deny, a redirect, the 500 of one that could
     * not be applied) or the 500 of a failed phase.  0 while there is none.
     * nginx can run the phases again for the same request afterwards: an
     * error_page (to a named location or a URI), or a post_action.  It is
     * then ended again with this status, or its body is dropped, see
     * ngx_http_modsecurity_served_again().
     */
    ngx_int_t intervention_status;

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
     * must not append to or re-process it.  They come when a page sent by
     * ngx_http_filter_finalize_request() could not be written at once, and
     * the content handler goes on with the body of the response the page
     * replaced.  The body filter drops that data (after an intervention,
     * see intervention_page_sent): it comes after the end of the response,
     * and no rule can see it.
     */
    unsigned response_body_processed:1;
    /*
     * After an intervention: the page that answers it (or a page that
     * replaced it, such as a 412 for a failed If-Match) has gone to the
     * next body filter with last_buf.  nginx sends no second response
     * header for a request, so data that comes after it is past the end of
     * the response, and the body filter drops it.
     */
    unsigned intervention_page_sent:1;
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
    /*
     * Set by ngx_http_modsecurity_rewrite_handler() when the request
     * entered a named location after intervention_status was set.
     */
    unsigned intervention_named:1;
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

/* the state of a staged generation of rule sets */
#define NGX_HTTP_MODSECURITY_STAGE_NONE      0
#define NGX_HTTP_MODSECURITY_STAGE_MARKING   1
#define NGX_HTTP_MODSECURITY_STAGE_BUILDING  2
#define NGX_HTTP_MODSECURITY_STAGE_BUILT     3

typedef struct {
    void                      *pool;
    ModSecurity               *modsec;
    ngx_uint_t                 rules_inline;
    ngx_uint_t                 rules_file;
    ngx_uint_t                 rules_remote;
    /*
     * ngx_http_modsecurity_conf_t * of every block, an enclosing one before
     * the blocks it encloses (the order nginx merges them in)
     */
    ngx_array_t                confs;
    /* NGX_HTTP_MODSECURITY_STAGE_* */
    ngx_uint_t                 stage;
    /* next block of confs to build */
    ngx_uint_t                 cursor;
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


#define NGX_HTTP_MODSECURITY_RULES_INLINE  0
#define NGX_HTTP_MODSECURITY_RULES_FILE    1
#define NGX_HTTP_MODSECURITY_RULES_REMOTE  2

/* one "modsecurity_rules*" directive */
typedef struct {
    ngx_uint_t                 type;
    /* the rules, the file path or the URL */
    char                      *value;
    /* named by bw_modsec_stage_file() in the staged generation */
    unsigned                   changed:1;
} ngx_http_modsecurity_source_t;


typedef struct ngx_http_modsecurity_conf_s  ngx_http_modsecurity_conf_t;

struct ngx_http_modsecurity_conf_s {
    void                      *pool;
    /* RulesSet or Rules */
    void                      *rules_set;
    /*
     * rules_set of the nearest block (this one or an enclosing one) that
     * has modsecurity_rules* directives of its own: blocks with the same
     * rules_origin have the same rules.  NULL when no block has any.
     */
    void                      *rules_origin;

    /* this block's own modsecurity_rules* directives, in order, or NULL */
    ngx_array_t               *sources;
    /* the enclosing block */
    ngx_http_modsecurity_conf_t  *parent;
    /* the set that replaces rules_set in this process, or NULL */
    ngx_http_modsecurity_set_t   *set;
    /* the set bw_modsec_stage_commit() puts there */
    ngx_http_modsecurity_set_t   *staged;
    /* the staged generation rebuilds this block */
    unsigned                   dirty:1;
    /* bw_modsec_stage_file(): this block uses the file */
    unsigned                   uses:1;
    /* in main_conf->confs */
    unsigned                   listed:1;

    ngx_flag_t                 enable;
    /*
     * "modsecurity" is set in this location{} or in one that encloses it,
     * not only at the server{} or http{} level (or not at all): with
     * "modsecurity off", the location serves a request that this module
     * has ended, when nginx runs it through an error_page to a named
     * location or a post_action, see ngx_http_modsecurity_served_again()
     */
    ngx_flag_t                 enable_in_location;
    ngx_flag_t                 use_error_log;
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
    ngx_flag_t                 sanity_checks_enabled;
#endif

    ngx_http_complex_value_t  *transaction_id;

    /* modsecurity_early_hints: NGX_HTTP_MODSECURITY_EARLY_HINTS_* */
    ngx_uint_t                 early_hints;
    /* early_hints is the default, set at no level */
    ngx_flag_t                 early_hints_default;
};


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
void ngx_http_modsecurity_flush_body_variables(ngx_http_request_t *r);
#if (NGX_PCRE2)
#define ngx_http_modsecurity_pcre_malloc_init(x) NULL
#define ngx_http_modsecurity_pcre_malloc_done(x) (void)x
#else
ngx_pool_t *ngx_http_modsecurity_pcre_malloc_init(ngx_pool_t *pool);
void ngx_http_modsecurity_pcre_malloc_done(ngx_pool_t *old_pool);
#endif

/*
 * Rule swap in a running worker, for LuaJIT FFI: nginx loads modules with
 * RTLD_GLOBAL.  Main thread of a worker only.
 *
 * begin(), stage_file() for every changed rules file, stage_step() until it
 * returns 0 (at most one set is built by a call), then commit() or abort().
 */
int bw_modsec_swap_version(void);
int bw_modsec_stage_begin(const char **err);
int bw_modsec_stage_file(const char *path);
int bw_modsec_stage_pending(void);
int bw_modsec_stage_step(const char **err);
void bw_modsec_stage_commit(void);
void bw_modsec_stage_abort(void);
int bw_modsec_live_sets(void);
int bw_modsec_retired_sets(void);

/*
 * ngx_http_modsecurity_access.c.  While on, a request that would start a
 * transaction in this process is refused with a 503; blocks with "modsecurity
 * off" are not concerned and requests that have a transaction go on.
 */
void bw_modsec_refuse(int on);

/* ngx_http_modsecurity_body_filter.c */
ngx_int_t ngx_http_modsecurity_body_filter_init(void);
ngx_int_t ngx_http_modsecurity_body_filter(ngx_http_request_t *r, ngx_chain_t *in);

/* ngx_http_modsecurity_header_filter.c */
ngx_int_t ngx_http_modsecurity_header_filter_init(void);
ngx_int_t ngx_http_modsecurity_header_filter(ngx_http_request_t *r);
ngx_int_t ngx_http_modsecurity_finalize_redirect(ngx_http_request_t *r, ngx_int_t status);
ngx_uint_t ngx_http_modsecurity_cache_hit(ngx_http_request_t *r);
#if defined(MODSECURITY_SANITY_CHECKS) && (MODSECURITY_SANITY_CHECKS)
int ngx_http_modsecurity_store_ctx_header(ngx_http_request_t *r, ngx_str_t *name, ngx_str_t *value);
#endif

/* ngx_http_modsecurity_log.c */
void ngx_http_modsecurity_log(void *log, const void* data);
ngx_int_t ngx_http_modsecurity_log_handler(ngx_http_request_t *r);

/* ngx_http_modsecurity_access.c */
ngx_int_t ngx_http_modsecurity_access_handler(ngx_http_request_t *r);
ngx_int_t ngx_http_modsecurity_rewrite_handler(ngx_http_request_t *r);
#if defined(nginx_version) && nginx_version >= 1013004
ngx_int_t ngx_http_modsecurity_precontent_handler(ngx_http_request_t *r);
#endif

#endif /* _NGX_HTTP_MODSECURITY_COMMON_H_INCLUDED_ */
