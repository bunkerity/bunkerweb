/*
 * ModSecurity, http://www.modsecurity.org/
 * Copyright (c) 2015 - 2023 Trustwave Holdings, Inc. (http://www.trustwave.com/)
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

#include "modsecurity/transaction.h"

#ifdef WITH_YAJL
#include <yajl/yajl_tree.h>
#include <yajl/yajl_gen.h>
#endif

#include <stdio.h>
#include <string.h>

#include <cstdio>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
#include <unordered_map>
#include <vector>

#include "modsecurity/actions/action.h"
#include "src/actions/disruptive/deny.h"
#include "modsecurity/intervention.h"
#include "modsecurity/modsecurity.h"
#include "src/request_body_processor/multipart.h"
#include "src/request_body_processor/xml.h"
#ifdef WITH_YAJL
#include "src/request_body_processor/json.h"
#endif
#include "modsecurity/audit_log.h"
#include "src/unique_id.h"
#include "src/utils/string.h"
#include "src/utils/system.h"
#include "src/utils/decode.h"
#include "src/utils/random.h"
#include "modsecurity/rule.h"
#include "modsecurity/rule_message.h"
#include "modsecurity/rules_set_properties.h"
#include "src/actions/disruptive/allow.h"
#include "src/variables/remote_user.h"

#ifdef WIN32
#include "src/compat/msvc.h"
#endif


using modsecurity::actions::Action;
using modsecurity::RequestBodyProcessor::Multipart;
using modsecurity::RequestBodyProcessor::kRequestBodyNoFilesDefaultLimit;
using modsecurity::RequestBodyProcessor::XML;

namespace modsecurity {

static constexpr uint64_t kRequestBodyDefaultLimit = 134217728;
static constexpr uint64_t kResponseBodyDefaultLimit = 524288;


static uint64_t bodyLimit(const ConfigUnsignedLong &limit,
    uint64_t defaultLimit) {
    return limit.m_set ? limit.m_value : defaultLimit;
}


static RulesSetProperties::BodyLimitAction bodyLimitAction(
    RulesSetProperties::BodyLimitAction action) {
    if (action == RulesSetProperties::PropertyNotSetBodyLimitAction) {
        return RulesSetProperties::RejectBodyLimitAction;
    }
    return action;
}


static bool requestBodyAccess(int secRequestBodyAccess,
    int ctlRequestBodyAccess) {
    if (ctlRequestBodyAccess != RulesSetProperties::PropertyNotSetConfigBoolean) {
        return ctlRequestBodyAccess == RulesSetProperties::TrueConfigBoolean;
    }
    return secRequestBodyAccess != RulesSetProperties::FalseConfigBoolean;
}

/*
 * FULL_REQUEST is the request line, a blank line, the request headers (one
 * "name: value" line each), a blank line and the request body, as in
 * ModSecurity v2. FULL_REQUEST_LENGTH is its length.
 */
static void setFullRequest(Transaction *t) {
    std::string fullRequest(t->m_variableRequestLine.m_value);
    fullRequest.append("\n\n");

    std::vector<const VariableValue *> l;
    t->m_variableRequestHeaders.resolve(&l);
    for (const auto *h : l) {
        fullRequest.append(h->getKey()).append(": ")
            .append(h->getValue()).append("\n");
        delete h;
    }
    fullRequest.append("\n");
    fullRequest.append(t->m_requestBody.str());

    t->m_variableFullRequest.set(fullRequest, t->m_variableOffset);
    t->m_variableFullRequestLength.set(std::to_string(fullRequest.size()),
        t->m_variableOffset);
}

/**
 * @name    Transaction
 * @brief   Represents the inspection on an entire request.
 *
 * An instance of the Transaction class represents an entire request, on its
 * different phases.
 *
 * @param ms ModSecurity core instance.
 * @param rules Rules instance.
 *
 * Example Usage:
 * @code
 *
 * using ModSecurity::ModSecurity;
 * using ModSecurity::Rules;
 * using ModSecurity::Transaction;
 *
 * ModSecurity *modsec;
 * ModSecurity::Rules *rules;
 *
 * modsec = new ModSecurity();
 * rules = new Rules();
 * rules->loadFromUri(rules_file);
 *
 * Transaction *modsecTransaction = new Transaction(modsec, rules);
 * modsecTransaction->processConnection("127.0.0.1", 33333, "127.0.0.1", 8080);
 *
 * if (modsecTransaction->intervention()) {
 *     std::cout << "There is an intervention" << std::endl;
 * }
 *
 * ...
 *
 * delete modsecTransaction;
 *
 * @endcode
 *
 */

static std::string get_id(const char *id, const time_t timestamp) {
    return (id == nullptr) ?
        std::to_string(timestamp) +
            std::to_string(modsecurity::utils::generate_transaction_unique_id())
        : id;
}

Transaction::Transaction(ModSecurity *ms, RulesSet *rules, void *logCbData)
    : Transaction(ms, rules, nullptr, logCbData) { }

Transaction::Transaction(ModSecurity *ms, RulesSet *rules, const char *id, void *logCbData)
    : Transaction(ms, rules, id, logCbData, std::time(nullptr)) { }

Transaction::Transaction(ModSecurity *ms, RulesSet *rules, const char *id,
    void *logCbData, const time_t timestamp)
    : m_creationTimeStamp(utils::cpu_seconds()),
    m_ARGScombinedSizeDouble(0),
    m_clientPort(0),
    m_highestSeverityAction(255),
    m_httpCodeReturned(200),
    m_serverPort(0),
    m_ms(ms),
    m_requestBodyType(UnknownFormat),
    m_requestBodyProcessor(UnknownFormat),
    m_rules(rules),
    m_requestBodyAccess(RulesSet::PropertyNotSetConfigBoolean),
    m_ctlAuditEngine(AuditLog::AuditLogStatus::NotSetLogStatus),
    m_id(get_id(id, timestamp)),
    m_skip_next(0),
    m_allowType(modsecurity::actions::disruptive::NoneAllowType),
    m_timeStamp(timestamp),
    m_collections(ms->m_global_collection, ms->m_ip_collection,
        ms->m_session_collection, ms->m_user_collection,
        ms->m_resource_collection),
#ifdef WITH_LIBXML2
    m_xml(new RequestBodyProcessor::XML(this)),
#else
    m_xml(nullptr),
#endif
#ifdef WITH_YAJL
    m_json(new RequestBodyProcessor::JSON(this)),
#else
    m_json(nullptr),
#endif
    m_secRuleEngine(RulesSetProperties::PropertyNotSetRuleEngine),
    m_secXMLParseXmlIntoArgs(rules->m_secXMLParseXmlIntoArgs),
    m_logCbData(logCbData),
    TransactionAnchoredVariables(this) {
    m_variableUrlEncodedError.set("0", 0);
    m_variableMscPcreError.set("0", 0);
    m_variableMscPcreLimitsExceeded.set("0", 0);

    ms_dbg(4, "Initializing transaction");

    intervention::clean(&m_it);
}


Transaction::~Transaction() {
    m_responseBody.str(std::string());
    m_responseBody.clear();

    m_requestBody.str(std::string());
    m_requestBody.clear();

    m_rulesMessages.clear();

    intervention::free(&m_it);
    intervention::clean(&m_it);

#ifdef WITH_YAJL
    delete m_json;
#endif
#ifdef WITH_LIBXML2
    delete m_xml;
#endif
}


/**
 * @name    debug
 * @brief   Prints a message on the debug logs.
 *
 * Debug logs are important during the rules creation phase, this method can be
 * used to print message on this debug log.
 *
 * @param level Debug level, current supported from 0 to 9.
 * @param message Message to be logged.
 *
 */
#ifndef NO_LOGS
void Transaction::debug(int level, const std::string& message) const {
    if (m_rules == NULL) {
        return;
    }

    m_rules->debug(level, m_id, m_uri, message);
}
#endif

/**
 * @name    processConnection
 * @brief   Perform the analysis on the connection.
 *
 * This method should be called at very beginning of a request process, it is
 * expected to be executed prior to the virtual host resolution, when the
 * connection arrives on the server.
 *
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity Transaction.
 * @param client Client's IP address in text format.
 * @param cPort Client's port
 * @param server Server's IP address in text format.
 * @param sPort Server's port
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processConnection(const char *client, int cPort,
    const char *server, int sPort) {
    m_clientIpAddress = client;
    m_serverIpAddress = server;
    if (m_requestHostName.empty() == true) {
        m_requestHostName = server;
    }
    this->m_clientPort = cPort;
    this->m_serverPort = sPort;
    ms_dbg(4, "Transaction context created.");
    ms_dbg(4, "Starting phase CONNECTION. (SecRules 0)");


    m_variableRemoteHost.set(m_clientIpAddress, m_variableOffset);
    m_variableUniqueID.set(m_id, m_variableOffset);
    m_variableRemoteAddr.set(m_clientIpAddress, m_variableOffset);
    m_variableServerAddr.set(m_serverIpAddress, m_variableOffset);
    m_variableServerPort.set(std::to_string(this->m_serverPort),
        m_variableOffset);
    m_variableRemotePort.set(std::to_string(this->m_clientPort),
        m_variableOffset);

    this->m_rules->evaluate(modsecurity::ConnectionPhase, this);
    return true;
}


bool Transaction::extractArguments(const std::string &orig,
    const std::string& buf, size_t offset) {
    char sep1 = '&';
    if (m_rules->m_secArgumentSeparator.m_set) {
        sep1 = m_rules->m_secArgumentSeparator.m_value.at(0);
    }
    const auto key_value_sets = utils::string::ssplit(buf, sep1);

    for (const auto &t : key_value_sets) {
        const auto sep2 = '=';
        auto [key, value] = utils::string::ssplit_pair(t, sep2);

        int invalid_count;
        utils::urldecode_nonstrict_inplace(key, invalid_count);
        utils::urldecode_nonstrict_inplace(value, invalid_count);

        if (invalid_count > 0) {
            m_variableUrlEncodedError.set("1", m_variableOffset);
        }

        addArgument(orig, key, value, offset);
        offset = offset + t.size() + 1;
    }

    return true;
}


bool Transaction::addArgument(const std::string& orig, const std::string& key,
    const std::string& value, size_t offset) {
    // offset is where "key=value" starts; the value follows the '='.
    return addArgumentWithOffsets(orig, key, value, offset,
        offset + key.size() + 1);
}


/**
 * Adds one request argument to ARGS (and to ARGS_GET for orig "GET", or to
 * ARGS_POST for "POST" and the multipart processor's "BODY"),
 * applying SecArgumentsLimit and updating ARGS_COMBINED_SIZE. Every body
 * processor adds its arguments through here, so that the limits apply to
 * all of them alike. keyOffset and valueOffset are the positions of the
 * name and the value in the request data.
 */
