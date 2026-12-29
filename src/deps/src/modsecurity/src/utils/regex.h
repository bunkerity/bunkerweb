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
#ifndef WITH_PCRE
#define PCRE2_CODE_UNIT_WIDTH 8
#include <pcre2.h>
#else
#include <pcre.h>
#endif

#include <iostream>
#include <fstream>
#include <string>
#include <list>
#include <vector>

#ifndef SRC_UTILS_REGEX_H_
#define SRC_UTILS_REGEX_H_


namespace modsecurity {
namespace Utils {

#define OVECCOUNT 900

enum class RegexResult {
    Ok,
    ErrorMatchLimit,
    ErrorOther,
};

class SMatch {
 public:
    SMatch() :
	m_match(),
	m_offset(0) { }

    SMatch(const std::string &match, size_t offset) :
	m_match(match),
	m_offset(offset) { }

    const std::string& str() const { return m_match; }
    size_t offset() const { return m_offset; }

 private:
    std::string m_match;
    size_t m_offset;
};

struct SMatchCapture {
    SMatchCapture(size_t group, size_t offset, size_t length) :
	m_group(group),
	m_offset(offset),
	m_length(length) { }

    size_t m_group; // E.g. 0 = full match; 6 = capture group 6
    size_t m_offset; // offset of match within the analyzed string
    size_t m_length;
};

class Regex {
 public:
    explicit Regex(const std::string& pattern_, bool ignoreCase = false,
        bool multiLine = true);
    ~Regex();

    // m_pc and m_pce can't be easily copied
    Regex(const Regex&) = delete;
    Regex& operator=(const Regex&) = delete;

    bool hasError() const {
        return (m_pc == nullptr);
    }
    std::list<SMatch> searchAll(const std::string& s) const;
    RegexResult searchOneMatch(const std::string& s, std::vector<SMatchCapture>& captures, unsigned long match_limit = 0, size_t start_offset = 0) const;
    RegexResult searchGlobal(const std::string& s, std::vector<SMatchCapture>& captures, unsigned long match_limit = 0) const;
    int search(const std::string &s, SMatch *match) const;
    int search(const std::string &s) const;

    const std::string pattern;
 private:
    RegexResult to_regex_result(int pcre_exec_result) const;

#ifndef WITH_PCRE
    pcre2_code *m_pc;
    int m_pcje;
#else
    pcre *m_pc = nullptr;
    pcre_extra *m_pce = nullptr;
#endif
};


/* The verify operators resume a search after the start of a rejected
 * candidate and stop at the first search without a match. Both assume
 * that a search tries every start position in turn. \K (the reported
 * start lies after the attempt position), \G (it anchors at the start
 * of each search, which used to be every byte) and the backtracking
 * control verbs (*COMMIT), (*SKIP), (*PRUNE) and (*THEN) (a search can
 * end early or pass over positions where a later search would match)
 * break the first assumption, so after a rejected candidate such
 * patterns resume one byte after the previous start, as before. A
 * false positive (for example an escaped backslash followed by K) only
 * costs speed. */
static inline bool patternNeedsByteStepping(const std::string& pattern) {
    static const char *const needles[] = {
        "\\K", "\\G", "(*COMMIT", "(*SKIP", "(*PRUNE", "(*THEN"
    };
    for (const char *needle : needles) {
        if (pattern.find(needle) != std::string::npos) {
            return true;
        }
    }
    return false;
}

/* A search without a match proves that no later start position matches
 * either, unless the pattern uses \G or a backtracking control verb (see
 * above). \K only moves the reported start, so a pattern with \K alone
 * can still stop at the first search without a match. */
static inline bool patternNeedsSearchAfterNoMatch(const std::string& pattern) {
    static const char *const needles[] = {
        "\\G", "(*COMMIT", "(*SKIP", "(*PRUNE", "(*THEN"
    };
    for (const char *needle : needles) {
        if (pattern.find(needle) != std::string::npos) {
            return true;
        }
    }
    return false;
}

static inline int regex_search(const std::string& s, SMatch *match, const Regex& regex) {
    return regex.search(s, match);
}


static inline int regex_search(const std::string& s, const Regex& regex) {
    return regex.search(s);
}


}  // namespace Utils
}  // namespace modsecurity

#endif  // SRC_UTILS_REGEX_H_
