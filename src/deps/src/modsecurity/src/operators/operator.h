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

#include <string>
#include <memory>
#include <utility>

#ifndef SRC_OPERATORS_OPERATOR_H__
#define SRC_OPERATORS_OPERATOR_H__

#include "modsecurity/transaction.h"
#include "modsecurity/rule.h"
#include "modsecurity/rule_message.h"
#include "src/run_time_string.h"

namespace modsecurity {
namespace Utils {
class Regex;
enum class RegexResult;
}  // namespace Utils

namespace operators {

class Operator {
 public:
    /** @ingroup ModSecurity_Operator */
    Operator()
        : m_match_message(""),
        m_negation(false),
        m_op(""),
        m_param(""),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    Operator(const std::string &opName, const std::string &param, bool negation)
        : m_match_message(""),
        m_negation(negation),
        m_op(opName),
        m_param(param),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    Operator(const std::string &opName, std::unique_ptr<RunTimeString> param,
        bool negation)
        : m_match_message(""),
        m_negation(negation),
        m_op(opName),
        m_param(""),
        m_string(std::move(param)),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    Operator(const std::string &opName, const std::string &param)
        : m_match_message(""),
        m_negation(false),
        m_op(opName),
        m_param(param),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    Operator(const std::string &opName, std::unique_ptr<RunTimeString> param)
        : m_match_message(""),
        m_negation(false),
        m_op(opName),
        m_param(""),
        m_string(std::move(param)),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    explicit Operator(const std::string &opName)
        : m_match_message(""),
        m_negation(false),
        m_op(opName),
        m_param(),
        m_couldContainsMacro(false) {
            if (m_couldContainsMacro == false && m_string) {
                m_param = m_string->evaluate();
            }
        }

    virtual ~Operator() { }
    static Operator *instantiate(const std::string& opName,
        const std::string& param);

    virtual bool init(const std::string &arg, std::string *error) {
        return true;
    }

    virtual std::string resolveMatchMessage(Transaction *t,
        std::string key, std::string value);

    bool evaluateInternal(Transaction *t, const std::string& a);
    bool evaluateInternal(Transaction *t, RuleWithActions *rule,
        const std::string& a);
    bool evaluateInternal(Transaction *t, RuleWithActions *rule,
        const std::string& a, RuleMessage &ruleMessage);


    virtual bool evaluate(Transaction *transaction, const std::string &str);
    virtual bool evaluate(Transaction *transaction, RuleWithActions *rule,
        const std::string &str) {
        return evaluate(transaction, str);
    }
    virtual bool evaluate(Transaction *transaction, RuleWithActions *rule,
        const std::string &str, RuleMessage &ruleMessage) {
        return evaluate(transaction, str);
    }

    /**
     * Upper bound for the reference of a rule message. The reference is
     * built up across every operator call, target variable and chained rule
     * of a rule, so without a bound it grows with the input. Once it reaches
     * this size, further entries are dropped. One entry may cross the limit.
     */
    static constexpr size_t MAX_REFERENCE_SIZE = 1024;

    static bool referenceIsFull(const RuleMessage &ruleMessage) {
        return ruleMessage.m_reference.size() >= MAX_REFERENCE_SIZE;
    }

    static void appendReference(RuleMessage &ruleMessage,
        const std::string &entry) {
        if (referenceIsFull(ruleMessage)) {
            return;
        }
        ruleMessage.m_reference.append(entry);
    }

    static void logOffset(RuleMessage &ruleMessage, int offset, int len) {
        appendReference(ruleMessage, "o"
            + std::to_string(offset) + ","
            + std::to_string(len));
    }

    std::string m_match_message;
    bool m_negation;
    const std::string m_op;
    std::string m_param;
    std::unique_ptr<RunTimeString> m_string;
    bool m_couldContainsMacro;

 protected:
    /* Regex error reporting shared by @rx and @rxGlobal: sets the
     * standalone MSC_PCRE_* variables and the TX:MSC_PCRE_* flags. */
    static void reportRegexCompileError(Transaction *transaction,
        const Utils::Regex &re);
    static void reportRegexSearchError(Transaction *transaction,
        const Utils::Regex &re, Utils::RegexResult result,
        const std::string &opName);
    /* The same for an operator that runs PCRE itself (@verifyCC). */
    static void reportRegexSearchError(Transaction *transaction,
        const std::string &pattern, Utils::RegexResult result,
        const std::string &opName);
};

}  // namespace operators
}  // namespace modsecurity


#endif  // SRC_OPERATORS_OPERATOR_H__