bool Transaction::addArgumentWithOffsets(const std::string& orig,
    const std::string& key, const std::string& value, size_t keyOffset,
    size_t valueOffset) {
    ms_dbg(4, "Adding request argument (" + orig + "): name \"" + \
                key + "\", value \"" + value + "\"");

    if (m_rules->m_argumentsLimit.m_set
            && m_variableArgs.size() >= m_rules->m_argumentsLimit.m_value) {
        ms_dbg(4, "Skipping request argument, over limit (" + std::to_string(m_rules->m_argumentsLimit.m_value) + ")")
        return false;
    }

    m_variableArgs.set(key, value, valueOffset);

    if (orig == "GET") {
        m_variableArgsGet.set(key, value, valueOffset);
    } else if (orig == "POST" || orig == "BODY") {
        m_variableArgsPost.set(key, value, valueOffset);
    }

    m_ARGScombinedSizeDouble = m_ARGScombinedSizeDouble + \
        key.length() + value.length();

    m_variableARGScombinedSize.set(std::to_string(m_ARGScombinedSizeDouble),
        keyOffset, key.size());
    m_variableARGScombinedSize.set(std::to_string(m_ARGScombinedSizeDouble),
        valueOffset, value.length());

    return true;
}


/*
 * Length of the part of the request target that precedes its origin form
 * (RFC 9112, section 3.2.1), or 0 if the target is not in absolute form.
 * The scheme is ALPHA *( ALPHA / DIGIT / "+" / "-" / "." ) (RFC 3986,
 * section 3.1). The prefix is:
 * - "scheme://authority", the authority ending at the first "/" or "?"
 *   (RFC 3986, section 3.2; a fragment is already removed); *authority is
 *   set to true;
 * - "scheme:" when the scheme is followed by a single "/", by "?" or by
 *   nothing ("http:/admin", "http:?a=b", "http:"). Any valid scheme is
 *   removed: httpd serves such a target with "http" or "https" as the
 *   path that follows, and rejects other schemes.
 * Any other target ("/x", "*", "host:443", "http:admin") gives 0.
 */
static size_t absoluteFormPrefixLength(const std::string &target,
    bool *authority) {
    *authority = false;
    size_t colon = target.find(':');
    if (colon == std::string::npos || colon == 0) {
        return 0;
    }
    for (size_t i = 0; i < colon; i++) {
        char c = target[i];
        bool alpha = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
        bool other = (c >= '0' && c <= '9') || c == '+' || c == '-'
            || c == '.';
        if (!alpha && (i == 0 || !other)) {
            return 0;
        }
    }
    size_t rest = colon + 1;
    if (target.compare(rest, 2, "//") == 0) {
        *authority = true;
        size_t end = target.find_first_of("/?", rest + 2);
        if (end == std::string::npos) {
            return target.size();
        }
        return end;
    }
    if (rest == target.size() || target[rest] == '/' || target[rest] == '?') {
        return rest;
    }
    return 0;
}


/**
 * @name    processURI
 * @brief   Perform the analysis on the URI and all the query string variables.
 *
 * This method should be called at very beginning of a request process, it is
 * expected to be executed prior to the virtual host resolution, when the
 * connection arrives on the server.
 *
 * @note There is no direct connection between this function and any phase of
 *       the SecLanguage's phases. It is something that may occur between the
 *       SecLanguage phase 1 and 2.
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 * @param uri   Uri.
 * @param method   Method (GET, POST, PUT).
 * @param http_version   Http version (1.0, 1.1, 2.0).
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processURI(const char *uri, const char *method,
    const char *http_version) {

    ms_dbg(4, "Starting phase URI. (SecRules 0 + 1/2)");

    m_httpVersion = http_version;
    m_uri = uri;
    std::string uri_s(uri);

    // any uri-fragment that was received should only be retained in
    // - m_uri
    // - m_variableRequestURIRaw
    // - m_variableRequestLine
    size_t pos_raw_fragment = uri_s.find("#");
    if (pos_raw_fragment != std::string::npos) {
        uri_s = uri_s.substr(0, pos_raw_fragment);
    }

    // Rules see the request target in origin form (RFC 9112, section 3.2.1):
    // an absolute-form target loses "scheme://authority", and a target with
    // a scheme and no authority ("http:/admin") loses "scheme:". When an
    // absolute-form target with an authority has no path ("http://host",
    // "http://host?a=b"), the path is "/", because an empty path in absolute
    // form is equivalent to "/" (RFC 9110, section 4.2.3), or "*" for
    // OPTIONS, as httpd does. A target without an authority and without a
    // path ("?a=b", "http:?a=b", "http:") is not a valid origin form: it gets
    // an empty PATH_INFO, REQUEST_FILENAME and REQUEST_BASENAME, not a "/"
    // the client did not send. Any other target is kept as sent.
    bool authority;
    size_t origin_start = absoluteFormPrefixLength(uri_s, &authority);
    std::string origin(uri_s, origin_start);
    // The inserted "/" or "*" is not part of the target as sent, so the
    // anchored spans below do not cover it: PATH_INFO and REQUEST_FILENAME
    // get length 0, and the span of REQUEST_URI leaves it out. Matching
    // uses the values only, so it is not affected.
    if (authority && (origin.empty() || origin[0] == '?')) {
        origin.insert(0, strcmp(method, "OPTIONS") == 0 ? "*" : "/");
    }

    size_t pos_raw_query = uri_s.find("?");

    std::string path_info_raw;
    size_t pos_origin_query = origin.find("?");
    if (pos_origin_query == std::string::npos) {
        path_info_raw = origin;
    } else {
        path_info_raw = std::string(origin, 0, pos_origin_query);
    }
    std::string path_info = utils::uri_decode(path_info_raw);

    m_uri_decoded = utils::uri_decode(uri_s);

    size_t var_size = pos_raw_query;

    m_variableRequestMethod.set(method, 0);


    std::string requestLine(std::string(method) + " " + std::string(uri));
    m_variableRequestLine.set(requestLine \
        + " HTTP/" + std::string(http_version), m_variableOffset);

    m_variableRequestProtocol.set("HTTP/" + std::string(http_version),
        m_variableOffset + requestLine.size() + 1);

    m_uri_no_query_string_decoded = path_info;

    if (pos_raw_query != std::string::npos) {
        std::string qry = std::string(uri_s, pos_raw_query + 1,
            uri_s.length() - (pos_raw_query + 1));
        m_variableQueryString.set(qry, pos_raw_query + 1
            + std::string(method).size() + 1);
    }


    if (var_size == std::string::npos) {
        var_size = uri_s.size();
    }
    var_size = var_size - origin_start;

    m_variablePathInfo.set(path_info, m_variableOffset + strlen(method) +
        1 + origin_start, var_size);
    m_variableRequestFilename.set(path_info,  m_variableOffset +
        strlen(method) + 1 + origin_start, var_size);


    size_t offset = path_info.find_last_of("/\\");
    if (offset != std::string::npos && path_info.length() > offset + 1) {
        std::string basename = std::string(path_info, offset + 1,
            path_info.length() - (offset + 1));
        m_variableRequestBasename.set(basename, m_variableOffset +
            strlen(method) + 1 + origin_start + offset + 1);
    }

    m_variableOffset = m_variableRequestLine.m_value.size();

    std::string parsedURI = utils::uri_decode(origin);

    m_variableRequestURI.set(parsedURI, std::string(method).size() + 1
        + origin_start, uri_s.size() - origin_start);
    m_variableRequestURIRaw.set(uri, std::string(method).size() + 1);

    if (m_variableQueryString.m_value.empty() == false) {
        extractArguments("GET", m_variableQueryString.m_value,
            m_variableQueryString.m_offset);
    }

    m_variableOffset = m_variableOffset + 1;
    return true;
}


/**
 * @name    processRequestHeaders
 * @brief   Perform the analysis on the request readers.
 *
 * This method perform the analysis on the request headers, notice however
 * that the headers should be added prior to the execution of this function.
 *
 * @note Remember to check for a possible intervention.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processRequestHeaders() {
    ms_dbg(4, "Starting phase REQUEST_HEADERS.  (SecRules 1)");

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Rule engine disabled, returning...");
        return true;
    }

    this->m_rules->evaluate(modsecurity::RequestHeadersPhase, this);

    return true;
}


/*
 * SERVER_NAME from a Host header value: the host as the web server compares
 * it when it chooses the virtual host (S006 decision 3), in lower case and
 * without the port and a trailing dot. An IPv6 literal keeps its brackets.
 */
static std::string serverNameFromHost(const std::string &value) {
    std::string host;
    if (!value.empty() && value[0] == '[') {
        const size_t end = value.find(']');
        host = (end == std::string::npos) ? value : value.substr(0, end + 1);
    } else {
        host = value.substr(0, value.find(':'));
    }
    host = utils::string::tolower(host);
    while (!host.empty() && host.back() == '.') {
        host.pop_back();
    }
    return host;
}


