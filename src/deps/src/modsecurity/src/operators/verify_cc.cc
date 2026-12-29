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

#include "src/operators/verify_cc.h"

#include <iostream>
#include <cstring>
#include <vector>

#include "src/operators/operator.h"
#include "src/utils/regex.h"

#ifdef WITH_PCRE
#if PCRE_HAVE_JIT
#define pcre_study_opt PCRE_STUDY_JIT_COMPILE
#else
constexpr int pcre_study_opt = 0;
#endif
#endif


namespace modsecurity {
namespace operators {

VerifyCC::~VerifyCC() {
#ifndef WITH_PCRE
    pcre2_code_free(m_pc);
#else
    if (m_pc != nullptr) {
        pcre_free(m_pc);
        m_pc = nullptr;
    }
    if (m_pce != nullptr) {
#if PCRE_HAVE_JIT
        pcre_free_study(m_pce);
#else
        pcre_free(m_pce);
#endif
        m_pce = nullptr;
    }
#endif
}

/**
 * Luhn Mod-10 Method (ISO 2894/ANSI 4.13)
 */
int VerifyCC::luhnVerify(const char *ccnumber, int len) {
    int sum[2] = { 0, 0 };
    int odd = 0;
    int digits = 0;

    /* Weighted lookup table which is just a precalculated (i = index):
     *   i*2 + (( (i*2) > 9 ) ? -9 : 0)
     */
    /* weight lookup table */
    static const int wtable[10] = {0, 2, 4, 6, 8, 1, 3, 5, 7, 9};


    /* Add up only digits (weighted digits via lookup table)
     * for both odd and even CC numbers to avoid 2 passes.
     */
    for (int i = 0;i < len;i++) {
        if (ccnumber[i] >= (0 + 48) && ccnumber[i] <= (9 + 48)) {
            sum[0] += (!odd ? wtable[ccnumber[i] - '0'] : (ccnumber[i] - '0'));
            sum[1] += (odd ? wtable[ccnumber[i] - '0'] : (ccnumber[i] - '0'));
            odd = 1 - odd; /* alternate weights */
            digits++;
        }
    }

    /* No digits extracted */
    if (digits == 0) {
        return 0;
    }

    /* Do a mod 10 on the sum */
    sum[odd] %= 10;

    /* If the result is a zero the card is valid. */
    return sum[odd] ? 0 : 1;
}



bool VerifyCC::init(const std::string &param2, std::string *error) {
#ifndef WITH_PCRE
    PCRE2_SPTR pcre2_pattern = reinterpret_cast<PCRE2_SPTR>(m_param.c_str());
    uint32_t pcre2_options = (PCRE2_DOTALL|PCRE2_MULTILINE);
    int errornumber = 0;
    PCRE2_SIZE erroroffset = 0;
    m_pc = pcre2_compile(pcre2_pattern, PCRE2_ZERO_TERMINATED,
        pcre2_options, &errornumber, &erroroffset, nullptr);
    if (m_pc == nullptr) {
        return false;
    }
    uint32_t all_options = 0;
    if (pcre2_pattern_info(m_pc, PCRE2_INFO_ALLOPTIONS, &all_options) == 0) {
        m_utf = (all_options & PCRE2_UTF) != 0;
    }
    m_pcje = pcre2_jit_compile(m_pc, PCRE2_JIT_COMPLETE);
#else
    const char *errptr = nullptr;
    int erroffset = 0;

    m_pc = pcre_compile(m_param.c_str(), PCRE_DOTALL|PCRE_MULTILINE,
        &errptr, &erroffset, nullptr);
    if (m_pc == nullptr) {
        error->assign(errptr);
        return false;
    }
    unsigned long int options = 0;  // NOLINT(runtime/int): pcre_fullinfo(3)
    if (pcre_fullinfo(m_pc, nullptr, PCRE_INFO_OPTIONS, &options) == 0) {
        m_utf = (options & PCRE_UTF8) != 0;
    }

    m_pce = pcre_study(m_pc, pcre_study_opt, &errptr);
    if (m_pce == nullptr) {
        if (errptr == nullptr) {
            /*
             * Per pcre_study(3) m_pce == nullptr && errptr == nullptr means
             * that no addional information is found, so no need to study
             */
            return true;
        }
        error->assign(errptr);
        return false;
    }
#endif

    return true;
}


bool VerifyCC::evaluate(Transaction *t, RuleWithActions *rule,
    const std::string& i, RuleMessage &ruleMessage) {
    unsigned long match_limit = 0;
    if (t && t->m_rules->m_pcreMatchLimit.m_set) {
        match_limit = t->m_rules->m_pcreMatchLimit.m_value;
    }
#ifndef WITH_PCRE
    PCRE2_SIZE offset = 0;
    size_t target_length = i.length();
    PCRE2_SPTR pcre2_i = reinterpret_cast<PCRE2_SPTR>(i.c_str());
    std::unique_ptr<pcre2_match_data, decltype(&pcre2_match_data_free)>
        match_data(pcre2_match_data_create_from_pattern(m_pc, nullptr),
            &pcre2_match_data_free);
    std::unique_ptr<pcre2_match_context,
        decltype(&pcre2_match_context_free)>
        match_context(nullptr, &pcre2_match_context_free);
    if (match_limit > 0) {
        match_context.reset(pcre2_match_context_create(nullptr));
        if (match_context) {
            pcre2_set_match_limit(match_context.get(), match_limit);
        }
    }

    int ret = 0;
    for (offset = 0; offset < target_length; offset++) {
        /* (*UTF) patterns: a search may not start inside a character
         * (PCRE reports a bad offset there), so go to the next one. */
        if (m_utf && offset > 0
            && (static_cast<unsigned char>(i[offset]) & 0xC0) == 0x80) {
            continue;
        }
        if (m_pcje == 0) {
            ret = pcre2_jit_match(m_pc, pcre2_i, target_length, offset, 0,
                match_data.get(), match_context.get());
        }

        if (m_pcje != 0 || ret == PCRE2_ERROR_JIT_STACKLIMIT) {
            ret = pcre2_match(m_pc, pcre2_i, target_length, offset,
                PCRE2_NO_JIT, match_data.get(), match_context.get());
        }

        /* No match: done, unless the pattern uses \G or a backtracking
         * control verb (see patternNeedsSearchAfterNoMatch()). */
        if (ret == PCRE2_ERROR_NOMATCH) {
            if (m_search_after_nomatch) {
                continue;
            }
            break;
        }
        if (ret < 0) {
            /* As in @rx: report the error and return neither a match nor
             * a mismatch, so the negated form does not fire. */
            reportRegexSearchError(t, m_param,
                ret == PCRE2_ERROR_MATCHLIMIT
                    ? Utils::RegexResult::ErrorMatchLimit
                    : Utils::RegexResult::ErrorOther, "verifyCC");
            return m_negation;
        }
        const PCRE2_SIZE *ovector = pcre2_get_ovector_pointer(
            match_data.get());
#else
    int offset = 0;
    int target_length = i.length();
    /* m_pce is nullptr when pcre_study() found nothing to add: the limit
     * then goes into a zero-initialised pcre_extra of its own. */
    pcre_extra local_pce = {};
    pcre_extra *pce = m_pce;
    if (match_limit > 0) {
        if (m_pce != nullptr) {
            local_pce = *m_pce;
        }
        local_pce.match_limit = match_limit;
        local_pce.flags |= PCRE_EXTRA_MATCH_LIMIT;
        pce = &local_pce;
    }

    for (offset = 0; offset < target_length; offset++) {
        /* (*UTF) patterns: a search may not start inside a character
         * (PCRE reports a bad offset there), so go to the next one. */
        if (m_utf && offset > 0
            && (static_cast<unsigned char>(i[offset]) & 0xC0) == 0x80) {
            continue;
        }
        int ovector[33];
        memset(ovector, 0, sizeof(ovector));
        int ret = pcre_exec(m_pc, pce, i.c_str(), i.size(), offset,
            0, ovector, 33);

        /* No match: done, unless the pattern uses \G or a backtracking
         * control verb (see patternNeedsSearchAfterNoMatch()). */
        if (ret == PCRE_ERROR_NOMATCH) {
            if (m_search_after_nomatch) {
                continue;
            }
            break;
        }
        if (ret < 0) {
            /* As in @rx: report the error and return neither a match nor
             * a mismatch, so the negated form does not fire. */
            reportRegexSearchError(t, m_param,
                ret == PCRE_ERROR_MATCHLIMIT
                    ? Utils::RegexResult::ErrorMatchLimit
                    : Utils::RegexResult::ErrorOther, "verifyCC");
            return m_negation;
        }
#endif
        /* ret is the number of captured groups, or 0 (legacy PCRE only)
         * when the pattern has more groups than ovector holds; group 0 is
         * set in both cases. \K in a lookaround (legacy PCRE, PCRE2 before
         * 10.47) can report a match that starts after its end: take it as
         * an empty match where it ends, as searchOneMatch() does. */
        size_t start = ovector[0];
        const size_t end = ovector[1];
        if (end > i.size()) {
            continue;
        }
        if (end < start) {
            start = end;
        }
        std::string match = std::string(i, start, end - start);
        int is_cc = luhnVerify(match.c_str(), match.size());
        if (is_cc) {
            if (t) {
                if (rule && rule->hasCaptureAction()) {
                    t->m_collections.m_tx_collection->storeOrUpdateFirst(
                        "0", std::string(match));
                    ms_dbg_a(t, 7, "Added VerifyCC match TX.0: " + \
                        std::string(match));
                }
                ms_dbg_a(t, 9, "CC# match \"" + m_param +
                    "\" at " + i + ". [offset " +
                    std::to_string(offset) + "]");
            }
            return true;
        }
        /* Not a card number: the next search starts one byte after
         * the start of this candidate, so it is not found again. */
        if (!m_step_by_byte && start > static_cast<size_t>(offset)) {
            offset = start;
        }
    }

    return false;
}


}  // namespace operators
}  // namespace modsecurity

