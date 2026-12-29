/*
 * ModSecurity, http://www.modsecurity.org/
 * Copyright (c) 2015 - 2021 Trustwave Holdings, Inc. (http://www.trustwave.com/)
 *
 * You may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * If any of the files related to licensing are missing or if you have any
 * other questions related to licensing please contact Trustwave Holdings, Inc.
 * directly using the email security@modsecurity.org.
 *
 */

/*
 * Configuration loaded in pieces (msc_rules_add() more than once into one
 * set) and contexts merged with msc_rules_merge(), as connectors such as
 * ModSecurity-nginx do. A later piece replaces what an earlier one set; a
 * merged inner context keeps what it set itself, SecDefaultAction included,
 * except that an inner pass default does not replace an outer one that blocks.
 *
 * The program prints ":test-result: PASS|FAIL <name>" lines for
 * test/test-suite.sh and exits with 1 if a case failed.
 */

#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "modsecurity/modsecurity.h"
#include "modsecurity/rules_set.h"
#include "modsecurity/transaction.h"
#include "modsecurity/intervention.h"

using namespace modsecurity;  // NOLINT(build/namespaces): the C API

namespace {

int failures = 0;

// cppcheck-suppress constParameterCallback
void quiet_log(void *data, const void *message) {
}

void result(bool ok, const std::string &name, const std::string &why = "") {
    std::printf(":test-result: %s %s%s%s\n", ok ? "PASS" : "FAIL",
        name.c_str(), why.empty() ? "" : ": ", why.c_str());
    if (!ok) {
        failures++;
    }
}

/* Loads each piece into one set; returns the warnings of every piece. */
modsecurity::RulesSet *load(const std::vector<std::string> &pieces,
    std::vector<std::string> *warnings, std::string *error) {
    modsecurity::RulesSet *rules = msc_create_rules_set();
    for (const auto &piece : pieces) {
        const char *err = nullptr;
        if (msc_rules_add(rules, piece.c_str(), &err) < 0) {
            *error = (err != nullptr) ? err : "load failed";
            msc_rules_error_cleanup(err);
            msc_rules_cleanup(rules);
            return nullptr;
        }
        warnings->push_back((err != nullptr) ? err : "");
        msc_rules_error_cleanup(err);
    }
    return rules;
}

/* Runs phases 1 and 2 for a GET of uri; returns the intervention status,
 * 200 when there is none. */
int request(modsecurity::ModSecurity *ms, modsecurity::RulesSet *rules,
    const char *uri, const std::string &body = "") {
    modsecurity::Transaction *t = msc_new_transaction(ms, rules, nullptr);
    msc_process_connection(t, "200.249.12.31", 123, "200.249.12.11", 80);
    msc_process_uri(t, uri, body.empty() ? "GET" : "POST", "1.1");
    msc_add_request_header(t,
        reinterpret_cast<const unsigned char *>("Host"),
        reinterpret_cast<const unsigned char *>("localhost"));
    if (!body.empty()) {
        msc_add_request_header(t,
            reinterpret_cast<const unsigned char *>("Content-Type"),
            reinterpret_cast<const unsigned char *>(
                "application/x-www-form-urlencoded"));
    }
    msc_process_request_headers(t);
    if (!body.empty()) {
        msc_append_request_body(t,
            reinterpret_cast<const unsigned char *>(body.data()),
            body.size());
    }
    msc_process_request_body(t);

    ModSecurityIntervention it;
    std::memset(&it, 0, sizeof(it));
    it.status = 200;
    int status = 200;
    if (msc_intervention(t, &it) > 0) {
        status = it.status;
    }
    std::free(it.url);
    std::free(it.log);
    msc_transaction_cleanup(t);
    return status;
}

void load_case(modsecurity::ModSecurity *ms, const std::string &name,
    const std::vector<std::string> &pieces, const char *uri, int expected,
    int expect_warnings = 0, const std::string &body = "") {
    std::vector<std::string> warnings;
    std::string error;
    modsecurity::RulesSet *rules = load(pieces, &warnings, &error);
    if (rules == nullptr) {
        result(false, name, "load failed: " + error);
        return;
    }
    int status = request(ms, rules, uri, body);
    int count = 0;
    for (const auto &w : warnings) {
        count += w.empty() ? 0 : 1;
    }
    msc_rules_cleanup(rules);
    if (status != expected) {
        result(false, name, "status " + std::to_string(status)
            + ", expected " + std::to_string(expected));
    } else if (count != expect_warnings) {
        result(false, name, std::to_string(count) + " warning(s), expected "
            + std::to_string(expect_warnings));
    } else {
        result(true, name);
    }
}

void merge_case(modsecurity::ModSecurity *ms, const std::string &name,
    const std::string &parent, const std::string &child, const char *uri,
    int expected) {
    std::vector<std::string> warnings;
    std::string error;
    modsecurity::RulesSet *p = load({parent}, &warnings, &error);
    modsecurity::RulesSet *c = load({child}, &warnings, &error);
    if (p == nullptr || c == nullptr) {
        result(false, name, "load failed: " + error);
        return;
    }
    const char *err = nullptr;
    if (msc_rules_merge(c, p, &err) < 0) {
        result(false, name, std::string("merge failed: ")
            + ((err != nullptr) ? err : ""));
        msc_rules_error_cleanup(err);
        return;
    }
    int status = request(ms, c, uri);
    msc_rules_cleanup(c);
    msc_rules_cleanup(p);
    result(status == expected, name, (status == expected) ? "" :
        "status " + std::to_string(status) + ", expected "
        + std::to_string(expected));
}

}  // namespace