/**
 * @name    addRequestHeader
 * @brief   Adds a request header
 *
 * With this method it is possible to feed ModSecurity with a request header.
 *
 * @note This function expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param key   header name.
 * @param value header value.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::addRequestHeader(const std::string& key,
    const std::string& rawValue) {
    m_variableRequestHeadersNames.set(key, key, m_variableOffset);

    m_variableOffset = m_variableOffset + key.size() + 2;

    /*
     * Leading and trailing whitespace (SP and HTAB) is not part of a field
     * value (RFC 9110, section 5.5). Remove it before the value is stored
     * and used, for example to choose the request body processor. The
     * offsets still count the value as it was received.
     */
    size_t valueStart = rawValue.find_first_not_of(" \t");
    if (valueStart == std::string::npos) {
        valueStart = rawValue.size();
    }
    const size_t valueEnd = rawValue.find_last_not_of(" \t");
    const std::string value = (valueEnd == std::string::npos) ? "" :
        rawValue.substr(valueStart, valueEnd - valueStart + 1);
    m_variableOffset = m_variableOffset + valueStart;

    m_variableRequestHeaders.set(key, value, m_variableOffset);


    std::string keyl = utils::string::tolower(key);
    if (keyl == "authorization") {
        std::vector<std::string> type = utils::string::split(value, ' ');
        m_variableAuthType.set(type[0], m_variableOffset);
    }

    if (keyl == "cookie") {
        size_t localOffset = m_variableOffset;
        size_t pos;

        std::vector<std::string> cookies = utils::string::ssplit(value, ';');

        if (!cookies.empty()) {
            // Get rid of any optional whitespace after the cookie-string
            // (i.e. after the end of the final cookie-pair)
            std::string& final_cookie_pair = cookies.back();
            while (!final_cookie_pair.empty() && isspace(final_cookie_pair.back())) {
                final_cookie_pair.pop_back();
            }
        }

        for (const std::string &c : cookies) {
            // skip empty substring, eg "Cookie: ;;foo=bar"
            if (c.empty() == true) {
                localOffset++; // add length of ';'
                continue;
            }

            // find the first '='
            pos = c.find_first_of("=", 0);
            std::string ckey;
            std::string cval = "";

            // if the cookie doesn't contains '=', its just a key
            if (pos == std::string::npos) {
                ckey = c;
            }
            // else split to two substrings by first =
            else {
                ckey = c.substr(0, pos);
                // value will contains the next '=' chars if exists
                // eg. foo=bar=baz -> key: foo, value: bar=baz
                cval = c.substr(pos+1);
            }

            // ltrim the key - following the modsec v2 way
            while (ckey.empty() == false && isspace(ckey[0])) {
                ckey.erase(0, 1);
                localOffset++;
            }

            // A piece with neither a name nor '=' (eg: "Cookie: a=1; ; b=2")
            // carries nothing: skip it. A cookie with an empty name
            // (eg: "Cookie:   =bar;") is kept under the empty name, as an
            // argument without a name is, so that its value reaches the
            // rules.
            if (ckey.empty() == true && pos == std::string::npos) {
                localOffset = localOffset + c.length() + 1;
                continue;
            }
            else {
                // set cookie name
                m_variableRequestCookiesNames.set(ckey,
                        ckey, localOffset);
                localOffset = localOffset + ckey.size() + 1;
                // set cookie value
                m_variableRequestCookies.set(ckey, cval,
                        localOffset);
                localOffset = localOffset + cval.size() + 1;
            }
        }
    }
    /**
     * Simple check to decide the request body content. This is not the right
     * place, the "body processor" should be able to tell what he is capable
     * to deal with.
     *
     */

    if (keyl == "content-type") {
        std::string multipart("multipart/form-data");
        std::string urlencoded("application/x-www-form-urlencoded");
        std::string l = utils::string::tolower(value);
        if (l.compare(0, multipart.length(), multipart) == 0) {
            this->m_requestBodyType = MultiPartRequestBody;
            m_variableReqbodyProcessor.set("MULTIPART", m_variableOffset);
        }

        if (l.compare(0, urlencoded.length(), urlencoded) == 0) {
            this->m_requestBodyType = WWWFormUrlEncoded;
            m_variableReqbodyProcessor.set("URLENCODED", m_variableOffset);
        }
    }

    if (keyl == "host") {
        m_variableServerName.set(serverNameFromHost(value), m_variableOffset);
    }
    m_variableOffset = m_variableOffset + (rawValue.size() - valueStart) + 1;

    return 1;
}


/**
 * @name    addRequestHeader
 * @brief   Adds a request header
 *
 * With this method it is possible to feed ModSecurity with a request header.
 *
 * @note This function expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param key   header name.
 * @param value header value.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::addRequestHeader(const unsigned char *key,
    const unsigned char *value) {
    return this->addRequestHeader(key,
        strlen(reinterpret_cast<const char *>(key)),
        value,
        strlen(reinterpret_cast<const char *>(value)));
}


/**
 * @name    addRequestHeader
 * @brief   Adds a request header
 *
 * Do not expect a NULL terminated string, instead it expect the string and the
 * string size, for the value and key.
 *
 * @param transaction   ModSecurity transaction.
 * @param key     header name.
 * @param key_n   header name size.
 * @param value   header value.
 * @param value_n header value size.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
int Transaction::addRequestHeader(const unsigned char *key, size_t key_n,
    const unsigned char *value, size_t value_n) {
    std::string keys;
    std::string values;

    keys.assign(reinterpret_cast<const char *>(key), key_n);
    values.assign(reinterpret_cast<const char *>(value), value_n);

    return this->addRequestHeader(keys, values);
}


/**
 * @name    processRequestBody
 * @brief   Perform the request body (if any)
 *
 * This method perform the analysis on the request body. It is optional to
 * call that function. If this API consumer already know that there isn't a
 * body for inspect it is recommended to skip this step.
 *
 * @note It is necessary to "append" the request body prior to the execution
 *       of this function.
 * @note Remember to check for a possible intervention.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processRequestBody() {
    ms_dbg(4, "Starting phase REQUEST_BODY. (SecRules 2)");

    if (getRuleEngineState() == RulesSetProperties::DisabledRuleEngine) {
        ms_dbg(4, "Rule engine disabled, returning...");
        return true;
    }

    if (m_variableInboundDataError.m_value.empty() == true) {
        m_variableInboundDataError.set("0", 0);
    }

    if (requestBodyAccess(m_rules->m_secRequestBodyAccess,
        m_requestBodyAccess) == false) {
        if (m_rules->m_secRequestBodyAccess
            == RulesSetProperties::FalseConfigBoolean) {
            ms_dbg(4, "Request body processing is disabled");
        } else {
            ms_dbg(4, "Request body processing is enabled, but " \
                "disabled to this transaction due to ctl:requestBodyAccess " \
                "action");
        }
        m_variableReqbodyError.set("0", m_variableOffset);
        m_variableReqbodyProcessorError.set("0", m_variableOffset);
        /*
         * FULL_REQUEST does not depend on body access: without it, it holds
         * the request line and the headers.
         */
        setFullRequest(this);
        /*
         * SecRequestBodyAccess (and ctl:requestBodyAccess) only controls
         * whether the body is parsed and exposed through variables. Phase 2
         * rules must still run either way, otherwise every non-body rule in
         * phase 2 is silently skipped (issue #2465).
         */
        this->m_rules->evaluate(modsecurity::RequestBodyPhase, this);
        return true;
    }
    if (m_rules->m_secRequestBodyAccess
        == RulesSetProperties::FalseConfigBoolean) {
        ms_dbg(4, "Request body processing is disabled, but " \
            "enabled to this transaction due to ctl:requestBodyAccess " \
            "action");
    }

    /*
     * Process the request body even if there is nothing to be done.
     *
     * if (m_requestBody.tellp() <= 0) {
     *     return true;
     * }
     *
     */
    std::unique_ptr<std::string> a = m_variableRequestHeaders.resolveFirst(
        "Content-Type");

    bool requestBodyNoFilesLimitExceeded = false;
    if ((m_requestBodyType == WWWFormUrlEncoded) ||
        (m_requestBodyProcessor == JSONRequestBody) ||
        (m_requestBodyProcessor == XMLRequestBody)) {
        if ((m_rules->m_requestBodyNoFilesLimit.m_set)
            && (m_requestBody.str().size() > m_rules->m_requestBodyNoFilesLimit.m_value)) {
            m_variableReqbodyError.set("1", 0);
            m_variableReqbodyErrorMsg.set("Request body excluding files is bigger than the maximum expected.", 0);
            m_variableInboundDataError.set("1", m_variableOffset);
            ms_dbg(5, "Request body excluding files is bigger than the maximum expected. Limit: " \
                + std::to_string(m_rules->m_requestBodyNoFilesLimit.m_value));
            requestBodyNoFilesLimitExceeded = true;
	}
    }

    /*
     * ctl:requestBodyProcessor=XML or =JSON is accepted on every build. When
     * the library that parses the body is not part of this build, the body
     * is not parsed: report a body processor error, as a parse error would,
     * instead of letting the body reach the rules as a clean one. An empty
     * body gets the result a build with the library gives: the XML branch
     * rejects it, the JSON branch ignores the parser's error on it.
     */
#if !defined(WITH_LIBXML2) || !defined(WITH_YAJL)
    auto processorNotAvailable = [this, requestBodyNoFilesLimitExceeded](
        const std::string &name, bool emptyBodyIsValid) {
        if (requestBodyNoFilesLimitExceeded) {
            /* REQBODY_ERROR is already set, and the parser is skipped */
            return;
        }
        if (emptyBodyIsValid && m_requestBody.str().empty()) {
            m_variableReqbodyError.set("0", m_variableOffset);
            m_variableReqbodyProcessorError.set("0", m_variableOffset);
            return;
        }
        /*
         * the prefix of the XML, JSON and multipart parse errors, then the
         * text ModSecurity v2 uses for JSON without YAJL; v2 logs it at level 2
         */
        const std::string msg(name + " parsing error: " + name
            + " support was not enabled");
        ms_dbg(2, msg + ", the request body was not parsed");
        m_variableReqbodyError.set("1", m_variableOffset);
        m_variableReqbodyProcessorError.set("1", m_variableOffset);
        m_variableReqbodyErrorMsg.set(msg, m_variableOffset);
        m_variableReqbodyProcessorErrorMsg.set(msg, m_variableOffset);
    };
