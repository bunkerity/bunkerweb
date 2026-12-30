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

#include <ctime>
#include <iostream>
#include <fstream>
#include <string>
#include <unordered_map>
#include <vector>

#include "modsecurity/rules_set.h"
#include "modsecurity/modsecurity.h"
#include "modsecurity/transaction.h"
#include "src/parser/driver.h"
#include "src/utils/https_client.h"
#include "modsecurity/rules.h"
#include "modsecurity/rule_marker.h"
#include "modsecurity/rule_with_actions.h"
#include "src/actions/skip_after.h"
#include "src/utils/system.h"

using modsecurity::Parser::Driver;
using modsecurity::Utils::HttpsClient;

namespace modsecurity {


/**
 * @name    loadFromUri
 * @brief   load rules from a give uri
 * @ingroup ModSecCore
 *
 * Load the rules from a given uri into memory in
 * the format expected by ModSecurity core.
 *
 * @param uri Full path to the rules file.
 *
 * @return Number of rules loaded, -1 if failed.
 * @retval true  Rules where loaded successfully.
 * @retval false Problem loading the rules.
 *
 */
int RulesSet::loadFromUri(const char *uri) {
    Driver *driver = new Driver();

    if (driver->parseFile(uri) == 0) {
        m_parserError << driver->m_parserError.str();
        delete driver;
        return -1;
    }

    int rules = this->merge(driver);
    delete driver;

    return rules;
}


int RulesSet::load(const char *file, const std::string &ref) {
    Driver *driver = new Driver();

    if (driver->parse(file, ref) == 0) {
        m_parserError << driver->m_parserError.str();
        delete driver;
        return -1;
    }
    int rules = this->merge(driver);
    if (rules == -1) {
        m_parserError << driver->m_parserError.str();
        delete driver;
        return -1;
    }
    delete driver;

    return rules;
}


int RulesSet::loadRemote(const char *key, const char *uri) {
    HttpsClient client;
    client.setKey(key);
    bool ret = client.download(uri);

    if (ret) {
        return this->load(client.content.c_str(), uri);
    }

    return -1;
}


int RulesSet::load(const char *plainRules) {
    return this->load(plainRules, "");
}


std::string RulesSet::getParserError() const {
    return this->m_parserError.str();
}

std::string RulesSet::getParserError() {
    return static_cast<const RulesSet&>(*this).getParserError();
}

void RulesSet::cleanMatchedVars(Transaction *trans) {
    ms_dbg_a(trans, 9, "Matched vars cleaned.");
    // cppcheck-suppress ctunullpointer
    trans->m_variableMatchedVar.unset();
    trans->m_variableMatchedVars.unset();
    trans->m_variableMatchedVarName.unset();
    trans->m_variableMatchedVarsNames.unset();
}

int RulesSet::evaluate(int phase, Transaction *t) {
    if (phase >= modsecurity::Phases::NUMBER_OF_PHASES) {
       return 0;
    }

    const Rules *rules = m_rulesSetPhases[phase];

    /* skip and skipAfter end with the phase of their rule, as in
     * ModSecurity v2: a marker that no SecMarker of that phase matched, or
     * a skip count larger than the rules left in it, is dropped here, so
     * it cannot skip the rules of a later phase.
     */
    if (t->isInsideAMarker()) {
        ms_dbg_a(t, 4, "skipAfter: no SecMarker '" + *t->getCurrentMarker() \
            + "' after the rule in its phase; the skip ends with that phase.");
        t->removeMarker();
    }
    if (t->m_skip_next > 0) {
        ms_dbg_a(t, 4, "skip: " + std::to_string(t->m_skip_next) \
            + " rule(s) left to skip when the phase ended; the skip ends " \
            "with that phase.");
        t->m_skip_next = 0;
    }

    ms_dbg_a(t, 9, "This phase consists of " \
        + std::to_string(rules->size()) + " rule(s).");

    if (t->m_allowType == actions::disruptive::FromNowOnAllowType
        && phase != modsecurity::Phases::LoggingPhase) {
        ms_dbg_a(t, 9, "Skipping all rules evaluation on this phase as request " \
            "through the utilization of an `allow' action.");
        return true;
    }
    if (t->m_allowType == actions::disruptive::RequestAllowType
        && phase <= modsecurity::Phases::RequestBodyPhase) {
        ms_dbg_a(t, 9, "Skipping all rules evaluation on this phase as request " \
            "through the utilization of an `allow' action.");
        return true;
    }
    //if (t->m_allowType != actions::disruptive::NoneAllowType) {
    t->m_allowType = actions::disruptive::NoneAllowType;
    //}

    for (int i = 0; i < rules->size(); i++) {
        // FIXME: This is not meant to be here. At the end of this refactoring,
        //        the shared pointer won't be used.
        auto rule = rules->at(i);
        if (t->isInsideAMarker() && !rule->isMarker()) {
            ms_dbg_a(t, 9, "Skipped rule id '" + rule->getReference() \
                + "' due to a SecMarker: " + *t->getCurrentMarker());

        } else if (rule->isMarker()) {
            rule->evaluate(t);
        } else if (t->m_skip_next > 0) {
            t->m_skip_next--;
            ms_dbg_a(t, 9, "Skipped rule id '" + rule->getReference() \
                + "' due to a `skip' action. Still " + \
                std::to_string(t->m_skip_next) + " to be skipped.");
        } else if (t->m_allowType
            != actions::disruptive::NoneAllowType) {
            ms_dbg_a(t, 9, "Skipped rule id '" + rule->getReference() \
                + "' as request trough the utilization of an `allow' action.");
        } else {
            Rule *base = rule.get();
            RuleWithActions *ruleWithActions = dynamic_cast<RuleWithActions *>(base);
            // FIXME: Those should be treated inside the rule itself
            if (ruleWithActions && m_exceptions.contains(ruleWithActions->m_ruleId)) {
                ms_dbg_a(t, 9, "Skipped rule id '" + rule->getReference() \
                    + "'. Removed by an SecRuleRemove directive.");
                continue;
            }
            bool remove_rule = false;
            if (ruleWithActions && m_exceptions.m_remove_rule_by_msg.empty() == false) {
                for (const auto &z : m_exceptions.m_remove_rule_by_msg) {
                    if (ruleWithActions->containsMsg(z, t) == true) {
                        ms_dbg_a(t, 9, "Skipped rule id '" \
                            + ruleWithActions->getReference() \
                            + "'. Removed by a SecRuleRemoveByMsg directive.");
                        remove_rule = true;
                        break;
                    }
                }
                if (remove_rule) {
                    continue;
                }
            }

            if (ruleWithActions && m_exceptions.m_remove_rule_by_tag.empty() == false) {
                for (const auto &z : m_exceptions.m_remove_rule_by_tag) {
                    if (ruleWithActions->containsTag(z, t) == true) {
                        ms_dbg_a(t, 9, "Skipped rule id '" \
                            + ruleWithActions->getReference() \
                            + "'. Removed by a SecRuleRemoveByTag directive.");
                        remove_rule = true;
                        break;
                    }
                }
                if (remove_rule) {
                    continue;
                }
            }


            if (ruleWithActions) {
                for (const auto &z : t->m_ruleRemoveByTag) {
                    if (ruleWithActions->containsTag(z, t) == true) {
                        ms_dbg_a(t, 9, "Skipped rule id '" \
                            + ruleWithActions->getReference() \
                            + "'. Skipped due to a ruleRemoveByTag action.");
                        remove_rule = true;
                        break;
                    }
                }
                if (remove_rule) {
                    continue;
                }
            }

            rule->evaluate(t);
            cleanMatchedVars(t);
            if (t->m_it.disruptive > 0) {

                ms_dbg_a(t, 8, "Skipping this phase as this " \
                    "request was already intercepted.");
                break;
            }
        }
    }
    return 1;
}


/*
 * Where the last SecMarker of each name is in a phase list, built on first
 * use, so that a load without a skipAfter to check does not scan the set,
 * and a large rule set does not cost a scan per rule.
 */
namespace {
class LastMarkers {
 public:
    explicit LastMarkers(const Rules *rules) : m_rules(rules) { }