/* Loads the pieces and checks the skipAfter warnings each load returns:
 * expected[i] is "" for none, or the rule and label of the one warning. The
 * load must succeed and a request must still run through the rules. */
void skip_case(modsecurity::ModSecurity *ms, const std::string &name,
    const std::vector<std::string> &pieces, const char *uri, int status,
    const std::vector<std::string> &expected) {
    std::vector<std::string> warnings;
    std::string error;
    modsecurity::RulesSet *rules = load(pieces, &warnings, &error);
    if (rules == nullptr) {
        result(false, name, "load failed: " + error);
        return;
    }
    const int got = request(ms, rules, uri);
    msc_rules_cleanup(rules);
    if (got != status) {
        result(false, name, "status " + std::to_string(got) + ", expected "
            + std::to_string(status));
        return;
    }
    for (size_t i = 0; i < pieces.size(); i++) {
        const std::string &w = warnings[i];
        size_t count = 0;
        for (size_t p = w.find("has skipAfter:"); p != std::string::npos;
            p = w.find("has skipAfter:", p + 1)) {
            count++;
        }
        const std::string want = expected[i].empty() ? "" : "Warning: rule "
            + expected[i] + ", but no SecMarker ";
        if ((expected[i].empty() && count != 0)
            || (!expected[i].empty()
                && (count != 1 || w.find(want) == std::string::npos))) {
            result(false, name, "load " + std::to_string(i + 1)
                + " warned: \"" + w + "\", expected: \"" + want + "\"");
            return;
        }
    }
    result(true, name);
}