#endif

    if (m_requestBodyProcessor == XMLRequestBody) {
#ifdef WITH_LIBXML2
        // large size might cause issues in the parsing itself; omit if exceeded
        if (!requestBodyNoFilesLimitExceeded) {
            std::string error;
            if (m_xml->init() == true) {
                m_xml->processChunk(m_requestBody.str().c_str(),
                    m_requestBody.str().size(),
                    &error);
                m_xml->complete(&error);
            }
            if (error.empty() == false) {
                m_variableReqbodyError.set("1", m_variableOffset);
                m_variableReqbodyErrorMsg.set("XML parsing error: " + error,
                    m_variableOffset);
                m_variableReqbodyProcessorErrorMsg.set("XML parsing error: " \
                    + error, m_variableOffset);
                m_variableReqbodyProcessorError.set("1", m_variableOffset);
            } else {
                m_variableReqbodyError.set("0", m_variableOffset);
                m_variableReqbodyProcessorError.set("0", m_variableOffset);
            }
        }
#else
        processorNotAvailable("XML", false);
#endif
    } else if (m_requestBodyProcessor == JSONRequestBody) {
#ifdef WITH_YAJL
        // large size might cause issues in the parsing itself; omit if exceeded
        if (!requestBodyNoFilesLimitExceeded) {
            std::string error;
            if (m_rules->m_requestBodyJsonDepthLimit.m_set) {
                m_json->setMaxDepth(m_rules->m_requestBodyJsonDepthLimit.m_value);
            }
            if (m_json->init() == true) {
                m_json->processChunk(m_requestBody.str().c_str(),
                    m_requestBody.str().size(),
                    &error);
                m_json->complete(&error);
            }
            if (error.empty() == false && m_requestBody.str().size() > 0) {
                m_variableReqbodyError.set("1", m_variableOffset);
                m_variableReqbodyProcessorError.set("1", m_variableOffset);
                m_variableReqbodyErrorMsg.set("JSON parsing error: " + error,
                    m_variableOffset);
                m_variableReqbodyProcessorErrorMsg.set("JSON parsing error: " \
                    + error, m_variableOffset);
            } else {
                m_variableReqbodyError.set("0", m_variableOffset);
                m_variableReqbodyProcessorError.set("0", m_variableOffset);
            }
        }
#else
        processorNotAvailable("JSON", true);
#endif
    } else if (m_requestBodyType == MultiPartRequestBody) {
        std::string error;
        int reqbodyNoFilesLength = 0;
        bool argumentsLimitExceeded = false;
        bool partHeadersLimitExceeded = false;
        if (a != NULL) {
            Multipart m(*a, this);
            if (m.init(&error) == true) {
                m.process(m_requestBody.str(), &error, m_variableOffset);
            }
            /* After multipart_complete(): it can still finish the last part
             * (a final boundary at the very end of the body), and that adds
             * to the no-files length too.
             */
            m.multipart_complete(&error);
            reqbodyNoFilesLength = m.m_reqbody_no_files_length;
            argumentsLimitExceeded = m.m_arguments_limit_exceeded;
            partHeadersLimitExceeded = m.m_part_headers_limit_exceeded;
        }
        if (error.empty() == false) {
            m_variableReqbodyError.set("1", m_variableOffset);
            m_variableReqbodyProcessorError.set("1", m_variableOffset);
            m_variableReqbodyErrorMsg.set("Multipart parsing error: " + error,
                m_variableOffset);
            m_variableReqbodyProcessorErrorMsg.set("Multipart parsing " \
                "error: " + error, m_variableOffset);
        } else if (((m_rules->m_requestBodyNoFilesLimit.m_set)
                   && (reqbodyNoFilesLength > m_rules->m_requestBodyNoFilesLimit.m_value))) {
            m_variableReqbodyError.set("1", 0);
            m_variableReqbodyErrorMsg.set("Request body excluding files is bigger than the maximum expected.", 0);
            m_variableInboundDataError.set("1", m_variableOffset);
            ms_dbg(5, "Request body excluding files is bigger than the maximum expected. Limit: " \
                + std::to_string(m_rules->m_requestBodyNoFilesLimit.m_value));
        } else if (partHeadersLimitExceeded) {
            /* No SecRequestBodyNoFilesLimit: the MULTIPART_PART_HEADERS
             * name copies went over kRequestBodyNoFilesDefaultLimit and
             * the remaining part header lines were not stored (see
             * Multipart::process_boundary()).
             */
            m_variableReqbodyError.set("1", 0);
            m_variableReqbodyErrorMsg.set("Request body excluding files is bigger than the maximum expected.", 0);
            m_variableInboundDataError.set("1", m_variableOffset);
            ms_dbg(5, "MULTIPART_PART_HEADERS part-name copies are bigger than the default SecRequestBodyNoFilesLimit. Limit: " \
                + std::to_string(kRequestBodyNoFilesDefaultLimit));
        } else if (argumentsLimitExceeded) {
            /*
             * Form fields over SecArgumentsLimit were left out of ARGS, so
             * the rules cannot inspect them: report it as a request body
             * error, with the message of v2 (msc_parsers.c add_argument()),
             * so that a REQBODY_ERROR rule rejects the request. An earlier
             * error keeps its message, as in v2.
             */
            const std::string msg("SecArgumentsLimit exceeded");
            ms_dbg(4, "Request body error: " + msg + " (" \
                + std::to_string(m_rules->m_argumentsLimit.m_value) \
                + "), multipart form fields were skipped");
            m_variableReqbodyError.set("1", m_variableOffset);
            m_variableReqbodyProcessorError.set("1", m_variableOffset);
            m_variableReqbodyErrorMsg.set(msg, m_variableOffset);
            m_variableReqbodyProcessorErrorMsg.set(msg, m_variableOffset);
        } else {
            m_variableReqbodyError.set("0", m_variableOffset);
            m_variableReqbodyProcessorError.set("0", m_variableOffset);
        }
    } else if (m_requestBodyType == WWWFormUrlEncoded) {
        m_variableOffset++;
        // large size might cause issues in the parsing itself; omit if exceeded
        if (!requestBodyNoFilesLimitExceeded) {
            extractArguments("POST", m_requestBody.str(), m_variableOffset);
	}
    } else if (m_requestBodyType != UnknownFormat) {
        /**
         * FIXME: double check to see if that is a valid scenario...
         *
         */
        std::string error;
        if (a != NULL && a->empty() == false) {
            error.assign(*a);
        }

        m_variableReqbodyError.set("1", m_variableOffset);
        m_variableReqbodyProcessorError.set("1", m_variableOffset);
        m_variableReqbodyErrorMsg.set("Unknown request body processor: " \
            + error, m_variableOffset);
        m_variableReqbodyProcessorErrorMsg.set("Unknown request body " \
            "processor: " + error, m_variableOffset);
    } else {
        m_variableReqbodyError.set("0", m_variableOffset);
        m_variableReqbodyProcessorError.set("0", m_variableOffset);
    }

    /**
     * FIXME: This variable should be calculated on demand, it is
     * computationally intensive.
     */
    setFullRequest(this);

    if (m_requestBody.tellp() > 0) {
        m_variableRequestBody.set(m_requestBody.str(), m_variableOffset);
        m_variableRequestBodyLength.set(std::to_string(
            m_requestBody.str().size()),
            m_variableOffset, m_requestBody.str().size());
    }

    this->m_rules->evaluate(modsecurity::RequestBodyPhase, this);
    return true;
}


