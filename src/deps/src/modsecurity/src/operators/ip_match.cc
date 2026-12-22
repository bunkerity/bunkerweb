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

#include "src/operators/ip_match.h"

#include <string.h>
#include <string>

#include "modsecurity/transaction.h"
#include "src/utils/msc_tree.h"
#include "src/operators/operator.h"

namespace modsecurity {
namespace operators {


bool IpMatch::init(const std::string &file, std::string *error) {
    std::string e("");
    bool res = m_tree.addFromBuffer(m_param, &e);

    if (res == false) {
        error->assign(e);
    }

    return res;
}


bool IpMatch::evaluate(Transaction *transaction, const std::string &input) {
    /* A value with a NUL byte is not an IP address, but a backend that
     * reads it as a C string sees the address before the NUL. A negated
     * rule (an allow-list, !@ipMatch) fires, so "10.0.0.1\0x" does not get
     * through: Operator::evaluateInternal() applies the negation after
     * this call, so false here makes the rule match. A non-negated rule
     * looks up the part before the NUL, which is what such a backend sees:
     * a deny-list still denies "10.0.0.1\0x", and a rule that relaxes
     * inspection for listed addresses fires only when the part before
     * the NUL is a listed address. The trade-off: a deny-list misses
     * "1\0" + "0.0.0.1", which a backend that drops NUL bytes reads as
     * 10.0.0.1. The mirror case of the allow-list fix: a negated rule
     * that relaxes inspection, such as "!@ipMatch 10.0.0.0/8" with a
     * skipAfter past the checks for requests that claim an internal
     * address, now fires for "10.0.0.1\0" and skips those checks,
     * although such a backend sees 10.0.0.1. One result cannot be right
     * for both polarities.
     * @ipMatchFromFile and @ipMatchF inherit this. */
    const size_t nul = input.find('\0');
    if (nul != std::string::npos) {
        ms_dbg_a(transaction, 1, m_op + ": value with a NUL byte is not "
            "an address; " + (m_negation
            ? "the negated rule matches"
            : "looking up the part before the NUL"));
        if (m_negation) {
            return false;
        }
        return m_tree.contains(input.substr(0, nul));
    }

    return m_tree.contains(input);
}


}  // namespace operators
}  // namespace modsecurity
