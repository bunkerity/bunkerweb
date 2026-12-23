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
 * directly using the email address security@modsecurity.org.
 *
 */

#include "src/operators/verify_ssn.h"

#include <string>
#include <memory>
#include <vector>

#include "src/operators/operator.h"

namespace modsecurity {
namespace operators {


int VerifySSN::convert_to_int(const char c) {
    int n;
    if ((c >= '0') && (c <= '9')) {
        n = c - '0';
    } else if ((c >= 'A') && (c <= 'F')) {
        n = c - 'A' + 10;
    } else if ((c >= 'a') && (c <= 'f')) {
        n = c - 'a' + 10;
    } else {
        n = 0;
    }
    return n;
}


bool VerifySSN::verify(const char *ssnumber, int len) {
    int i;
    int num[9];
    int digits = 0;
    int area, serial, grp;
    int sequencial = 0;
    int repetitions = 0;
    std::string str_area;
    std::string str_grp;
    std::string str_serial;

    for (i = 0; i < len; i++) {
        if (isdigit(ssnumber[i])) {
            if (digits < 9)
                num[digits] = convert_to_int(ssnumber[i]);
            digits++;
        }
    }

    /* Not a valid number */
    if (digits != 9)
        goto invalid;

    for (i=0; i < 8; i++)   {
        if (num[i] == (num[i+1]-1))
            sequencial++;

        if (num[i] == num[i+1])
            repetitions++;
    }

    /* We are blocking when all numbers were sequencial or repeated */
    if (sequencial == 8)
        goto invalid;

    if (repetitions == 8)
        goto invalid;

    str_area.append(std::to_string(num[0]) + std::to_string(num[1]) +
        std::to_string(num[2]));

    str_grp.append(std::to_string(num[3]) + std::to_string(num[4]));

    str_serial.append(std::to_string(num[5]) + std::to_string(num[6])
        + std::to_string(num[7]) + std::to_string(num[8]));

    if (str_area.size() == 0 || str_grp.size() == 0
        || str_serial.size() == 0) {
        goto invalid;
    }

    area = atoi(str_area.c_str());
    grp = atoi(str_grp.c_str());
    serial = atoi(str_serial.c_str());

    /* Cannot has seroed fields */
    if (area == 0 || serial == 0 || grp == 0)
        goto invalid;

    /* More tests */
    if (area >= 740 || area == 666)
        goto invalid;

    return true;

invalid:
    return false;
}


bool VerifySSN::evaluate(Transaction *t, RuleWithActions *rule,
    const std::string& input, RuleMessage &ruleMessage) {
    if (m_param.empty()) {
        return false;
    }

    if (m_re->hasError()) {
        reportRegexCompileError(t, *m_re);
        return m_negation;
    }
    unsigned long match_limit = 0;
    if (t && t->m_rules->m_pcreMatchLimit.m_set) {
        match_limit = t->m_rules->m_pcreMatchLimit.m_value;
    }
    /* The whole value is the subject of every search, so anchors and
     * lookbehinds see the real start of the value. After a candidate
     * that fails the check, the next search starts one byte after the
     * start of that candidate: overlapping candidates are still tried,
     * and no candidate is found and checked more than once. */
    std::vector<Utils::SMatchCapture> captures;
    for (size_t offset = 0; offset < input.size(); offset++) {
        /* (*UTF) patterns: a search may not start inside a character
         * (PCRE reports a bad offset there), so go to the next one. */
        if (m_utf && offset > 0
            && (static_cast<unsigned char>(input[offset]) & 0xC0) == 0x80) {
            continue;
        }
        captures.clear();
        const Utils::RegexResult result = m_re->searchOneMatch(input,
            captures, match_limit, offset);
        if (result != Utils::RegexResult::Ok) {
            /* As in @rx: report the error and return neither a match
             * nor a mismatch, so the negated form does not fire. */
            reportRegexSearchError(t, *m_re, result, "verifySSN");
            return m_negation;
        }
        if (captures.empty()) {
            if (m_search_after_nomatch) {
                continue;
            }
            break;
        }
        /* The match and its capture groups, the last group first. */
        for (auto c = captures.rbegin(); c != captures.rend(); ++c) {
            const std::string match(input, c->m_offset, c->m_length);
            if (verify(match.c_str(), match.size())) {
                logOffset(ruleMessage, c->m_offset, c->m_length);
                if (rule && t && rule->hasCaptureAction()) {
                    t->m_collections.m_tx_collection->storeOrUpdateFirst(
                        "0", match);
                    ms_dbg_a(t, 7, "Added VerifySSN match TX.0: " + \
                        match);
                }
                return true;
            }
        }
        if (!m_step_by_byte && captures[0].m_offset > offset) {
            offset = captures[0].m_offset;
        }
    }

    return false;
}


}  // namespace operators
}  // namespace modsecurity