/**
 * @name    appendRequestBody
 * @brief   Adds request body to be inspected.
 *
 * With this method it is possible to feed ModSecurity with data for
 * inspection regarding the request body. There are two possibilities here:
 *
 * 1 - Adds the buffer in a row;
 * 2 - Adds it in chunks;
 *
 * A third option should be developed which is share your application buffer.
 * In any case, remember that the utilization of this function may reduce your
 * server throughput, as this buffer creations is computationally expensive.
 *
 * @note While feeding ModSecurity remember to keep checking if there is an
 *       intervention, Sec Language has the capability to set the maximum
 *       inspection size which may be reached, and the decision on what to do
 *       in this case is upon the rules.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::requestBodyFromFile(const char *path) {
    if (getRuleEngineState() == RulesSet::DisabledRuleEngine
        || requestBodyAccess(m_rules->m_secRequestBodyAccess,
            m_requestBodyAccess) == false) {
        ms_dbg(4, "Not loading request body from file. Rule engine or " \
            "request body access is disabled.");
        return true;
    }

    std::ifstream request_body(path);
    std::string str;

    if (request_body.is_open() == false) {
        ms_dbg(3, "Failed to open request body at: " + std::string(path));
        return false;
    }

    request_body.seekg(0, std::ios::end);
    try {
        str.reserve(request_body.tellg());
    } catch (...) {
        ms_dbg(3, "Failed to allocate memory to load request body.");
        return false;
    }
    request_body.seekg(0, std::ios::beg);
    str.assign((std::istreambuf_iterator<char>(request_body)),
            std::istreambuf_iterator<char>());

    const char *buf = str.c_str();
    int len = request_body.tellg();

    ms_dbg(9, "Adding request body: " + std::to_string(len) + " bytes. " \
        "Limit set to: "
        + std::to_string(bodyLimit(this->m_rules->m_requestBodyLimit,
            kRequestBodyDefaultLimit)));

    return appendRequestBody(reinterpret_cast<const unsigned char*>(buf), len);
}

int Transaction::appendRequestBody(const unsigned char *buf, size_t len) {
    int current_size = this->m_requestBody.tellp();

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Not appending request body. Rule engine disabled.");
        return true;
    }

    if (requestBodyAccess(m_rules->m_secRequestBodyAccess,
        m_requestBodyAccess) == false) {
        ms_dbg(4, "Not appending request body. " \
            "Request body access is disabled.");
        return true;
    }

    const uint64_t limit = bodyLimit(this->m_rules->m_requestBodyLimit,
        kRequestBodyDefaultLimit);

    ms_dbg(9, "Appending request body: " + std::to_string(len) + " bytes. " \
        "Limit set to: " + std::to_string(limit));

    if (limit > 0 && limit < len + current_size) {
        m_variableInboundDataError.set("1", m_variableOffset);
        ms_dbg(5, "Request body is bigger than the maximum expected.");
        size_t spaceLeft = limit - current_size;
        this->m_requestBody.write(reinterpret_cast<const char*>(buf),
            spaceLeft);
        if (bodyLimitAction(this->m_rules->m_requestBodyLimitAction) ==
            RulesSet::BodyLimitAction::ProcessPartialBodyLimitAction) {
            ms_dbg(5, "Request body limit is marked to process partial");
            return false;
        }
        ms_dbg(5, "Request body limit is marked to reject the request");
        if (getRuleEngineState() == RulesSet::EnabledRuleEngine) {
            intervention::free(&m_it);
            m_it.log = strdup("Request body limit is marked to " \
                    "reject the request");
            m_it.status = 403;
            m_it.disruptive = true;
        } else {
            ms_dbg(5, "Not rejecting the request as the engine is " \
                "not Enabled");
        }
        return true;
    }

    this->m_requestBody.write(reinterpret_cast<const char*>(buf), len);

    return true;
}


/**
 * @name    processResponseHeaders
 * @brief   Perform the analysis on the response readers.
 *
 * This method perform the analysis on the response headers, notice however
 * that the headers should be added prior to the execution of this function.
 *
 * @note Remember to check for a possible intervention.
 *
 * @param code The returned http code.
 * @param proto Protocol used on the response.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processResponseHeaders(int code, const std::string& proto) {
    ms_dbg(4, "Starting phase RESPONSE_HEADERS. (SecRules 3)");

    this->m_httpCodeReturned = code;
    m_variableResponseStatus.set(std::to_string(code), m_variableOffset);
    m_variableResponseProtocol.set(proto, m_variableOffset);

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Rule engine disabled, returning...");
        return true;
    }

    this->m_rules->evaluate(modsecurity::ResponseHeadersPhase, this);
    return true;
}


/**
 * @name    addResponseHeader
 * @brief   Adds a response header
 *
 * With this method it is possible to feed ModSecurity with a response
 * header.
 *
 * @note This method expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param key     header name.
 * @param value   header value.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::addResponseHeader(const std::string& key,
    const std::string& value) {
    m_variableResponseHeadersNames.set(key, key, m_variableOffset);
    m_variableResponseHeaders.set(key, value, m_variableOffset);

    if (utils::string::tolower(key) == "content-type") {
        // Removes the charset=...
        // Content-Type: text/html; charset=UTF-8
        std::vector<std::string> val = utils::string::split(value, ';');
        if (val.size() > 0) {
            // The media type does not include the optional whitespace
            // (SP, HTAB) around it: "text/html ; charset=UTF-8" is
            // text/html, for SecResponseBodyMimeType as for the rules.
            const std::string &type = val[0];
            const size_t first = type.find_first_not_of(" \t");
            const size_t last = type.find_last_not_of(" \t");
            m_variableResponseContentType.set(
                (first == std::string::npos) ? std::string("")
                    : type.substr(first, last - first + 1), 0);
        }
    }
    return 1;
}


/**
 * @name    addResponseHeader
 * @brief   Adds a response header
 *
 * With this method it is possible to feed ModSecurity with a response
 * header.
 *
 * @note This method expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param key     header name.
 * @param value   header value.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::addResponseHeader(const unsigned char *key,
    const unsigned char *value) {
    return this->addResponseHeader(key,
        strlen(reinterpret_cast<const char *>(key)),
        value,
        strlen(reinterpret_cast<const char *>(value)));
}


/**
 * @name    msc_add_n_response_header
 * @brief   Adds a response header
 *
 * Do not expect a NULL terminated string, instead it expect the string and the
 * string size, for the value and key.
 *
 * @param key     header name.
 * @param key_n   header name size.
 * @param value   header value.
 * @param value_n header value size.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::addResponseHeader(const unsigned char *key, size_t key_n,
    const unsigned char *value, size_t value_n) {
    std::string keys;
    std::string values;

    keys.assign(reinterpret_cast<const char *>(key), key_n);
    values.assign(reinterpret_cast<const char *>(value), value_n);

    return this->addResponseHeader(keys, values);
}


/**
 * @name    processResponseBody
 * @brief   Perform the request body (if any)
 *
 * This method perform the analysis on the request body. It is optional to
 * call that method. If this API consumer already know that there isn't a
 * body for inspect it is recommended to skip this step.
 *
 * @note It is necessary to "append" the request body prior to the execution
 *       of this method.
 * @note Remember to check for a possible intervention.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processResponseBody() {
    ms_dbg(4, "Starting phase RESPONSE_BODY. (SecRules 4)");

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Rule engine disabled, returning...");
        return true;
    }

    bool inspectBody = true;

    if (m_rules->m_secResponseBodyAccess != RulesSetProperties::TrueConfigBoolean) {
        ms_dbg(4, "Response body is disabled, not inspecting it. " + std::to_string(m_rules->m_secResponseBodyAccess));
        inspectBody = false;
    }

    const std::set<std::string> &bi = \
        m_rules->m_responseBodyTypeToBeInspected.m_value;
    auto t = bi.find(utils::string::tolower(m_variableResponseContentType.m_value));
    if (inspectBody && t == bi.end()
        && m_rules->m_responseBodyTypeToBeInspected.m_set == true) {
        ms_dbg(5, "Response Content-Type is " \
            + m_variableResponseContentType.m_value \
            + ". It is not marked to be inspected.");
        std::string validContetTypes("");
        for (std::set<std::string>::iterator i = bi.begin();
             i != bi.end(); ++i) {
            validContetTypes.append(*i + " ");
        }
        ms_dbg(8, "Content-Type(s) marked to be inspected: " \
            + validContetTypes);
        inspectBody = false;
    }

    if (inspectBody) {
        if (m_variableOutboundDataError.m_value.empty() == true) {
            m_variableOutboundDataError.set("0", m_variableOffset);
        }
        m_variableResponseBody.set(m_responseBody.str(), m_variableOffset);
        m_variableResponseContentLength.set(std::to_string(
            m_responseBody.str().size()), m_variableOffset);
    } else {
        m_variableOutboundDataError.unset();
    }

    m_rules->evaluate(modsecurity::ResponseBodyPhase, this);
    return true;
}


/**
 * @name    appendResponseBody
 * @brief   Adds reponse body to be inspected.
 *
 * With this method it is possible to feed ModSecurity with data for
 * inspection regarding the response body. ModSecurity can also update the
 * contents of the response body, this is not quite ready yet on this version
 * of the API.
 *
 * @note If the content is updated, the client cannot receive the content
 *       length header filled, at least not with the old values. Otherwise
 *       unexpected behavior may happens.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed, process partial demanded.
 *
 */
int Transaction::appendResponseBody(const unsigned char *buf, size_t len) {
    int current_size = this->m_responseBody.tellp();

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Not appending response body. Rule engine disabled.");
        return true;
    }

    if (m_rules->m_secResponseBodyAccess != RulesSetProperties::TrueConfigBoolean) {
        ms_dbg(4, "Not appending response body. " \
            "Response body access is disabled.");
        return true;
    }

    const std::set<std::string> &bi = \
        this->m_rules->m_responseBodyTypeToBeInspected.m_value;
    auto t = bi.find(utils::string::tolower(m_variableResponseContentType.m_value));
    if (t == bi.end()
        && m_rules->m_responseBodyTypeToBeInspected.m_set == true) {
        ms_dbg(4, "Not appending response body. " \
            "Response Content-Type is " \
            + m_variableResponseContentType.m_value \
            + ". It is not marked to be inspected.");
        return true;
    }

    const uint64_t limit = bodyLimit(this->m_rules->m_responseBodyLimit,
        kResponseBodyDefaultLimit);

    ms_dbg(9, "Appending response body: " + std::to_string(len + current_size)
        + " bytes. Limit set to: " + std::to_string(limit));

    if (limit > 0 && limit < len + current_size) {
        m_variableOutboundDataError.set("1", m_variableOffset);
        ms_dbg(5, "Response body is bigger than the maximum expected.");
        size_t spaceLeft = limit - current_size;
        this->m_responseBody.write(reinterpret_cast<const char*>(buf),
            spaceLeft);
        if (bodyLimitAction(this->m_rules->m_responseBodyLimitAction) ==
            RulesSet::BodyLimitAction::ProcessPartialBodyLimitAction) {
            ms_dbg(5, "Response body limit is marked to process partial");
            return false;
        }
        ms_dbg(5, "Response body limit is marked to reject the request");
        if (getRuleEngineState() == RulesSet::EnabledRuleEngine) {
            intervention::free(&m_it);
            m_it.log = strdup("Response body limit is marked to reject " \
                "the request");
            m_it.status = 403;
            m_it.disruptive = true;
        } else {
            ms_dbg(5, "Not rejecting the request as the engine is " \
                "not Enabled");
        }
        return true;
    }

    this->m_responseBody.write(reinterpret_cast<const char*>(buf), len);

    return true;
}


/**
 * @name    getResponseBody
 * @brief   Retrieve a buffer with the updated response body.
 *
 * This method is needed to be called whenever ModSecurity update the
 * contents of the response body, otherwise there is no need to call this
 * method.
 *
 * WARN: This is a skeleton that it is not in use yet.
 *
 * @return It returns a buffer (const char *)
 *
 */
const char *Transaction::getResponseBody() const {
    return strdup(this->m_responseBody.str().c_str());
}


/**
 * @name    getResponseBodyLength
 * @brief   Retrieve the length of the response body.
 *
 * This method returns the size of the response body buffer.
 *
 *
 * @return Size of the update response body.
 *
 */
size_t Transaction::getResponseBodyLength() {
    size_t size = 0;
    m_responseBody.seekp(0, std::ios::end);
    size = m_responseBody.tellp();

    return size;
}

/**
 * @name    getRequestBodyLength
 * @brief   Retrieve the length of the request body.
 *
 * This method returns the size of the request body buffer, notice
 * however, that most likely there isn't an update. Thus, this method will
 * return 0.
 *
 *
 * @return Size of the request body.
 *
 */
size_t Transaction::getRequestBodyLength() {
    size_t size = 0;

    m_requestBody.seekp(0, std::ios::end);
    size = m_requestBody.tellp();

    return size;
}


/**
 * @name    processLogging
 * @brief   Logging all information relative to this transaction.
 *
 * At this point there is not need to hold the connection, the response can be
 * delivered prior to the execution of this method.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::processLogging() {
    ms_dbg(4, "Starting phase LOGGING. (SecRules 5)");

    if (getRuleEngineState() == RulesSet::DisabledRuleEngine) {
        ms_dbg(4, "Rule engine disabled, returning...");
        return true;
    }

    this->m_rules->evaluate(modsecurity::LoggingPhase, this);

    /* If relevant, save this transaction information at the audit_logs */
    if (m_rules->m_auditLog != NULL) {
        int parts = this->m_rules->m_auditLog->getParts();
        ms_dbg(8, "Checking if this request is suitable to be " \
            "saved as an audit log.");

        if (!this->m_auditLogModifier.empty()) {
            ms_dbg(4, "There was an audit log modifier for this transaction.");
            std::list<std::pair<int, std::string>>::iterator it;
            ms_dbg(7, "AuditLog parts before modification(s): " +
                std::to_string(parts) + ".");
            for (it = m_auditLogModifier.begin();
                it != m_auditLogModifier.end(); ++it) {
                std::pair <int, std::string> p = *it;
                if (p.first == 0) {  // Add
                    parts = this->m_rules->m_auditLog->addParts(parts,
                        p.second);
                } else {  // Remove
                    parts = this->m_rules->m_auditLog->removeParts(parts,
                        p.second);
                }
            }
        }
        ms_dbg(8, "Checking if this request is relevant to be " \
            "part of the audit logs.");
        bool saved = this->m_rules->m_auditLog->saveIfRelevant(this, parts);
        if (saved) {
            ms_dbg(8, "Request was relevant to be saved. Parts: " +
                std::to_string(parts));
        }
    }

    return true;
}


