
#include "src/operators/verify_svnr.h"

#include <string>
#include <vector>

#include "src/operators/operator.h"

#include "modsecurity/rule.h"
#include "modsecurity/rule_message.h"
#include "modsecurity/rules_set_properties.h"


namespace modsecurity {
namespace operators {


int VerifySVNR::convert_to_int(const char c) {
    int n;
    if ((c>='0') && (c<='9'))
        n = c - '0';
    else
        n = 0;
    return n;
}


bool VerifySVNR::verify(const char *svnrnumber, int len) const {
    int var_len = len;
    int sum = 0;
    unsigned int i = 0, svnr_len = 10;
    int svnr[11];
    char s_svnr[11];

    while ((*svnrnumber != '\0') && ( var_len > 0))
    {
        // Always true on the original code.
        //if (*svnrnumber != '-' || *svnrnumber != '.')
        {
            if (i < svnr_len && isdigit(*svnrnumber))
            {
                s_svnr[i] = *svnrnumber;
                svnr[i] = convert_to_int(*svnrnumber);
                i++;
            }
        }
        svnrnumber++;
        var_len--;
    }


    if (i != svnr_len)
    {
        return 0;
    }
    else
    {
        for (i = 0; i< svnr_len; i++)
        {
            if (strncmp(s_svnr,bad_svnr[i],svnr_len) == 0)
            {
                return 0;
            }
        }
    }
    //Laufnummer mit 3, 7, 9
    //Geburtsdatum mit 5, 8, 4, 2, 1, 6
    sum = svnr[0] * 3 + svnr[1] * 7 + svnr[2] * 9 + svnr[4] * 5 + svnr[5] * 8 + svnr[6] * 4 + svnr[7] * 2 + svnr[8] * 1 + svnr[9] * 6;
    sum %= 11;
    if(sum == 10){
    	sum = 0;
    }
    if (sum == svnr[3])
    {
        return true;
    }
    return false;
}


bool VerifySVNR::evaluate(Transaction *t, RuleWithActions *rule,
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
            reportRegexSearchError(t, *m_re, result, "verifySVNR");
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
                    ms_dbg_a(t, 7, "Added VerifySVNR match TX.0: " + \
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
