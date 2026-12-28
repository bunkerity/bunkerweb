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

#include "src/operators/verify_cpf.h"

#include <string>
#include <vector>

#include "src/operators/operator.h"

namespace modsecurity {
namespace operators {

int VerifyCPF::convert_to_int(const char c) {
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


bool VerifyCPF::verify(const char *cpfnumber, int len) const {
    int factor, part_1, part_2, var_len = len;
    unsigned int sum = 0, i = 0, cpf_len = 11, c;
    int cpf[11];
    char s_cpf[11];

    while ((*cpfnumber != '\0') && (var_len > 0)) {
        // Always true.
        //if (*cpfnumber != '-' || *cpfnumber != '.') {
            if (i < cpf_len && isdigit(*cpfnumber)) {
                s_cpf[i] = *cpfnumber;
                cpf[i] = convert_to_int(*cpfnumber);
                i++;
            }
        //}
        cpfnumber++;
        var_len--;
    }


    if (i != cpf_len) {
        return 0;
    } else {
        for (i = 0; i< cpf_len; i++) {
            if (strncmp(s_cpf, bad_cpf[i], cpf_len) == 0) {
                return 0;
            }
        }
    }

    part_1 = convert_to_int(s_cpf[cpf_len-2]);
    part_2 = convert_to_int(s_cpf[cpf_len-1]);

    c = cpf_len;

    for (i = 0; i < 9; i++) {
        sum += (cpf[i] * --c);
    }

    factor = (sum % cpf_len);

    if (factor < 2) {
        cpf[9] = 0;
    } else {
        cpf[9] = cpf_len-factor;
    }

    sum = 0;
    c = cpf_len;

    for (i = 0; i < 10; i++) {
        sum += (cpf[i] * c--);
    }

    factor = (sum % cpf_len);

    if (factor < 2) {
        cpf[10] = 0;
    } else {
        cpf[10] = cpf_len-factor;
    }

    if (part_1 == cpf[9] && part_2 == cpf[10]) {
        return true;
    }

    return false;
}


bool VerifyCPF::evaluate(Transaction *t, RuleWithActions *rule,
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
            reportRegexSearchError(t, *m_re, result, "verifyCPF");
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
                    ms_dbg_a(t, 7, "Added VerifyCPF match TX.0: " + \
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