/**
 * @name    intervention
 * @brief   Check if ModSecurity has anything to ask to the server.
 *
 * Intervention can generate a log event and/or perform a disruptive action.
 *
 * If the return value is true, all fields in the ModSecurityIntervention
 * parameter have been initialized and are safe to access.
 * If the return value is false, no changes to the ModSecurityIntervention
 * parameter have been made.
 *
 * @param it Pointer to ModSecurityIntervention structure
 * @retval true  A intervention should be made.
 * @retval false Nothing to be done.
 *
 */
bool Transaction::intervention(ModSecurityIntervention *it) {
    const auto disruptive = m_it.disruptive;
    if (m_it.disruptive) {
        m_isInterrupted = true;
        if (m_it.url) {
            it->url = strdup(m_it.url);
        } else {
            it->url = NULL;
        }
        it->disruptive = m_it.disruptive;
        it->status = m_it.status;

        if (m_it.log != NULL) {
            std::string log(m_it.log);
            utils::string::replaceAll(log, "%d",
                std::to_string(it->status));
            it->log = strdup(log.c_str());
        } else {
            it->log = NULL;
        }
        intervention::reset(&m_it);
    }

    return disruptive;
}


std::string Transaction::toOldAuditLogFormatIndex(const std::string &filename,
    double size, const std::string &md5) {
    std::stringstream ss;

    struct tm timeinfo;
    localtime_r(&this->m_timeStamp, &timeinfo);

    char tstr[std::size("[dd/Mmm/yyyy:hh:mm:ss shhmm]")];
    strftime(tstr, std::size(tstr), "[%d/%b/%Y:%H:%M:%S %z]", &timeinfo);

    ss << utils::string::dash_if_empty(
       m_variableRequestHeaders.resolveFirst("Host").get())
        << " ";
    ss << utils::string::dash_if_empty(&this->m_clientIpAddress) << " ";
    /** TODO: Check variable */
    variables::RemoteUser *r = new variables::RemoteUser("REMOTE_USER");
    std::vector<const VariableValue *> l;
    r->evaluate(this, NULL, &l);
    for (auto &a : l) {
        delete a;
    }
    delete r;

    ss << utils::string::dash_if_empty(
        &m_variableRemoteUser);
    ss << " ";
    /** TODO: Check variable */
    //ss << utils::string::dash_if_empty(
    //    this->m_collections.resolveFirst("LOCAL_USER").get());
    //ss << " ";
    ss << tstr << " ";

    ss << "\"";
    ss << utils::string::dash_if_empty(m_variableRequestMethod.evaluate());
    ss << " ";
    ss << this->m_uri.c_str() << " ";
    ss << "HTTP/" << m_httpVersion.c_str();
    ss << "\" ";

    ss << this->m_httpCodeReturned << " ";
    ss << this->m_responseBody.tellp() << " ";
    /** TODO: Check variable */
    ss << utils::string::dash_if_empty(
        m_variableRequestHeaders.resolveFirst("REFERER").get()) << " ";
    ss << "\"";
    ss << utils::string::dash_if_empty(
        m_variableRequestHeaders.resolveFirst("User-Agent").get());
    ss << "\" ";
    ss << m_id << " ";
    /** TODO: Check variable */
    ss << utils::string::dash_if_empty(
        m_variableRequestHeaders.resolveFirst("REFERER").get()) << " ";

    ss << filename << " ";
    ss << "0" << " ";
    ss << std::to_string(size) << " ";
    ss << "md5:" << md5 << std::endl;

    return ss.str();
}


std::string Transaction::toOldAuditLogFormat(int parts,
    const std::string &trailer, const std::string &prefix) {
    std::stringstream audit_log;

    struct tm timeinfo;
    localtime_r(&this->m_timeStamp, &timeinfo);

    char tstr[std::size("[dd/Mmm/yyyy:hh:mm:ss shhmm]")];
    strftime(tstr, std::size(tstr), "[%d/%b/%Y:%H:%M:%S %z]", &timeinfo);

    audit_log << prefix << "--" << trailer << "-" << "A--" << std::endl;
    audit_log << prefix;
    audit_log << tstr;
    audit_log << " " << m_id;
    audit_log << " " << this->m_clientIpAddress;
    audit_log << " " << this->m_clientPort;
    audit_log << " " << m_serverIpAddress;
    audit_log << " " << this->m_serverPort;
    audit_log << std::endl;

    if (parts & audit_log::AuditLog::BAuditLogPart) {
        std::vector<const VariableValue *> l;
        audit_log << prefix << "--" << trailer << "-" << "B--" << std::endl;
        audit_log << prefix;
        audit_log << utils::string::dash_if_empty(
            m_variableRequestMethod.evaluate());
        audit_log << " " << this->m_uri.c_str() << " " << "HTTP/";
        audit_log << this->m_httpVersion.c_str() << std::endl;

        m_variableRequestHeaders.resolve(&l);
        for (auto &h : l) {
            size_t pos = strlen("REQUEST_HEADERS:");
            audit_log << prefix;
            audit_log << h->getKeyWithCollection().c_str() + pos << ": ";
            audit_log << h->getValue().c_str() << std::endl;
            delete h;
        }
        audit_log << prefix << std::endl;
    }
    if (parts & audit_log::AuditLog::CAuditLogPart
        &&  m_requestBody.tellp() > 0) {
        std::string body =  m_requestBody.str();
        audit_log << prefix << "--" << trailer << "-" << "C--" << std::endl;
        if (body.size() > 0) {
            audit_log << prefix << body << std::endl;
        }
        audit_log << prefix << std::endl;
    }
    if (parts & audit_log::AuditLog::DAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "D--" << std::endl;
        audit_log << prefix << std::endl;
        /** TODO: write audit_log D part. */
    }
    if (parts & audit_log::AuditLog::EAuditLogPart
        && m_responseBody.tellp() > 0) {
        std::string body = utils::string::toHexIfNeeded(m_responseBody.str());
        audit_log << prefix << "--" << trailer << "-" << "E--" << std::endl;
        if (body.size() > 0) {
            audit_log << prefix << body << std::endl;
        }
        audit_log << prefix << std::endl;
    }
    if (parts & audit_log::AuditLog::FAuditLogPart) {
        std::vector<const VariableValue *> l;

        audit_log << prefix << "--" << trailer << "-" << "F--" << std::endl;
        audit_log << prefix << "HTTP/" << m_httpVersion.c_str()  << " ";
        audit_log << this->m_httpCodeReturned << std::endl;
        m_variableResponseHeaders.resolve(&l);
        for (auto &h : l) {
            audit_log << prefix;
            audit_log << h->getKey().c_str() << ": ";
            audit_log << h->getValue().c_str() << std::endl;
            delete h;
        }
    }
    audit_log << prefix << std::endl;

    if (parts & audit_log::AuditLog::GAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "G--" << std::endl;
        audit_log << std::endl;
        /** TODO: write audit_log G part. */
    }
    if (parts & audit_log::AuditLog::HAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "H--" << std::endl;
        for (const auto &a : m_rulesMessages) {
            audit_log << prefix << a.log(0, m_httpCodeReturned) << std::endl;
        }
        audit_log << prefix << std::endl;
        /** TODO: write audit_log H part. */
    }
    if (parts & audit_log::AuditLog::IAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "I--" << std::endl;
        audit_log << prefix << std::endl;
        /** TODO: write audit_log I part. */
    }
    if (parts & audit_log::AuditLog::JAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "J--" << std::endl;
        audit_log << prefix << std::endl;
        /** TODO: write audit_log J part. */
    }
    if (parts & audit_log::AuditLog::KAuditLogPart) {
        audit_log << prefix << "--" << trailer << "-" << "K--" << std::endl;
        audit_log << prefix << std::endl;
        /** TODO: write audit_log K part. */
    }
    audit_log << prefix << "--" << trailer << "-" << "Z--" << std::endl << std::endl;

    return audit_log.str();
}