int main() {
    modsecurity::ModSecurity *ms = msc_init();
    msc_set_log_cb(ms, quiet_log);
    const std::string deny_evil =
        "SecRule ARGS \"@contains evil\" \"id:1,phase:1,deny,status:403\"";
    const std::string block_id =
        "SecRule ARGS:id \"!@rx ^[0-9]+$\" \"id:1000,phase:2,block\"";

    /* Sequential loads into one set. */
    load_case(ms, "a later SecRuleEngine replaces an earlier one",
        {"SecRuleEngine DetectionOnly", "SecRuleEngine On\n" + deny_evil},
        "/?a=evil", 403, 1);
    load_case(ms, "the same directives in one piece (control)",
        {"SecRuleEngine DetectionOnly\nSecRuleEngine On\n" + deny_evil},
        "/?a=evil", 403);
    load_case(ms, "a later SecRuleEngine DetectionOnly replaces On",
        {"SecRuleEngine On\n" + deny_evil, "SecRuleEngine DetectionOnly"},
        "/?a=evil", 200, 1);
    load_case(ms, "a later SecArgumentsLimit replaces an earlier one",
        {"SecRuleEngine On\nSecArgumentsLimit 1000",
         "SecArgumentsLimit 2\n"
         "SecRule &ARGS \"@eq 2\" \"id:2,phase:1,deny,status:403\""},
        "/?a=1&b=2&c=3", 403);
    load_case(ms, "a later SecRequestBodyLimit replaces an earlier one, "
        "with a warning",
        {"SecRuleEngine On\nSecRequestBodyAccess On\n"
         "SecRequestBodyLimit 1000000\nSecRequestBodyLimitAction Reject",
         "SecRequestBodyLimit 10"},
        "/", 403, 1, "a=" + std::string(100, 'x'));
    load_case(ms, "the same SecRuleEngine again: no warning",
        {"SecRuleEngine On", "SecRuleEngine On\n" + deny_evil},
        "/?a=evil", 403, 0);
    load_case(ms, "a later SecDefaultAction replaces an earlier one, "
        "with a warning",
        {"SecRuleEngine On\nSecDefaultAction \"phase:2,log,auditlog,pass\"",
         "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"\n"
         + block_id},
        "/?id=42-x", 403, 1);
    load_case(ms, "a later SecDefaultAction pass replaces deny, "
        "with a warning",
        {"SecRuleEngine On\n"
         "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"\n"
         + block_id,
         "SecDefaultAction \"phase:2,log,auditlog,pass\""},
        "/?id=42-x", 200, 1);
    load_case(ms, "SecDefaultAction for different phases: no warning",
        {"SecRuleEngine On\nSecDefaultAction \"phase:1,log,auditlog,pass\"",
         "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"\n"
         + block_id},
        "/?id=42-x", 403, 0);
    load_case(ms, "a warning is returned once, by the load that caused it",
        {"SecRuleEngine On\nSecDefaultAction \"phase:2,log,auditlog,pass\"",
         "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"\n"
         + block_id,
         "SecRule ARGS \"@contains never\" \"id:3,phase:1,pass,nolog\""},
        "/?id=42-x", 403, 1);

    /* Contexts merged with msc_rules_merge(child, parent). */
    merge_case(ms, "merge: the inner SecDefaultAction deny is used",
        "SecRuleEngine On\nSecDefaultAction \"phase:2,log,auditlog,pass\"",
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"\n"
        + block_id, "/account?id=42-x", 403);
    merge_case(ms, "merge: an inner pass does not weaken an outer deny "
        "(unchanged)",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"",
        "SecDefaultAction \"phase:2,log,auditlog,pass\"\n" + block_id,
        "/account?id=42-x", 403);
    merge_case(ms, "merge: an inner allow does not weaken an outer deny "
        "(unchanged)",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"",
        "SecDefaultAction \"phase:2,log,auditlog,allow\"\n" + block_id,
        "/account?id=42-x", 403);
    merge_case(ms, "merge: an inner pass does not weaken an outer deny "
        "followed by allow (unchanged)",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403,allow\"",
        "SecDefaultAction \"phase:2,log,auditlog,pass\"\n" + block_id,
        "/account?id=42-x", 403);
    merge_case(ms, "merge: an inner deny undone by pass does not weaken "
        "an outer deny (unchanged)",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"",
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:401,pass\"\n"
        + block_id, "/account?id=42-x", 403);
    merge_case(ms, "merge: an inner deny replaces an outer deny",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"",
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:401\"\n"
        + block_id, "/account?id=42-x", 401);
    merge_case(ms, "merge: the outer SecDefaultAction is inherited",
        "SecRuleEngine On\n"
        "SecDefaultAction \"phase:2,log,auditlog,deny,status:403\"",
        block_id, "/account?id=42-x", 403);
    merge_case(ms, "merge: the inner SecRuleEngine is kept (unchanged)",
        "SecRuleEngine DetectionOnly", "SecRuleEngine On\n" + deny_evil,
        "/?a=evil", 403);

    /* skipAfter without a following SecMarker (ADR-0016, ADR-0028). */
    const std::string skip_x =
        "SecRule ARGS \"@contains x\" \"id:10,phase:1,pass,nolog,"
        "skipAfter:END\"\n";
    const std::string deny_x =
        "SecRule ARGS \"@contains x\" \"id:11,phase:1,deny,status:403\"\n";
    skip_case(ms, "skipAfter: marker after the rule, no warning",
        {"SecRuleEngine On\n" + skip_x + deny_x + "SecMarker END"},
        "/?a=x", 200, {""});
    skip_case(ms, "skipAfter: marker after rules of a later phase, no warning",
        {"SecRuleEngine On\n" + skip_x + deny_x
         + "SecRule ARGS \"@contains never\" \"id:12,phase:2,pass,nolog\"\n"
         "SecMarker END"},
        "/?a=x", 200, {""});
    skip_case(ms, "skipAfter: no marker, one warning",
        {"SecRuleEngine On\n" + skip_x + deny_x},
        "/?a=x", 200, {"10 has skipAfter:END"});
    skip_case(ms, "skipAfter: marker only before the rule, one warning",
        {"SecRuleEngine On\nSecMarker END\n" + skip_x + deny_x},
        "/?a=x", 200, {"10 has skipAfter:END"});
    skip_case(ms, "skipAfter: a rule id is not a marker, one warning",
        {"SecRuleEngine On\n"
         "SecRule ARGS \"@contains x\" \"id:20,phase:1,pass,nolog,"
         "skipAfter:1001\"\n"
         "SecRule ARGS \"@contains x\" \"id:1001,phase:1,deny,status:403\""},
        "/?a=x", 200, {"20 has skipAfter:1001"});
    skip_case(ms, "skipAfter: added by SecRuleUpdateActionById, one warning",
        {"SecRuleEngine On\n"
         "SecRule ARGS \"@contains x\" \"id:30,phase:1,pass,nolog\"\n"
         "SecRule ARGS \"@contains x\" \"id:31,phase:1,deny,status:403\"\n"
         "SecRuleUpdateActionById 30 \"skipAfter:END\""},
        "/?a=x", 200, {"30 has skipAfter:END"});
    skip_case(ms, "skipAfter: marker in an earlier piece, one warning",
        {"SecRuleEngine On\nSecMarker END", skip_x + deny_x},
        "/?a=x", 200, {"", "10 has skipAfter:END"});
    skip_case(ms, "skipAfter: marker in a later piece, warned once by the "
        "first load",
        {"SecRuleEngine On\n" + skip_x + deny_x, "SecMarker END"},
        "/?a=x", 200, {"10 has skipAfter:END", ""});
    skip_case(ms, "skipAfter: a marker before and after the rule, no warning",
        {"SecRuleEngine On\nSecMarker END\n" + skip_x + "SecMarker END\n"
         + deny_x},
        "/?a=x", 403, {""});
    skip_case(ms, "skipAfter: added by SecRuleUpdateActionById in a later "
        "piece, one warning",
        {"SecRuleEngine On\n"
         "SecRule ARGS \"@contains x\" \"id:30,phase:1,pass,nolog\"\n"
         "SecRule ARGS \"@contains x\" \"id:31,phase:1,deny,status:403\"",
         "SecRuleUpdateActionById 30 \"skipAfter:END\""},
        "/?a=x", 200, {"", "30 has skipAfter:END"});
    skip_case(ms, "skipAfter: in a chained rule, one warning",
        {"SecRuleEngine On\n"
         "SecRule ARGS \"@contains x\" \"id:40,phase:1,pass,nolog,chain\"\n"
         "SecRule ARGS \"@contains x\" \"skipAfter:END\"\n"
         "SecRule ARGS \"@contains x\" \"id:41,phase:1,deny,status:403\""},
        "/?a=x", 200, {"40 has skipAfter:END"});
    skip_case(ms, "skipAfter: added by SecRuleUpdateActionById in an earlier "
        "piece, warned once by the load of the rule",
        {"SecRuleEngine On\nSecRuleUpdateActionById 30 \"skipAfter:END\"",
         "SecRule ARGS \"@contains x\" \"id:30,phase:1,pass,nolog\"\n"
         "SecRule ARGS \"@contains x\" \"id:31,phase:1,deny,status:403\"",
         "SecRule ARGS \"@contains y\" \"id:32,phase:1,pass,nolog\""},
        "/?a=x", 200, {"", "30 has skipAfter:END", ""});

    /* The warning names the phase as SecDefaultAction wrote it. */
    {
        std::vector<std::string> warnings;
        std::string error;
        modsecurity::RulesSet *rules = load(
            {"SecDefaultAction \"phase:2,log,pass\"",
             "SecDefaultAction \"phase:2,log,deny,status:403\""},
            &warnings, &error);
        bool ok = rules != nullptr && warnings.size() == 2
            && warnings[1].find("phase 2 ") != std::string::npos;
        result(ok, "the warning names phase 2 for phase:2",
            ok ? "" : (warnings.size() == 2 ? warnings[1] : error));
        if (rules != nullptr) {
            msc_rules_cleanup(rules);
        }
    }

    /* A piece that fails to load leaves the set's settings alone. */
    {
        modsecurity::RulesSet *rules = msc_create_rules_set();
        const char *err = nullptr;
        msc_rules_add(rules, ("SecRuleEngine On\n" + deny_evil).c_str(),
            &err);
        msc_rules_error_cleanup(err);
        err = nullptr;
        int ret = msc_rules_add(rules,
            ("SecRuleEngine Off\n" + deny_evil).c_str(), &err);
        msc_rules_error_cleanup(err);
        int status = request(ms, rules, "/?a=evil");
        msc_rules_cleanup(rules);
        result(ret < 0 && status == 403,
            "a piece that fails to load does not change SecRuleEngine",
            "ret " + std::to_string(ret) + ", status "
            + std::to_string(status));
    }

    msc_cleanup(ms);
    return failures > 0 ? 1 : 0;
}