    /* whether a SecMarker named label comes after position pos */
    bool after(size_t pos, const std::string &label) {
        if (!m_built) {
            for (size_t j = 0; j < m_rules->size(); j++) {
                const RuleMarker *marker =
                    dynamic_cast<const RuleMarker *>(m_rules->at(j).get());
                if (marker != nullptr) {
                    m_last[marker->getName()] = j;
                }
            }
            m_built = true;
        }
        const auto it = m_last.find(label);
        return it != m_last.end() && it->second > pos;
    }

 private:
    const Rules *m_rules;
    bool m_built = false;
    std::unordered_map<std::string, size_t> m_last;
};
}  // namespace


/*
 * ADR-0016: a skipAfter whose SecMarker does not follow its rule in the
 * configuration skips the rest of the phase. Warn when the configuration
 * loaded so far has no SecMarker of that name after the rule. Markers are
 * inserted into every phase, so the rule's own phase list shows the order;
 * only a SecMarker ends a skip, a rule id does not (ADR-0028), and the name
 * is compared as the marker compares it at run time.
 */
static void warn_skip_after_without_marker(LastMarkers *markers,
    size_t pos, const RuleWithActions *rule, const std::string &label,
    std::ostringstream *err) {
    if (markers->after(pos, label)) {
        return;
    }
    *err << "Warning: rule " << std::to_string(rule->m_ruleId)
        << " has skipAfter:" << label << ", but no SecMarker " << label
        << " follows it in the configuration loaded so far." << std::endl;
}


/* The rule's own skipAfter, and those of its chained rules, which run when
 * the whole chain matches and are reported with the chain starter's id. */
static void warn_skip_after_actions(LastMarkers *markers, size_t pos,
    const RuleWithActions *rule, std::ostringstream *err) {
    for (const RuleWithActions *r = rule; r != nullptr;
        r = r->m_chainedRuleChild.get()) {
        for (const actions::Action *a : r->getActionsRuntimePos()) {
            const actions::SkipAfter *skip =
                dynamic_cast<const actions::SkipAfter *>(a);
            if (skip != nullptr) {
                warn_skip_after_without_marker(markers, pos, rule,
                    skip->getSkipName(), err);
            }
        }
    }
}


/* A skipAfter that SecRuleUpdateActionById in updates adds to the rule. */
static void warn_skip_after_updates(LastMarkers *markers, size_t pos,
    const RuleWithActions *rule, const RulesExceptions &updates,
    std::ostringstream *err) {
    auto range = updates.m_action_pos_update_target_by_id.equal_range(
        static_cast<double>(rule->m_ruleId));
    for (auto it = range.first; it != range.second; ++it) {
        const actions::SkipAfter *skip =
            dynamic_cast<const actions::SkipAfter *>(it->second.get());
        if (skip != nullptr) {
            warn_skip_after_without_marker(markers, pos, rule,
                skip->getSkipName(), err);
        }
    }
}


int RulesSet::merge(Driver *from) {
    int amount_of_rules = 0;
    size_t before[modsecurity::Phases::NUMBER_OF_PHASES];

    for (int i = 0; i < modsecurity::Phases::NUMBER_OF_PHASES; i++) {
        before[i] = m_rulesSetPhases.at(i)->size();
    }

    amount_of_rules = m_rulesSetPhases.append(&from->m_rulesSetPhases,
        &m_parserError);
    if (amount_of_rules < 0) {
        /* a piece that fails to load must not change the set's settings */
        return amount_of_rules;
    }

    /* The rules this piece added, with what SecRuleUpdateActionById in this
     * or an earlier piece adds to them, and the earlier rules this piece
     * updates. m_exceptions holds the earlier pieces' updates only:
     * mergeProperties() below adds this piece's. */
    const bool updates_by_id =
        !from->m_exceptions.m_action_pos_update_target_by_id.empty();
    for (int i = 0; i < modsecurity::Phases::NUMBER_OF_PHASES; i++) {
        const Rules *rules = m_rulesSetPhases.at(i);
        LastMarkers markers(rules);
        /* the earlier rules only matter when this piece updates rules */
        for (size_t j = updates_by_id ? 0 : before[i]; j < rules->size();
            j++) {
            const RuleWithActions *rule =
                dynamic_cast<const RuleWithActions *>(rules->at(j).get());
            if (rule == nullptr) {
                continue;
            }
            if (j >= before[i]) {
                warn_skip_after_actions(&markers, j, rule, &m_parserError);
                warn_skip_after_updates(&markers, j, rule, m_exceptions,
                    &m_parserError);
            }
            warn_skip_after_updates(&markers, j, rule, from->m_exceptions,
                &m_parserError);
        }
    }
    /* Another piece of configuration loaded into this set: what it sets
     * replaces what earlier pieces set. */
    mergeProperties(
        dynamic_cast<RulesSetProperties *>(from),
        dynamic_cast<RulesSetProperties *>(this),
        &m_parserError, true);

    return amount_of_rules;
}


int RulesSet::merge(RulesSet *from) {
    int amount_of_rules = 0;

    amount_of_rules = m_rulesSetPhases.append(&from->m_rulesSetPhases,
        &m_parserError);
    mergeProperties(
        dynamic_cast<RulesSetProperties *>(from),
        dynamic_cast<RulesSetProperties *>(this),
        &m_parserError);

    return amount_of_rules;
}


void RulesSet::debug(int level, const std::string &id,
    const std::string &uri, const std::string &msg) {
    if (m_debugLog != NULL) {
        m_debugLog->write(level, id, uri, msg);
    }
}


void RulesSet::dump() const {
    m_rulesSetPhases.dump();
}


extern "C" RulesSet *msc_create_rules_set(void) {
    return new RulesSet();
}


extern "C" void msc_rules_dump(const RulesSet *rules) {
    rules->dump();
}


extern "C" int msc_rules_merge(RulesSet *rules_dst,
    RulesSet *rules_from, const char **error) {
    int ret = rules_dst->merge(rules_from);
    if (ret < 0) {
        *error = strdup(rules_dst->getParserError().c_str());
    }
    return ret;
}


/*
 * A piece of configuration can load and still be worth a warning (for
 * example a SecDefaultAction that replaces one loaded earlier). The warning
 * text is what the load added to the parser messages; after a successful
 * load it is handed out through error, with a return value of 0 or more,
 * and removed again, so that a later error message does not repeat it.
 * The caller releases it with msc_rules_error_cleanup().
 */
static void load_warnings(RulesSet *rules, size_t before, const char **error) {
    const std::string all = rules->m_parserError.str();
    if (all.size() <= before) {
        return;
    }
    *error = strdup(all.substr(before).c_str());
    rules->m_parserError.str(all.substr(0, before));
    rules->m_parserError.seekp(0, std::ios_base::end);
}


extern "C" int msc_rules_add_remote(RulesSet *rules,
    const char *key, const char *uri, const char **error) {
    const size_t before = rules->m_parserError.str().size();
    int ret = rules->loadRemote(key, uri);
    if (ret < 0) {
        *error = strdup(rules->getParserError().c_str());
    } else {
        load_warnings(rules, before, error);
    }
    return ret;
}


extern "C" int msc_rules_add_file(RulesSet *rules, const char *file,
    const char **error) {
    const size_t before = rules->m_parserError.str().size();
    int ret = rules->loadFromUri(file);
    if (ret < 0) {
        *error = strdup(rules->getParserError().c_str());
    } else {
        load_warnings(rules, before, error);
    }
    return ret;
}


extern "C" int msc_rules_add(RulesSet *rules, const char *plain_rules,
    const char **error) {
    const size_t before = rules->m_parserError.str().size();
    int ret = rules->load(plain_rules);
    if (ret < 0) {
        *error = strdup(rules->getParserError().c_str());
    } else {
        load_warnings(rules, before, error);
    }
    return ret;
}


/**
 * @name    msc_rules_error_cleanup
 * @brief   Deallocates an error message buffer returned by a msc_rules_xxx function.
 *
 * This is a helper function to free the error message buffer allocated
 * by a msc_rules_xxx function.
 *
 * @param error Error message pointer.
 *
 */
extern "C" void msc_rules_error_cleanup(const char *error) {
    free((void*) error);
}


extern "C" int msc_rules_cleanup(RulesSet *rules) {
    delete rules;
    return true;
}


extern "C" void msc_rules_replay_begin(void) {
    utils::replay().active = true;
    utils::replay().refused = nullptr;
}


extern "C" int msc_rules_replay_end(const char **error) {
    utils::replay().active = false;
    if (utils::replay().refused == nullptr) {
        return 0;
    }
    *error = utils::replay().refused;
    return -1;
}


extern "C" int msc_rules_audit_check(RulesSet *rules) {
    return rules->m_auditLog->ready() ? 0 : -1;
}


}  // namespace modsecurity