std::string Transaction::toJSON(int parts) {
#ifdef WITH_YAJL
    const unsigned char *buf;
    size_t len;
    yajl_gen g;
    std::string log;
    std::string ts = utils::string::ascTime(&m_timeStamp);
    std::string uniqueId = UniqueId::uniqueId();

    g = yajl_gen_alloc(NULL);
    if (g == NULL) {
      return "";
    }
    yajl_gen_config(g, yajl_gen_beautify, 0);

    /* main */
    yajl_gen_map_open(g);

    /* trasaction */
    yajl_gen_string(g, reinterpret_cast<const unsigned char*>("transaction"),
        strlen("transaction"));

    yajl_gen_map_open(g);
    /* Part: A (header mandatory) */
    LOGFY_ADD("client_ip", m_clientIpAddress);
    LOGFY_ADD("time_stamp", ts);
    LOGFY_ADD("server_id", uniqueId);
    LOGFY_ADD_NUM("client_port", m_clientPort);
    LOGFY_ADD("host_ip", m_serverIpAddress);
    LOGFY_ADD_NUM("host_port", m_serverPort);
    LOGFY_ADD("unique_id", m_id);

    yajl_gen_string(g, reinterpret_cast<const unsigned char*>("is_interrupted"),
        strlen("is_interrupted"));
    yajl_gen_bool(g, m_isInterrupted);

    /* request */
    yajl_gen_string(g, reinterpret_cast<const unsigned char*>("request"),
        strlen("request"));
    yajl_gen_map_open(g);

    LOGFY_ADD("method",
        utils::string::dash_if_empty(
            m_variableRequestMethod.evaluate()));

    LOGFY_ADD("http_version", m_httpVersion);
    LOGFY_ADD("hostname", m_requestHostName);
    LOGFY_ADD("uri", this->m_uri);

    if (parts & audit_log::AuditLog::CAuditLogPart) {
        // FIXME: check for the binary content size.
        LOGFY_ADD("body", utils::string::toHexIfNeeded(this->m_requestBody.str()));
    }

    /* request headers */
    if (parts & audit_log::AuditLog::BAuditLogPart) {
        std::vector<const VariableValue *> l;
        yajl_gen_string(g, reinterpret_cast<const unsigned char*>("headers"),
            strlen("headers"));
        yajl_gen_map_open(g);

        m_variableRequestHeaders.resolve(&l);
        for (auto &h : l) {
            LOGFY_ADD(utils::string::toHexIfNeeded(h->getKey().c_str()).c_str(), utils::string::toHexIfNeeded(h->getValue()));
            delete h;
        }

        /* end: request headers */
        yajl_gen_map_close(g);
    }

    /* end: request */
    yajl_gen_map_close(g);

    /* response */
    yajl_gen_string(g, reinterpret_cast<const unsigned char*>("response"),
        strlen("response"));
    yajl_gen_map_open(g);

    if (parts & audit_log::AuditLog::EAuditLogPart) {
        LOGFY_ADD("body", this->m_responseBody.str());
    }
    LOGFY_ADD_NUM("http_code", m_httpCodeReturned);

    /* response headers */
    if (parts & audit_log::AuditLog::FAuditLogPart) {
        std::vector<const VariableValue *> l;
        yajl_gen_string(g, reinterpret_cast<const unsigned char*>("headers"),
            strlen("headers"));
        yajl_gen_map_open(g);

        m_variableResponseHeaders.resolve(&l);
        for (auto &h : l) {
            LOGFY_ADD(h->getKey().c_str(), h->getValue());
            delete h;
        }

        /* end: response headers */
        yajl_gen_map_close(g);
    }
    /* end: response */
    yajl_gen_map_close(g);

    /* producer */
    if (parts & audit_log::AuditLog::HAuditLogPart) {
        yajl_gen_string(g, reinterpret_cast<const unsigned char*>("producer"),
            strlen("producer"));
        yajl_gen_map_open(g);

        /* producer > libmodsecurity */
        LOGFY_ADD("modsecurity", m_ms->whoAmI());

        /* producer > connector */
        LOGFY_ADD("connector", m_ms->getConnectorInformation());

        /* producer > engine state */
        LOGFY_ADD("secrules_engine",
            RulesSet::ruleEngineStateString(
            (RulesSetProperties::RuleEngine) getRuleEngineState()));

        /* producer > components */
        yajl_gen_string(g,
            reinterpret_cast<const unsigned char*>("components"),
            strlen("components"));

        yajl_gen_array_open(g);
        for (const auto &a : m_rules->m_components) {
            yajl_gen_string(g,
                reinterpret_cast<const unsigned char*>
                    (a.data()), a.length());
        }
        yajl_gen_array_close(g);

        /* end: producer */
        yajl_gen_map_close(g);

        /* messages */
        yajl_gen_string(g,
            reinterpret_cast<const unsigned char*>("messages"),
            strlen("messages"));
        yajl_gen_array_open(g);
        for (auto a : m_rulesMessages) {
            yajl_gen_map_open(g);
            LOGFY_ADD("message", a.m_message);
            yajl_gen_string(g,
                reinterpret_cast<const unsigned char*>("details"),
                strlen("details"));
            yajl_gen_map_open(g);
            LOGFY_ADD("match", a.m_match);
            LOGFY_ADD("reference", a.m_reference);
            LOGFY_ADD("ruleId", std::to_string(a.m_rule.m_ruleId));
            LOGFY_ADD("file", a.m_rule.getFileName());
            LOGFY_ADD("lineNumber", std::to_string(a.m_rule.getLineNumber()));
            LOGFY_ADD("data", utils::string::toHexIfNeeded(a.m_data));
            LOGFY_ADD("severity", std::to_string(a.m_severity));
            LOGFY_ADD("ver", a.m_rule.m_ver);
            LOGFY_ADD("rev", a.m_rule.m_rev);

            yajl_gen_string(g,
                reinterpret_cast<const unsigned char*>("tags"),
                strlen("tags"));
            yajl_gen_array_open(g);
            for (auto b : a.m_tags) {
                yajl_gen_string(g,
                    reinterpret_cast<const unsigned char*>(b.data()),
                    b.length());
            }
            yajl_gen_array_close(g);

            LOGFY_ADD("maturity", std::to_string(a.m_rule.m_maturity));
            LOGFY_ADD("accuracy", std::to_string(a.m_rule.m_accuracy));
            yajl_gen_map_close(g);
            yajl_gen_map_close(g);
        }
        yajl_gen_array_close(g);
        /* end: messages */
    }

    /* end: transaction */
    yajl_gen_map_close(g);

    /* end: main */
    yajl_gen_map_close(g);

    yajl_gen_get_buf(g, &buf, &len);

    log.assign(reinterpret_cast<const char*>(buf), len);
    log.append("\n");

    yajl_gen_free(g);

    return log;
#else
    return std::string("{\"error\":\"ModSecurity was " \
        "not compiled with JSON support.\"}");
#endif
}


void Transaction::serverLog(const RuleMessage &rm) {
    m_ms->serverLog(m_logCbData, rm);
}


int Transaction::getRuleEngineState() const {
    if (m_secRuleEngine == RulesSetProperties::PropertyNotSetRuleEngine) {
        return m_rules->m_secRuleEngine;
    }

    return m_secRuleEngine;
}


/**
 * @name    updateStatusCode
 * @brief   Updates response status code.
 *
 * Called after processResponseHeaders to inform a new response code.
 * Not mandatory.
 *
 *
 * @param status The returned http code.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::updateStatusCode(int code) {
    this->m_httpCodeReturned = code;
    m_variableResponseStatus.set(std::to_string(code), m_variableOffset);

    return true;
}


/**
 * @name    msc_new_transaction
 * @brief   Create a new transaction for a given configuration and ModSecurity core.
 *
 * The transaction is the unit that will be used the inspect every request. It holds
 * all the information for a given request.
 *
 * @note Remember to cleanup the transaction when the transaction is complete.
 *
 * @param ms ModSecurity core pointer.
 * @param rules Rules pointer.
 *
 * @return Pointer to Transaction structure
 * @retval >0   Transaction structure was initialized correctly
 * @retval NULL Transaction cannot be initialized, either by problems with the rules,
 *              problems with the ModSecurity core or missing memory to
 *              allocate the resources needed by the transaction.
 *
 */
extern "C" Transaction *msc_new_transaction(ModSecurity *ms,
    RulesSet *rules, void *logCbData) {
    return new Transaction(ms, rules, logCbData);
}
extern "C" Transaction *msc_new_transaction_with_id(ModSecurity *ms,
    RulesSet *rules, const char *id, void *logCbData) {
    return new Transaction(ms, rules, id, logCbData);
}

/**
 * @name    msc_process_connection
 * @brief   Perform the analysis on the connection.
 *
 * This function should be called at very beginning of a request process, it is
 * expected to be executed prior to the virtual host resolution, when the
 * connection arrives on the server.
 *
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 * @param client Client's IP address in text format.
 * @param cPort Client's port
 * @param server Server's IP address in text format.
 * @param sPort Server's port
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_connection(Transaction *transaction,
    const char *client, int cPort, const char *server, int sPort) {
    return transaction->processConnection(client, cPort, server, sPort);
}


/**
 * @name    msc_process_uri
 * @brief   Perform the analysis on the URI and all the query string variables.
 *
 * This function should be called at very beginning of a request process, it is
 * expected to be executed prior to the virtual host resolution, when the
 * connection arrives on the server.
 *
 * @note There is no direct connection between this function and any phase of
 *       the SecLanguage's phases. It is something that may occur between the
 *       SecLanguage phase 1 and 2.
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 * @param uri   Uri.
 * @param protocol   Protocol (GET, POST, PUT).
 * @param http_version   Http version (1.0, 1.2, 2.0).
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_uri(Transaction *transaction, const char *uri,
    const char *protocol, const char *http_version) {
    return transaction->processURI(uri, protocol, http_version);
}


/**
 * @name    msc_process_request_headers
 * @brief   Perform the analysis on the request readers.
 *
 * This function perform the analysis on the request headers, notice however
 * that the headers should be added prior to the execution of this function.
 *
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_request_headers(Transaction *transaction) {
    return transaction->processRequestHeaders();
}


/**
 * @name    msc_process_request_body
 * @brief   Perform the analysis on the request body (if any)
 *
 * This function perform the analysis on the request body. It is optional to
 * call that function. If this API consumer already know that there isn't a
 * body for inspect it is recommended to skip this step.
 *
 * @note It is necessary to "append" the request body prior to the execution
 *       of this function.
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_request_body(Transaction *transaction) {
    return transaction->processRequestBody();
}


/**
 * @name    msc_append_request_body
 * @brief   Adds request body to be inspected.
 *
 * With this function it is possible to feed ModSecurity with data for
 * inspection regarding the request body. There are two possibilities here:
 *
 * 1 - Adds the buffer in a row;
 * 2 - Adds it in chunks;
 *
 * A third option should be developed which is share your application buffer.
 * In any case, remember that the utilization of this function may reduce your
 * server throughput, as this buffer creations is computationally expensive.
 *
 * @note While feeding ModSecurity remember to keep checking if there is an
 *       intervention, Sec Language has the capability to set the maximum
 *       inspection size which may be reached, and the decision on what to do
 *       in this case is upon the rules.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_append_request_body(Transaction *transaction,
    const unsigned char *buf, size_t len) {
    return transaction->appendRequestBody(buf, len);
}


extern "C" int msc_request_body_from_file(Transaction *transaction,
    const char *path) {
    return transaction->requestBodyFromFile(path);
}


/**
 * @name    msc_process_response_headers
 * @brief   Perform the analysis on the response headers.
 *
 * This function perform the analysis on the response headers, notice however
 * that the headers should be added prior to the execution of this function.
 *
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_response_headers(Transaction *transaction,
    int code, const char* protocol) {
    return transaction->processResponseHeaders(code, protocol);
}


/**
 * @name    msc_process_response_body
 * @brief   Perform the analysis on the response body (if any)
 *
 * This function perform the analysis on the response body. It is optional to
 * call that function. If this API consumer already know that there isn't a
 * body for inspect it is recommended to skip this step.
 *
 * @note It is necessary to "append" the response body prior to the execution
 *       of this function.
 * @note Remember to check for a possible intervention.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_response_body(Transaction *transaction) {
    return transaction->processResponseBody();
}


/**
 * @name    msc_append_response_body
 * @brief   Adds reponse body to be inspected.
 *
 * With this function it is possible to feed ModSecurity with data for
 * inspection regarding the response body. ModSecurity can also update the
 * contents of the response body, this is not quite ready yet on this version
 * of the API.
 *
 * @note If the content is updated, the client cannot receive the content
 *       length header filled, at least not with the old values. Otherwise
 *       unexpected behavior may happens.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_append_response_body(Transaction *transaction,
    const unsigned char *buf, size_t len) {
    return transaction->appendResponseBody(buf, len);
}


/**
 * @name    msc_add_request_header
 * @brief   Adds a request header
 *
 * With this function it is possible to feed ModSecurity with a request header.
 *
 * @note This function expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param transaction ModSecurity transaction.
 * @param key   header name.
 * @param value header value.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_add_request_header(Transaction *transaction,
    const unsigned char *key,
    const unsigned char *value) {
    return transaction->addRequestHeader(key, value);
}


/**
 * @name    msc_add_n_request_header
 * @brief   Adds a request header
 *
 * Same as msc_add_request_header, do not expect a NULL terminated string,
 * instead it expect the string and the string size, for the value and key.
 *
 * @param transaction   ModSecurity transaction.
 * @param key     header name.
 * @param key_len header name size.
 * @param value   header value.
 * @param val_len header value size.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_add_n_request_header(Transaction *transaction,
    const unsigned char *key,
    size_t key_len, const unsigned char *value, size_t value_len) {
    return transaction->addRequestHeader(key, key_len, value, value_len);
}


/**
 * @name    msc_add_response_header
 * @brief   Adds a response header
 *
 * With this function it is possible to feed ModSecurity with a response
 * header.
 *
 * @note This function expects a NULL terminated string, for both: key and
 *       value.
 *
 * @param transaction   ModSecurity transaction.
 * @param key     header name.
 * @param value   header value.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_add_response_header(Transaction *transaction,
    const unsigned char *key,
    const unsigned char *value) {
    return transaction->addResponseHeader(key, value);
}


/**
 * @name    msc_add_n_response_header
 * @brief   Adds a response header
 *
 * Same as msc_add_response_header, do not expect a NULL terminated string,
 * instead it expect the string and the string size, for the value and key.
 *
 * @param transaction   ModSecurity transaction.
 * @param key     header name.
 * @param key_len header name size.
 * @param value   header value.
 * @param val_len header value size.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_add_n_response_header(Transaction *transaction,
    const unsigned char *key, size_t key_len, const unsigned char *value,
    size_t value_len) {
    return transaction->addResponseHeader(key, key_len, value, value_len);
}


/**
 * @name    msc_transaction_cleanup
 * @brief   Removes all the resources allocated by a given Transaction.
 *
 * It is mandatory to call this function after every request being finished,
 * otherwise it may end up in a huge memory leak.
 *
 * @param transaction ModSecurity transaction.
 *
 */
