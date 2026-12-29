/*
 * ModSecurity, http://www.modsecurity.org/
 * Copyright (c) 2026 OWASP Foundation.  All Rights Reserved.
 *
 * You may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 */

#ifndef SRC_REQUEST_BODY_PROCESSOR_ARGUMENT_BUDGET_H_
#define SRC_REQUEST_BODY_PROCESSOR_ARGUMENT_BUDGET_H_

#include <cstddef>
#include <limits>
#include <string>


namespace modsecurity {
namespace RequestBodyProcessor {


/**
 * Bounds the bytes of argument names and values that the JSON and XML
 * body processors build from a request body.
 *
 * Both processors name every argument after the path of its parents, so
 * each leaf repeats the keys (or element names) of all its ancestors. A
 * short body with long parent keys and many leaves therefore produces
 * arguments many times its own size. SecArgumentsLimit counts arguments,
 * not bytes, and does not prevent that.
 *
 * The budget is max(kFactor * body size, kFloor) bytes, counted over the
 * name and the value of every argument the processor adds. The body size
 * is the number of bytes handed to the parser. The factor bounds what a
 * large body can cost and is the one Coraza's JSON processor uses. The
 * floor is higher than Coraza's 4096 bytes: every array element repeats
 * its parent key, so a list of a few hundred small numbers under an
 * ordinary key already takes more than 8 times the size of its body. No
 * request is refused while its arguments take up at most 64 KiB.
 */
class ArgumentBudget {
 public:
    static constexpr size_t kFactor = 8;
    static constexpr size_t kFloor = 65536;

    ArgumentBudget() : m_bodySize(0), m_used(0), m_exceeded(false) { }

    /** Counts bytes of the body that are handed to the parser. */
    void addBodyBytes(size_t n) {
        m_bodySize = (n > kMax - m_bodySize) ? kMax : m_bodySize + n;
    }

    size_t limit() const {
        size_t limit = (m_bodySize > kMax / kFactor) ? kMax
            : m_bodySize * kFactor;
        return (limit < kFloor) ? kFloor : limit;
    }

    /**
     * Counts an argument with a name of nameSize and a value of valueSize
     * bytes. Returns false, counts nothing and marks the budget exceeded,
     * if it would go over the limit; once exceeded, it refuses everything.
     */
    bool charge(size_t nameSize, size_t valueSize) {
        if (m_exceeded) {
            return false;
        }
        const size_t available = limit() - m_used;
        if (nameSize > available || valueSize > available - nameSize) {
            m_exceeded = true;
            return false;
        }
        m_used += nameSize + valueSize;
        return true;
    }

    /** Whether a charge() did not fit. */
    bool exceeded() const { return m_exceeded; }

    std::string exceededMessage() const {
        return "Argument names and values exceed the limit of "
            + std::to_string(limit()) + " bytes for a "
            + std::to_string(m_bodySize) + " byte request body";
    }

 private:
    static constexpr size_t kMax = std::numeric_limits<size_t>::max();

    size_t m_bodySize;
    size_t m_used;
    bool m_exceeded;
};


}  // namespace RequestBodyProcessor
}  // namespace modsecurity

#endif  // SRC_REQUEST_BODY_PROCESSOR_ARGUMENT_BUDGET_H_