extern "C" void msc_transaction_cleanup(Transaction *transaction) {
    delete transaction;
}


/**
 * @name    msc_intervention
 * @brief   Check if ModSecurity has anything to ask to the server.
 *
 * Intervention can generate a log event and/or perform a disruptive action.
 *
 * If the return value is not zero, all fields in the ModSecurityIntervention
 * parameter have been initialized and are safe to access.
 * If the return value is zero, no changes to the ModSecurityIntervention
 * parameter have been made.
 *
 * @param transaction ModSecurity transaction.
 * @param it Pointer to ModSecurityIntervention structure
 * @returns If an intervention should be made
 * @retval >0 A intervention should be made.
 * @retval 0  Nothing to be done.
 *
 */
extern "C" int msc_intervention(Transaction *transaction,
    ModSecurityIntervention *it) {
    return transaction->intervention(it);
}


/**
 * @name    msc_intervention_cleanup
 * @brief   Removes all the resources allocated by a given Intervention.
 *
 * This is a helper function to free any allocated buffers owned by the
 * intervention.
 *
 * @param it ModSecurity intervention.
 *
 */
extern "C" void msc_intervention_cleanup(ModSecurityIntervention *it) {
    intervention::free(it);
    intervention::clean(it);
}


/**
 * @name    msc_get_response_body
 * @brief   Retrieve a buffer with the updated response body.
 *
 * This function is needed to be called whenever ModSecurity update the
 * contents of the response body, otherwise there is no need to call this
 * function.
 *
 * @param transaction ModSecurity transaction.
 *
 * @return It returns a buffer (const char *)
 * @retval >0   body was update and available.
 * @retval NULL Nothing was updated.
 *
 */
extern "C" const char *msc_get_response_body(const Transaction *transaction) {
    return transaction->getResponseBody();
}


/**
 * @name    msc_get_response_body_length
 * @brief   Retrieve the length of the response body.
 *
 * This function returns the size of the response body buffer.
 *
 * @param transaction ModSecurity transaction.
 *
 * @return Size of the response body.
 *
 */
extern "C" size_t msc_get_response_body_length(Transaction *transaction) {
    return transaction->getResponseBodyLength();
}

/**
 * @name    msc_get_request_body_length
 * @brief   Retrieve the length of the request body.
 *
 * This function returns the size of the request body buffer.
 *
 * @param transaction ModSecurity transaction.
 *
 * @return Size of the request body.
 *
 */
extern "C" size_t msc_get_request_body_length(Transaction *transaction) {
    return transaction->getRequestBodyLength();
}

/**
 * @name    msc_process_logging
 * @brief   Logging all information relative to this transaction.
 *
 * At this point there is not need to hold the connection, the response can be
 * delivered prior to the execution of this function.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_process_logging(Transaction *transaction) {
    return transaction->processLogging();
}


/**
 * @name    msc_update_status_code
 * @brief   Updates response status code.
 *
 * Called after msc_process_response_headers to inform a new response code.
 * Not mandatory.
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_update_status_code(Transaction *transaction, int status) {
    return transaction->updateStatusCode(status);
}


/**
 * @name    setRequestHostName
 * @brief   Set request's host name
 *
 * With this method it is possible to set the request's hostname.
 *
 * @note This function expects a NULL terminated string.
 *
 * @param hostname hostname.
 *
 * @returns If the operation was successful or not.
 * @retval true Operation was successful.
 * @retval false Operation failed.
 *
 */
int Transaction::setRequestHostName(const std::string& hostname) {

    if (hostname != "") {
        m_requestHostName = hostname;
    }

    return true;
}


/**
 * @name    msc_set_request_hostname
 * @brief   Set request's host name
 *
 * With this method it is possible to set request's hostname.
 *
 * @note This function expects a NULL terminated string.
 *
 * @param transaction ModSecurity transaction.
 * @param hostname hostname.
 *
 * @returns If the operation was successful or not.
 * @retval 1 Operation was successful.
 * @retval 0 Operation failed.
 *
 */
extern "C" int msc_set_request_hostname(Transaction *transaction,
    const unsigned char *hostname) {
    return transaction->setRequestHostName(reinterpret_cast<const char *>(hostname));
}


/**
 * @name    msc_get_rules_messages_size
 * @brief   Retrieve the number of RuleMessage records on a transaction.
 *
 * Returns the size of Transaction::m_rulesMessages: the number of
 * RuleMessage records that were selected to be logged on the
 * transaction. This is not necessarily the total number of rules that
 * matched!
 *
 * @param transaction ModSecurity transaction.
 *
 * @returns The number of RuleMessage records on the transaction.
 *
 */
extern "C" size_t msc_get_rules_messages_size(const Transaction *transaction) {
    return transaction->m_rulesMessages.size();
}


/**
 * @name    msc_get_rules_messages_rule_ids
 * @brief   Copy the rule ids from Transaction::m_rulesMessages into a buffer.
 *
 * Copies the rule id of each RuleMessage into the caller-provided buffer.
 * Only rule messages that were selected to be logged are included.
 *
 * The caller is expected to size the buffer using
 * msc_get_rules_messages_size. If @p ids_len is smaller than the number
 * of available records, only the first @p ids_len ids are written and
 * the remaining records are skipped.
 *
 * @param transaction ModSecurity transaction.
 * @param ids         Caller-provided buffer to receive the rule ids.
 *                    May be NULL only if @p ids_len is 0.
 * @param ids_len     Capacity of @p ids, in number of int64_t slots.
 *
 * @returns The number of rule ids written into @p ids.
 *
 */
extern "C" size_t msc_get_rules_messages_rule_ids(const Transaction *transaction,
    int64_t *ids, size_t ids_len) {
    if (ids == nullptr || ids_len == 0) {
        return 0;
    }
    size_t written = 0;
    for (const auto &msg : transaction->m_rulesMessages) {
        if (written >= ids_len) {
            break;
        }
        ids[written++] = msg.m_rule.m_ruleId;
    }
    return written;
}

extern "C" int msc_get_transaction_variable(Transaction *transaction, const char *var_name, char *buf, size_t *buf_len) {
    modsecurity::collection::Collection *c = NULL;
    std::string cn;
    const char *p = NULL;

    if (transaction == NULL || var_name == NULL || buf_len == NULL) {
        return -1;
    }

    p = strchr(var_name, ':');

    if (p == NULL) {
        return -1;
    }

    cn = std::string(var_name, p - var_name);
    transform(cn.begin(), cn.end(), cn.begin(), ::tolower);

    if (cn.compare("global") == 0) {
        c = transaction->m_collections.m_global_collection;
    } else if (cn.compare("ip") == 0) {
        c = transaction->m_collections.m_ip_collection;
    } else if (cn.compare("session") == 0) {
        c = transaction->m_collections.m_session_collection;
    } else if (cn.compare("user") == 0) {
        c = transaction->m_collections.m_user_collection;
    } else if (cn.compare("resource") == 0) {
        c = transaction->m_collections.m_resource_collection;
    } else if (cn.compare("tx") == 0) {
        c = transaction->m_collections.m_tx_collection;
    }

    if (c == NULL) {
        return 0;
    }

    ++p;
    cn = std::string(p);
    transform(cn.begin(), cn.end(), cn.begin(), ::tolower);

    auto value = c->resolveFirst(cn);

    if (value == nullptr) {
        return 0;
    }

    const size_t value_len = value->size();

    if (buf == NULL) {
        *buf_len = value_len;
        return 1;
    }

    if (*buf_len < value_len) {
        *buf_len = value_len;
        return -2;
    }

    memcpy(buf, value->data(), value_len);
    *buf_len = value_len;

    return 1;
}

}  // namespace modsecurity

