/*
 * ModSecurity, http://www.modsecurity.org/
 * Copyright (c) 2015 - 2021 Trustwave Holdings, Inc. (http://www.trustwave.com/)
 *               2024 - 2026 OWASP (https://owasp.org)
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

#include "src/request_body_processor/multipart.h"

#include <time.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <fcntl.h>
#ifndef WIN32
#include <unistd.h>
#else
#include <io.h>
#include "src/compat/msvc.h"
#endif
#include <list>
#include <iostream>
#include <string>
#include <utility>
#include <algorithm>
#include <array>

#include "modsecurity/rules_set.h"
#include "modsecurity/collection/collections.h"
#include "src/utils/string.h"
#include "src/utils/decode.h"


namespace modsecurity {
namespace RequestBodyProcessor {

static const char* mime_charset_special = "!#$%&+-^_`{}~";
static const char* attr_char_special = "!#$&+-.^_`~";

/**
 * Checks the charset label of filename* and its percent-decoded value.
 * The label must be utf-8, iso-8859-1 or us-ascii, matched
 * case-insensitively. Under iso-8859-1 the bytes 0x80-0x9F are not
 * accepted (the WHATWG Encoding Standard reads that label as
 * windows-1252, so backends disagree on them), under us-ascii no byte
 * 0x80 or above is. The value is not converted.
 * Returns 0 if the label and the value are accepted, 1 if the label is
 * not, and 2 if a byte of the value is not.
 */
static int filename_star_charset_check(const std::string &charset,
    const std::string &value) {
    const std::string label = utils::string::tolower(charset);
    unsigned char hi;

    if (label == "utf-8") {
        return 0;
    } else if (label == "iso-8859-1") {
        hi = 0x9f;
    } else if (label == "us-ascii") {
        hi = 0xff;
    } else {
        return 1;
    }

    for (const unsigned char c : value) {
        if (c >= 0x80 && c <= hi) {
            return 2;
        }
    }
    return 0;
}

MultipartPartTmpFile::~MultipartPartTmpFile() {
    /* make sure it is closed first */
    if (m_tmp_file_fd >= 0) {
        Close();
    }

    if (m_tmp_file_created && m_delete) {
        const int unlink_rc = unlink(m_tmp_file_name.c_str());
        if (unlink_rc < 0) {
            ms_dbg_a(m_transaction, 1, "Multipart: Failed to delete file (part) \"" \
                + m_tmp_file_name + "\" because " \
                + std::to_string(errno) +  "(" \
                + strerror(errno) + ")");
        } else {
                ms_dbg_a(m_transaction, 4, "Multipart: file deleted successfully (part) \"" \
                            + m_tmp_file_name + "\"");
        }

    }
}

void MultipartPartTmpFile::Open() {
    time_t tt = time(nullptr);

    struct tm timeinfo;
    localtime_r(&tt, &timeinfo);

    char tstr[std::size("/yyyymmdd-hhmmss")];
    strftime(tstr, std::size(tstr), "/%Y%m%d-%H%M%S", &timeinfo);

    std::string path = m_transaction->m_rules->m_uploadDirectory.m_value;
    path = path + tstr + "-" + m_transaction->m_id;
    path += "-file-XXXXXX";

#ifndef WIN32
    m_tmp_file_fd = mkstemp(path.data());
#else
    _mktemp_s(path.data(), path.length()+1);
    m_tmp_file_fd = _open(path.c_str(), _O_CREAT | _O_EXCL | _O_RDWR);
#endif
    m_tmp_file_name = path;
    m_tmp_file_created = (m_tmp_file_fd != -1);
    ms_dbg_a(m_transaction, 4, "MultipartPartTmpFile: Create filename= " + m_tmp_file_name);

    int mode = m_transaction->m_rules->m_uploadFileMode.m_value;
    if ((m_tmp_file_fd != -1) && (mode != 0)) {
#ifndef WIN32
        if (fchmod(m_tmp_file_fd, mode) == -1) {
#else
        if (_chmod(m_tmp_file_name.c_str(), mode) == -1) {
#endif
            Close();
        }
    }
}

void MultipartPartTmpFile::Close() {
    close(m_tmp_file_fd);
    m_tmp_file_fd = -1;
}


Multipart::Multipart(const std::string &header, Transaction *transaction)
    : m_reqbody_no_files_length(0),
    m_arguments_limit_exceeded(false),
    m_part_headers_name_length(0),
    m_part_headers_limit_exceeded(false),
    m_nfiles(0),
    m_boundary_count(0),
    m_buf{0},
    m_buf_contains_line(0),
    m_bufptr(NULL),
    m_bufleft(0),
    m_buf_offset(0),
    m_boundary_search_matched(0),
    m_boundary_search_line_pos(0),
    m_boundary_search_found(0),
    m_crlf_state(0),
    m_crlf_state_buf_end(0),
    m_mpp(NULL),
    m_mpp_state(0),
    m_mpp_substate_part_data_read(0),
    m_reserve{0},
    m_seen_data(0),
    m_is_complete(0),
    m_flag_error(0),
    m_flag_data_before(0),
    m_flag_data_after(0),
    m_flag_duplicate_part_header(0),
    m_flag_header_folding(0),
    m_flag_boundary_quoted(0),
    m_flag_lf_line(0),
    m_flag_crlf_line(0),
    m_flag_unmatched_boundary(0),
    m_flag_unmatched_boundary_preamble(0),
    m_flag_boundary_whitespace(0),
    m_flag_missing_semicolon(0),
    m_flag_invalid_quoting(0),
    m_flag_invalid_part(0),
    m_flag_invalid_header_folding(0),
    m_flag_file_limit_exceeded(0),
    m_flag_nested_multipart(0),
    m_header(header),
    m_transaction(transaction) { }


Multipart::~Multipart() {
    ms_dbg_a(m_transaction, 4,
        "Multipart: Cleanup started (keep files set to " \
        + RulesSetProperties::configBooleanString(
            m_transaction->m_rules->m_uploadKeepFiles) \
        + ")");

    /* the part being built when the payload ended is not in m_parts */
    if ((m_mpp != nullptr) && (m_mpp->m_type == MULTIPART_FILE)
        && (m_mpp->m_tmp_file) && (m_mpp->m_tmp_file->isValid())) {
        m_mpp->m_tmp_file->Close();
    }

    if (m_transaction->m_rules->m_uploadKeepFiles
        != RulesSetProperties::TrueConfigBoolean) {
        for (MultipartPart *m : m_parts) {
            if ((m->m_type == MULTIPART_FILE) && (m->m_tmp_file)) {
                // only mark for deletion for now; the file should stay on disk until
                // the transaction is complete
                ms_dbg_a(m_transaction, 9, "Multipart: Marking temporary file for deletion: " \
                    + m->m_tmp_file->getFilename());
                m->m_tmp_file->setDelete();
            }

        }

        if ((m_mpp != nullptr) && (m_mpp->m_type == MULTIPART_FILE)
            && (m_mpp->m_tmp_file)) {
            ms_dbg_a(m_transaction, 9, "Multipart: Marking temporary file for deletion: " \
                + m_mpp->m_tmp_file->getFilename());
            m_mpp->m_tmp_file->setDelete();
        }
    }

    while (m_parts.empty() == false) {
        auto *a = m_parts.back();
        m_parts.pop_back();
        delete a;
    }

    if (m_mpp != NULL) {
        delete m_mpp;
        m_mpp = NULL;
    }
}


int Multipart::is_token_char(unsigned char c) {
    /* ENH Is the performance important at all? We could use a table instead. */

    /* CTLs not allowed */
    if ((c <= 32) || (c >= 127)) {
        return 0;
    }

    switch (c) {
        case '(' :
        case ')' :
        case '<' :
        case '>' :
        case '@' :
        case ',' :
        case ';' :
        case ':' :
        case '\\' :
        case '"' :
        case '/' :
        case '[' :
        case ']' :
        case '?' :
        case '=' :
            return 0;
    }

    return 1;
}


int Multipart::boundary_characters_valid(const char *boundary) {
    const auto *p = reinterpret_cast<const unsigned char*>(boundary);
    unsigned char c;

    if (p == NULL) {
        return -1;
    }

    while ((c = *p) != '\0') {
        // Check against allowed list defined in RFC2046 page 22
        if (!(
            ('0' <= c && c <= '9')
            || ('A' <= c && c <= 'Z')
            || ('a' <= c && c <= 'z')
            || (c == ' ' && *(p + 1) != '\0') // space allowed, but not as last character
            || c == '\''
            || c == '('
            || c == ')'
            || c == '+'
            || c == '_'
            || c == ','
            || c == '-'
            || c == '.'
            || c == '/'
            || c == ':'
            || c == '='
            || c == '?'
            )) {
            return 0;
        }
        p++;
    }

    return 1;
}


/**
 * Returns true when the string holds an RFC 2047 encoded-word:
 * "=?" charset "?" ("B" / "b" / "Q" / "q") "?" encoded-text "?=". The
 * charset is any text without "?" (so it may be empty or carry an RFC 2231
 * language, e.g. "utf-8*en"); the encoded-text may be empty.
 */
static bool contains_rfc2047_encoded_word(const std::string &s) {
    /* An encoded-word needs a "?=" after its "?B?" / "?Q?": the last one is
     * enough to know whether one follows.
     */
    const size_t last_end = s.rfind("?=");
    if (last_end == std::string::npos) {
        return false;
    }

    for (size_t p = s.find("=?"); p != std::string::npos;
        p = s.find("=?", p + 1)) {
        const size_t q = s.find('?', p + 2); /* end of the charset */
        if (q == std::string::npos) {
            return false;
        }
        if ((q + 2 < s.size())
            && ((s[q + 1] == 'B') || (s[q + 1] == 'b')
                || (s[q + 1] == 'Q') || (s[q + 1] == 'q'))
            && (s[q + 2] == '?') && (last_end >= q + 3)) {
            return true;
        }
    }

    return false;
}


void Multipart::validate_quotes(const char *data, char quote)  {
    int len;

    if (data == NULL)
        return;

    // if the value was enclosed in double quotes, then we don't care about
    // a single quote character within the name.
    if (quote == '"') {
        return;
    }

    len = strlen(data);

    for (int i = 0;i < len;i++)   {
        if (data[i] == '\'') {
            ms_dbg_a(m_transaction, 9,
                "Multipart: Invalid quoting detected: " \
                + std::string(data) + " length " \
                + std::to_string(len) + " bytes");
            m_flag_invalid_quoting = 1;
        }
    }
}


static bool has_control_byte(const std::string &s) {
    return std::any_of(s.begin(), s.end(), [](unsigned char c) {
        return c < 0x20 || c == 0x7f;
    });
}


void Multipart::boundary_search_init() {
    m_boundary_search_pattern = "--" + m_boundary;
    m_boundary_search_failure.assign(m_boundary_search_pattern.size(), 0);
    size_t k = 0;
    for (size_t i = 1; i < m_boundary_search_pattern.size(); i++) {
        while ((k > 0) && (m_boundary_search_pattern[i]
            != m_boundary_search_pattern[k])) {
            k = m_boundary_search_failure[k - 1];
        }
        if (m_boundary_search_pattern[i] == m_boundary_search_pattern[k]) {
            k++;
        }
        m_boundary_search_failure[i] = k;
    }
    m_boundary_search_matched = 0;
    m_boundary_search_line_pos = 0;
    m_boundary_search_found = 0;
}


void Multipart::boundary_search_feed(char c) {
    if (m_boundary_search_pattern.empty()) {
        return;
    }

    /* the boundary cannot contain a line feed: a new line starts */
    if (c == '\n') {
        m_boundary_search_matched = 0;
        m_boundary_search_line_pos = 0;
        return;
    }

    m_boundary_search_line_pos++;

    while ((m_boundary_search_matched > 0)
        && (c != m_boundary_search_pattern[m_boundary_search_matched])) {
        m_boundary_search_matched =
            m_boundary_search_failure[m_boundary_search_matched - 1];
    }
    if (c == m_boundary_search_pattern[m_boundary_search_matched]) {
        m_boundary_search_matched++;
    }

    if (m_boundary_search_matched == m_boundary_search_pattern.size()) {
        if (m_boundary_search_line_pos == m_boundary_search_pattern.size()) {
            m_boundary_search_found |= BOUNDARY_SEARCH_AT_LINE_START;
        } else {
            m_boundary_search_found |= BOUNDARY_SEARCH_MID_LINE;
        }
        m_boundary_search_matched =
            m_boundary_search_failure[m_boundary_search_matched - 1];
    }
}


const char *contentDispositionErrorMessage(int rc) {
    switch (rc) {
        case CD_ERR_NOT_FORM_DATA:
            return "disposition type is not form-data";
        case CD_ERR_SEMICOLON_EXPECTED:
            return "expected ';' after form-data";
        case CD_ERR_PARAMETER_MISSING:
            return "missing parameter after ';'";
        case CD_ERR_VALUE_MISSING:
            return "parameter has no value";
        case CD_ERR_EQUALS_MISSING:
            return "missing '=' after parameter name";
        case CD_ERR_VALUE_EMPTY:
            return "parameter value is empty";
        case CD_ERR_QUOTE_EMPTY_UNTERMINATED:
            return "end of header after opening quote";
        case CD_ERR_ESCAPE_INCOMPLETE:
            return "backslash at end of quoted value";
        case CD_ERR_UNKNOWN_PARAMETER:
            return "unknown parameter";
        case CD_ERR_SEMICOLON_EXPECTED_AFTER_VALUE:
            return "expected ';' after parameter value";
        case CD_ERR_EQUALS_EXPECTED:
            return "expected '=' after parameter name";
        case CD_ERR_DUPLICATE_NAME:
            return "duplicate name parameter";
        case CD_ERR_QUOTE_UNTERMINATED:
            return "closing quote not found";
        case CD_ERR_FILENAME_STAR_CHARSET:
            return "filename*: missing or invalid charset";
        case CD_ERR_FILENAME_STAR_LANGUAGE:
            return "filename*: invalid language or closing quote not found";
        case CD_ERR_FILENAME_STAR_PCT_ENCODING:
            return "filename*: invalid percent-encoding";
        case CD_ERR_FILENAME_STAR_CHARACTER:
            return "filename*: invalid character";
        case CD_ERR_DUPLICATE_FILENAME:
            return "duplicate filename or filename* parameter";
        case CD_ERR_EXCEPTION:
            return "unexpected exception";
        default:
            return "unknown error";
    }
}


/* RFC 9110 tchar without '*' and '\'': the characters an unquoted name or
 * filename value may hold. Both are RFC 9110 token characters: '*' is left
 * out because RFC 2231 gives it a meaning in a parameter and the backends we
 * measured drop or cut a value that holds it, '\'' because it is a quote
 * character to some backends (validate_quotes() flags it too). Backends that
 * read only these (or that end the value at '{', '}' or '*') see another
 * value or no value at all.
 */
static bool is_unquoted_value_char(unsigned char c) {
    if (('0' <= c && c <= '9') || ('A' <= c && c <= 'Z')
        || ('a' <= c && c <= 'z')) {
        return true;
    }
    return (c != '\0') && (strchr("!#$%&+-.^_`|~", c) != NULL);
}


int Multipart::parse_content_disposition(const char *c_d_value, int offset,
    bool *filename_param_space, bool *name_param_space) {
    const char *p = NULL;
    /* filename* appeared, whatever its value (S001 decision 3) */
    bool filename_star_seen = false;

    /* accept only what we understand */
    if (strncmp(c_d_value, "form-data", 9) != 0) {
        return CD_ERR_NOT_FORM_DATA;
    }

    /* see if there are any other parts to parse */

    p = c_d_value + 9;
    while ((*p == '\t') || (*p == ' ')) p++;
    if (*p == '\0') {
        return 1; /* this is OK */
    }

    if (*p != ';') {
        return CD_ERR_SEMICOLON_EXPECTED;
    }
    p++;

    /* parse the appended parts */

    while (*p != '\0') {
        const char *start = NULL;
        std::string name;
        std::string value;

        /* go over the whitespace */
        while ((*p == '\t') || (*p == ' ')) {
            p++;
        }

        if (*p == '\0') {
            return CD_ERR_PARAMETER_MISSING;
        }

        start = p;
        while ((*p != '\0') && (*p != '=') && (*p != '\t') && (*p != ' ')) {
            p++;
        }

        if (*p == '\0') {
            return CD_ERR_VALUE_MISSING;
        }

        name = std::string(start, (p - start));

        bool space_before_eq = (*p != '=');
        while ((*p == '\t') || (*p == ' ')) {
            p++;
        }

        if (*p == '\0') {
            return CD_ERR_EQUALS_MISSING;
        }

        if (*p != '=') {
            return CD_ERR_EQUALS_EXPECTED;
        }

        p++;

        /* whitespace before or after "=" */
        if (space_before_eq || (*p == '\t') || (*p == ' ')) {
            if ((name == "filename") || (name == "filename*")) {
                *filename_param_space = true;
            } else if (name == "name") {
                *name_param_space = true;
            }
        }

        while ((*p == '\t') || (*p == ' ')) {
            p++;
        }

        if (*p == '\0') {
            return CD_ERR_VALUE_EMPTY;
        }

        char quote = '\0';
        if (name == "filename*") {
            /* filename*=charset'[optional-language]'filename */
            /* Read beyond the charset and the optional language*/
            const char* start_of_charset = p;
            while ((*p != '\0') && (isalnum(static_cast<unsigned char>(*p)) || (strchr(mime_charset_special, *p)))) {
                p++;
            }
            if ((*p != '\'') || (p == start_of_charset)) {
                /* A double quote where the charset should be (e.g. a quoted
                 * filename*="UTF-8''...") is a quoting problem; a missing or
                 * invalid charset alone (e.g. filename*=a.txt) is not.
                 * A single quote is left out on purpose: in this position
                 * it is the delimiter after an empty charset (e.g.
                 * filename*=''a.txt), which is a syntax error, and a
                 * single-quoted value (filename*='UTF-8''a.txt') cannot be
                 * told apart from it here.
                 */
                if (*p == '"') {
                    m_flag_invalid_quoting = 1;
                }
                return CD_ERR_FILENAME_STAR_CHARSET; // Must be at least one legit char before ' for start of language
            }
            m_mpp->m_filename_charset.assign(start_of_charset, (p - start_of_charset));
            m_mpp->m_filename_charsetOffset = offset + ((p - c_d_value) - m_mpp->m_filename_charset.size());
            ms_dbg_a(m_transaction, 4,
                "Multipart: Content-Disposition filename* charset: " \
                + m_mpp->m_filename_charset + ".");
            p++;
            /* Read beyond the charset and the optional language*/
            const char* start_of_language = p;
            /* RFC 8187 allows only an RFC 5646 language tag here (ASCII
             * letters, digits and '-') or nothing. Any other byte, such as
             * a quote, a backslash, ';', '=' or a blank, would let a parser
             * that does not handle filename* split the header differently,
             * so it is treated like a missing closing quote.
             */
            while ((*p != '\0') && (*p != '\'')) {
                if (!(((*p >= 'A') && (*p <= 'Z')) || ((*p >= 'a') && (*p <= 'z'))
                    || ((*p >= '0') && (*p <= '9')) || (*p == '-'))) {
                    m_flag_invalid_quoting = 1;
                    return CD_ERR_FILENAME_STAR_LANGUAGE; // Invalid character in the language
                }
                p++;
            }
            if (*p != '\'') {
                m_flag_invalid_quoting = 1;
                return CD_ERR_FILENAME_STAR_LANGUAGE; // Single quote for end-of-language not found
            }
            m_mpp->m_filename_language.assign(start_of_language, (p - start_of_language));
            m_mpp->m_filename_languageOffset = offset + ((p - c_d_value) - m_mpp->m_filename_language.size());
            ms_dbg_a(m_transaction, 4,
                "Multipart: Content-Disposition filename* language: " \
                + m_mpp->m_filename_language + ".");
            p++;

            /* Now read what should be the actual filename */
            const char* start_of_filename = p;
            while ((*p != '\0') && (*p != ';')) {
                if (*p == '%') {
                    if ((*(p+1) == '\0') || (*(p+2) == '\0') || (!isxdigit(static_cast<unsigned char>(*(p+1)))) || (!isxdigit(static_cast<unsigned char>(*(p+2))))) {
                        return CD_ERR_FILENAME_STAR_PCT_ENCODING;
                    }
                    p += 3;
                } else if (isalnum(static_cast<unsigned char>(*p)) || strchr(attr_char_special, *p)) {
                    p++;
                } else {
                    /* a quote in the value, e.g. filename*=UTF-8''"a.txt" */
                    if ((*p == '"') || (*p == '\'')) {
                        m_flag_invalid_quoting = 1;
                    }
                    return CD_ERR_FILENAME_STAR_CHARACTER;
                }
            }
            value.assign(start_of_filename, p - start_of_filename);
        } else if ((*p == '"') || (*p == '\'')) {
            /* Accept both quotes as some backends will accept them, but
             * technically "'" is invalid and so flag_invalid_quoting is
             * set so the user can deal with it in the rules if they so wish.
             */
            quote = *p; // remember which quote character was used for the value

            if (quote == '\'') {
                m_flag_invalid_quoting = 1;
            }

            p++;
            if (*p == '\0') {
                m_flag_invalid_quoting = 1;
                return CD_ERR_QUOTE_EMPTY_UNTERMINATED; /* nothing after the opening quote */
            }

            while (*p != '\0') {
                if (*p == '\\') {
                    /* Backends disagree on a backslash in a quoted field
                     * name (some unescape it, some keep it, some drop it),
                     * so each of them can read another name. Browsers send
                     * one only when the form's field name holds one.
                     */
                    if (name == "name") {
                        m_flag_invalid_quoting = 1;
                        ms_dbg_a(m_transaction, 9,
                            "Multipart: Invalid quoting detected: " \
                            "backslash in a quoted name");
                    }
                    if (*(p + 1) == '\0') {
                        /* improper escaping */
                        m_flag_invalid_quoting = 1;
                        return CD_ERR_ESCAPE_INCOMPLETE;
                    }
                    /* only quote and \ can be escaped */
                    if ((*(p + 1) == quote) || (*(p + 1) == '\\')) {
                        p++;
                    } else {
                        /* improper escaping */

                        /* We allow for now because IE sends
                         * improperly escaped content and there's
                         * nothing we can do about it.
                         *
                         * return -9;
                         */
                    }
                } else if (*p == quote) {
                    break;
                }

                value.append((p++), 1);
            }

            if (*p == quote) {
                p++; /* go over the quote at the end */
            } else {
                m_flag_invalid_quoting = 1;
                return CD_ERR_QUOTE_UNTERMINATED; /* closing quote not found */
            }

        } else {
            /* not quoted */

            start = p;
            while ((*p != '\0') && (is_token_char(*p))) {
                p++;
            }
            value.assign(start, p - start);

            if ((name == "name") || (name == "filename")) {
                for (const unsigned char c : value) {
                    if (!is_unquoted_value_char(c)) {
                        ms_dbg_a(m_transaction, 9,
                            "Multipart: Invalid quoting detected: " \
                            "unquoted " + name + " value with a " \
                            "character that needs quoting: " + value);
                        m_flag_invalid_quoting = 1;
                        break;
                    }
                }
            }
        }

        /* evaluate part */
        if (name == "name") {
            validate_quotes(value.c_str(), quote);

            /* RFC 2047 does not allow an encoded-word in a quoted string,
             * but some backends decode one in a field name and read
             * another name than the rules see. The file name is not
             * checked: .NET sends a non-ASCII file name that way. An
             * unquoted value ends at "=" or "?", and the header is
             * rejected below.
             */
            if ((quote != '\0') && contains_rfc2047_encoded_word(value)) {
                m_flag_invalid_quoting = 1;
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Warning: RFC 2047 encoded-word in a " \
                    "quoted Content-Disposition name: " + value + ".");
            }

            /* a duplicate name rejects the header: check for it before
             * the value is added to MULTIPART_NAME */
            if (m_mpp->m_hasName) {
                m_flag_duplicate_part_header = 1;
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Warning: Duplicate Content-Disposition " \
                    "name: " + value + ". Previously: " + m_mpp->m_name + "");
                return CD_ERR_DUPLICATE_NAME;
            }

            m_transaction->m_variableMultipartName.set(value, value,
                offset + ((p - c_d_value) - value.size()));

            m_mpp->m_hasName = true;
            m_mpp->m_name.assign(value);
            m_mpp->m_nameOffset = offset + ((p - c_d_value) - value.size());
            ms_dbg_a(m_transaction, 9,
                "Multipart: Content-Disposition name: " + value + ".");
        } else if (name == "filename") {
            // here we set up the 'm_filename'
            // only if it's not set up already (and not the m_filenameStar)
            if (m_mpp->m_hasFilename) {
                m_flag_duplicate_part_header = 1;
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Warning: Duplicate Content-Disposition " \
                    "filename: " + value + ".");
                return CD_ERR_DUPLICATE_FILENAME;
            }
            else {
                validate_quotes(value.c_str(), quote);
                m_mpp->m_hasFilename = true;
                m_mpp->m_filename.assign(value);
                m_mpp->m_filenameOffset = offset + ((p - c_d_value) - value.size());

                ms_dbg_a(m_transaction, 9,
                    "Multipart: Content-Disposition filename: " + value + ".");
            }
        } else if (name == "filename*") {
            // here we set up the 'm_filenameStar'
            // only if it's not set up already (and not the m_filename)
            if (m_mpp->m_hasFilenameStar) {
                m_flag_duplicate_part_header = 1;
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Warning: Duplicate Content-Disposition " \
                    "filename*: " + value + ".");
                return CD_ERR_DUPLICATE_FILENAME;
            }
            filename_star_seen = true;

            int invalid_count;
            std::string decoded_value = value;
            utils::urldecode_nonstrict_inplace_ext(decoded_value, false, invalid_count);
            const int charset_check = filename_star_charset_check(
                m_mpp->m_filename_charset, decoded_value);
            if (charset_check != 0) {
                m_flag_invalid_part = 1;
                ms_dbg_a(m_transaction, 4, (charset_check == 1
                    ? "Multipart: Warning: filename* charset not allowed: "
                    : "Multipart: Warning: filename* byte not allowed "
                      "under charset ") + m_mpp->m_filename_charset + ".");
            }
            if (invalid_count > 0) {
                m_flag_invalid_part = 1;
            }
            m_mpp->m_hasFilenameStar = true;
            m_mpp->m_filenameStar.assign(decoded_value);
            m_mpp->m_filenameStarOffset = offset + ((p - c_d_value) - value.size());
            ms_dbg_a(m_transaction, 9,
                "Multipart: Content-Disposition filename*: " + decoded_value + ".");
        } else {
            return CD_ERR_UNKNOWN_PARAMETER;
        }

        if (*p != '\0') {
            /* Whitespace after an unquoted name value: parsers that read
             * the value up to the next ';' keep the whitespace in the name
             * (name=id ; ... becomes "id ").
             */
            if ((name == "name") && (quote == '\0')
                && ((*p == '\t') || (*p == ' '))) {
                ms_dbg_a(m_transaction, 9,
                    "Multipart: Invalid quoting detected: " \
                    "whitespace after the unquoted name value");
                m_flag_invalid_quoting = 1;
            }

            /* A name or filename value that ends the header with whitespace
             * or a ';' (and whitespace): some backends expect the value to
             * end the header or to be followed by "; ", and read the part
             * otherwise (for example as a form field).
             */
            if ((name == "name") || (name == "filename")) {
                const char *q = p;
                while ((*q == '\t') || (*q == ' ')) {
                    q++;
                }
                if (*q == ';') {
                    q++;
                    while ((*q == '\t') || (*q == ' ')) {
                        q++;
                    }
                }
                if (*q == '\0') {
                    ms_dbg_a(m_transaction, 9,
                        "Multipart: Invalid quoting detected: " \
                        "whitespace or ';' after the last " + name \
                        + " value");
                    m_flag_invalid_quoting = 1;
                } else if ((name == "filename") && !((*p == ';')
                    && (*(p + 1) == ' '))) {
                    /* Another parameter follows the filename value: only
                     * "; " lets every backend see the end of the value
                     * (a tab after the ';' is not enough for some).
                     */
                    ms_dbg_a(m_transaction, 9,
                        "Multipart: Invalid quoting detected: " \
                        "filename value not followed by \"; \"");
                    m_flag_invalid_quoting = 1;
                }
            }

            while ((*p == '\t') || (*p == ' ')) {
                p++;
            }

            /* the next character must be a zero or a semi-colon */
            if (*p == '\0') {
                // Just let the 'while' condition end the loop
            } else {
                if (*p != ';') {
                    p--;
                    /* A quote is a quoting problem both before the bad
                     * character (a quoted value followed by more data, e.g.
                     * name="a"b) and as the bad character itself (a quote
                     * after an unquoted value or after whitespace, e.g.
                     * name=a"b" or name="a" 'b').
                     */
                    if (*p == '\'' || *p == '\"'
                        || p[1] == '\'' || p[1] == '\"') {
                        ms_dbg_a(m_transaction, 9,
                            "Multipart: Invalid quoting detected: " \
                            + std::string(p) + " length " \
                            + std::to_string(strlen(p)) + " bytes");
                        m_flag_invalid_quoting = 1;
                    }
                    /* p++; */
                    return CD_ERR_SEMICOLON_EXPECTED_AFTER_VALUE;
                }
                p++; /* move over the semi-colon */
            }
        }

        /* loop will stop when (*p == '\0') */
    }

    /* RFC 7578 (4.2) does not allow filename* in multipart/form-data, and
     * backends which only know filename= (PHP, python-multipart, ...)
     * treat a part that carries filename* alone as an ordinary form
     * field. Such a part is parsed as a form field here too (see
     * process_part_header()), and flagged so that MULTIPART_STRICT_ERROR
     * can catch it. A filename* counts whatever its value, so an empty
     * one (filename*=utf-8'') is flagged too.
     */
    if (filename_star_seen && m_mpp->m_filename.empty()) {
        m_flag_invalid_part = 1;
        /* Log the part name, not the decoded filename* value: that
         * one can hold CR/LF (%0d%0a). The name comes from the header
         * line, which ends at LF; a bare CR can still be in it.
         */
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: filename* without a non-empty " \
            "filename in Content-Disposition, part \"" \
            + m_mpp->m_name + "\".");
    }

    // A part can carry both filename and filename*. Backends disagree on
    // which one they use (PHP takes filename, RFC 2231 decoders take
    // filename*), so expose both, and set TX:MSC_MULTIPART_FILENAME_MISMATCH
    // when they differ. The flag is not part of MULTIPART_STRICT_ERROR; rule
    // 200005 in modsecurity.conf-recommended blocks on it.
    if (m_mpp->m_hasFilenameStar && m_mpp->m_hasFilename
        && m_mpp->m_filenameStar != m_mpp->m_filename) {
        m_transaction->m_collections.m_tx_collection->storeOrUpdateFirst(
            "MSC_MULTIPART_FILENAME_MISMATCH", "1");
        // The values themselves are logged at level 9 above.
        ms_dbg_a(m_transaction, 4, "Multipart: Warning: filename and " \
            "filename* differ in part \"" + m_mpp->m_name + "\". Set " \
            "TX.MSC_MULTIPART_FILENAME_MISMATCH to 1.");
        m_transaction->m_variableMultipartFileName.set(m_mpp->m_name,
            m_mpp->m_filename, m_mpp->m_filenameOffset);
    }
    // Strict: an empty filename* next to a non-empty filename, or a control
    // byte in either value, is an invalid part.
    if ((m_mpp->m_hasFilenameStar && m_mpp->m_filenameStar.empty()
            && !m_mpp->m_filename.empty())
        || has_control_byte(m_mpp->m_filename)
        || has_control_byte(m_mpp->m_filenameStar)) {
        m_flag_invalid_part = 1;
        ms_dbg_a(m_transaction, 4, "Multipart: Warning: empty filename* " \
            "or control byte in filename/filename* of part \"" \
            + m_mpp->m_name + "\".");
    }
    if (!m_mpp->m_filenameStar.empty()) {
        m_transaction->m_variableMultipartFileName.set(m_mpp->m_name, m_mpp->m_filenameStar, \
            m_mpp->m_filenameStarOffset);

        if (!m_mpp->m_filename_charset.empty()) {
            m_transaction->m_variableMultipartFileNameCharset.set(m_mpp->m_name, m_mpp->m_filename_charset, \
                m_mpp->m_filename_charsetOffset);
        }
        if (!m_mpp->m_filename_language.empty()) {
            m_transaction->m_variableMultipartFileNameLanguage.set(m_mpp->m_name, m_mpp->m_filename_language, \
                m_mpp->m_filename_languageOffset);
        }
    }
    else if (!m_mpp->m_filename.empty()) {
        m_transaction->m_variableMultipartFileName.set(m_mpp->m_name, m_mpp->m_filename, \
            m_mpp->m_filenameOffset);
    }

    return 1;
}


int Multipart::process_part_data(std::string *error, size_t offset) {
    char *p = m_buf + (MULTIPART_BUF_SIZE - m_bufleft);
    char localreserve[2] = { '\0', '\0' }; /* initialized to quiet warning */
    int bytes_reserved = 0;

    m_mpp_substate_part_data_read = 1;

    /* Preserve some bytes for later. */
    if (((MULTIPART_BUF_SIZE - m_bufleft) >= 1) && (*(p - 1) == '\n')) {
        if (((MULTIPART_BUF_SIZE - m_bufleft) >= 2) && (*(p - 2) == '\r')) {
            /* Two bytes. */
            bytes_reserved = 2;
            localreserve[0] = *(p - 2);
            localreserve[1] = *(p - 1);
            m_bufleft += 2;
            *(p - 2) = 0;
        } else {
            /* Only one byte. */
            bytes_reserved = 1;
            localreserve[0] = *(p - 1);
            localreserve[1] = 0;
            m_bufleft += 1;
            *(p - 1) = 0;
        }
    }

    /* add data to the part we are building */
    if (m_mpp->m_type == MULTIPART_FILE) {
        bool extract = m_transaction->m_rules->m_uploadKeepFiles \
            == RulesSetProperties::TrueConfigBoolean \
            || m_transaction->m_rules->m_tmpSaveUploadedFiles \
            == RulesSetProperties::TrueConfigBoolean;

        /* remember where we started */
        if (m_mpp->m_length == 0) {
            m_mpp->m_offset = m_buf_offset;
        }

        /* check if the file limit has been reached */
        if (extract && m_transaction->m_rules->m_uploadFileLimit.m_value
            && (m_nfiles >=
                m_transaction->m_rules->m_uploadFileLimit.m_value)) {
            if (m_flag_file_limit_exceeded == 0) {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Upload file limit exceeded " \
                    + std::to_string(
                        m_transaction->m_rules->m_uploadFileLimit.m_value) \
                    + ". Use SecUploadFileLimit to change the limit.");
               error->assign("Multipart: Upload file limit exceeded " \
                + std::to_string(
                    m_transaction->m_rules->m_uploadFileLimit.m_value) \
                + ". Use SecUploadFileLimit to change the limit.");
                m_flag_file_limit_exceeded = 1;
            }
            extract = 0;
        }
        /* only store individual files on disk if we are going
         * to keep them or if we need to have them approved later
         */
        if (extract) {
            /* first create a temporary file if we don't have it already */
            if (!m_mpp->m_tmp_file || !m_mpp->m_tmp_file->isValid()) {
                m_mpp->m_tmp_file = std::make_shared<RequestBodyProcessor::MultipartPartTmpFile>(m_transaction);
                m_transaction->m_multipartPartTmpFiles.push_back(m_mpp->m_tmp_file);
                m_mpp->m_tmp_file->Open();

                /* do we have an opened file? */
                if (m_mpp->m_tmp_file->getFd() < 0) {
                    ms_dbg_a(m_transaction, 1,
                        "Multipart: Failed to create file: " \
                        + m_mpp->m_tmp_file->getFilename());
                    error->assign("Multipart: Failed to create file: " \
                        + m_mpp->m_tmp_file->getFilename());
                    return -1;
                }
                /* keep track of the files count */

                m_nfiles++;

                std::array<char, 16> mode{};
                snprintf(mode.data(), mode.size(), "0%o", m_transaction->m_rules->m_uploadFileMode.m_value);
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Created temporary file " \
                    + std::to_string(m_nfiles) + " (mode " + mode.data() + "): " \
                    + m_mpp->m_tmp_file->getFilename());
            }

            /* write the reserve first */
            if (m_reserve[0] != 0) {
                if (write(m_mpp->m_tmp_file->getFd(), &m_reserve[1], m_reserve[0])
                    != m_reserve[0]) {
                    ms_dbg_a(m_transaction, 1,
                        "Multipart: writing to \"" \
                        + m_mpp->m_tmp_file->getFilename() + "\" failed");
                    error->assign("Multipart: writing to \"" \
                        + m_mpp->m_tmp_file->getFilename() + "\" failed");
                    return -1;
                }

                /* FILES_TMP_CONTENT holds the bytes written to the file */
                m_mpp->m_value.append(&m_reserve[1], m_reserve[0]);

                m_mpp->m_tmp_file_size.first += m_reserve[0];
                if (m_mpp->m_tmp_file_size.second == 0) {
                    m_mpp->m_tmp_file_size.second = offset \
                        - m_mpp->m_tmp_file_size.first;
                }
                m_mpp->m_length += m_reserve[0];
            }

            /* write data to the file */

            if (write(m_mpp->m_tmp_file->getFd(), m_buf,
                MULTIPART_BUF_SIZE - m_bufleft)
                != (MULTIPART_BUF_SIZE - m_bufleft)) {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: writing to \"" \
                    + m_mpp->m_tmp_file->getFilename() + "\" failed");
                error->assign("Multipart: writing to \"" \
                    + m_mpp->m_tmp_file->getFilename() + "\" failed");
                return -1;
            }

            m_mpp->m_value.append(std::string(m_buf,
                    MULTIPART_BUF_SIZE - m_bufleft));
            m_mpp->m_valueOffset = offset - (MULTIPART_BUF_SIZE - m_bufleft);

            m_mpp->m_tmp_file_size.first += (MULTIPART_BUF_SIZE - m_bufleft);
            if (m_mpp->m_tmp_file_size.second == 0) {
                m_mpp->m_tmp_file_size.second = offset \
                    - m_mpp->m_tmp_file_size.first;
            }

            m_mpp->m_length += (MULTIPART_BUF_SIZE - m_bufleft);
        } else {
            /* just keep track of the file size */
            m_mpp->m_tmp_file_size.first += (MULTIPART_BUF_SIZE - m_bufleft) \
                + m_reserve[0];
            if (m_mpp->m_tmp_file_size.second == 0) {
                m_mpp->m_tmp_file_size.second = offset \
                    - m_mpp->m_tmp_file_size.first;
            }

            m_mpp->m_length += (MULTIPART_BUF_SIZE - m_bufleft) + m_reserve[0];
        }
    } else if (m_mpp->m_type == MULTIPART_FORMDATA) {
        std::string d;

        /* The buffer contains data so increase the data length counter. */
        m_reqbody_no_files_length += (MULTIPART_BUF_SIZE - m_bufleft) \
            + m_reserve[0];

        /* add this part to the list of parts */

        /* remember where we started */
        if (m_mpp->m_length == 0) {
            m_mpp->m_offset = m_buf_offset;
        }

        if (m_reserve[0] != 0) {
            d.assign(&(m_reserve[1]), m_reserve[0]);
            d.append(m_buf, MULTIPART_BUF_SIZE - m_bufleft);

            m_mpp->m_length += d.size();
        } else {
            d.assign(m_buf, MULTIPART_BUF_SIZE - m_bufleft);
            m_mpp->m_length += d.size();
        }

        m_mpp->m_value_parts.push_back(std::make_pair(d, m_buf_offset));

        ms_dbg_a(m_transaction, 9,
            "Multipart: Added data to variable: " + d);
    } else {
        ms_dbg_a(m_transaction, 1,
            "Multipart: unknown part type: " \
            + std::to_string(m_mpp->m_type));

        error->assign("Multipart: unknown part type: " \
            + std::to_string(m_mpp->m_type));
        return -1;
    }

    /* store the reserved bytes to the multipart
     * context so that they don't get lost
     */
    if (bytes_reserved) {
        m_reserve[0] = bytes_reserved;
        m_reserve[1] = localreserve[0];
        m_reserve[2] = localreserve[1];
        m_buf_offset += bytes_reserved;
    } else {
        m_buf_offset -= m_reserve[0];
        m_reserve[0] = 0;
    }

    return 1;
}


int Multipart::process_part_header(std::string *error, int offset) {
    int i, len;

    /* Check for nul bytes. */
    len = MULTIPART_BUF_SIZE - m_bufleft;
    int len_without_termination = len - 1;
    for (i = 0; i < len; i++) {
        if (m_buf[i] == '\0') {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Nul byte in part headers.");

            error->assign("Multipart: Nul byte in part headers.");
            return -1;
        }
    }

    i = 0;
    /* The buffer is data so increase the data length counter. */
    m_reqbody_no_files_length += (MULTIPART_BUF_SIZE - m_bufleft);

    if (len > 1) {
        if (m_buf[len - 2] == '\r') {
            m_flag_crlf_line = 1;
            len_without_termination--;
        } else {
            m_flag_lf_line = 1;
        }
    } else {
        m_flag_lf_line = 1;
    }

    /* A CR is allowed only in the CRLF that ends the line. Backends that
     * end a header line at a bare CR read the part headers differently.
     */
    if ((len_without_termination > 0)
        && (memchr(m_buf, '\r', len_without_termination) != NULL)) {
        m_flag_invalid_part = 1;
        ms_dbg_a(m_transaction, 4, "Multipart: Warning: CR not followed " \
            "by LF in a part header line.");
    }

    /* Is this an empty line? */
    if (((m_buf[0] == '\r') && (m_buf[1] == '\n') && (m_buf[2] == '\0'))
        || ((m_buf[0] == '\n') && (m_buf[1] == '\0'))) { /* Empty line. */
        std::string header_value("");
        int rc;

        /* record the previous completed header */
        if (!m_mpp->m_last_header_line.empty()) {
            m_mpp->m_header_lines.push_back(std::make_pair(
                offset-m_mpp->m_last_header_line.length(), m_mpp->m_last_header_line));
            m_mpp->m_last_header_line.assign("");
        }

        if (m_mpp->m_headers.count("Content-Disposition") == 0) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Part missing Content-Disposition header.");

            error->assign("Multipart: Part missing " \
                "Content-Disposition header.");
            return -1;
        }
        header_value = m_mpp->m_headers.at("Content-Disposition").second;

        bool filename_param_space = false;
        bool name_param_space = false;
        try {
            rc = parse_content_disposition(header_value.c_str(),
                m_mpp->m_headers.at("Content-Disposition").first,
                &filename_param_space, &name_param_space);
        } catch (...) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Unexpected error parsing Content-Disposition header.");
            rc = CD_ERR_EXCEPTION;
        }
        if (rc < 0) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Invalid Content-Disposition header ("
                + std::to_string(rc) + "): " + contentDispositionErrorMessage(rc)
                + ": " + header_value);

            error->assign("Multipart: Invalid Content-Disposition header ("
                + std::to_string(rc) + "): " + contentDispositionErrorMessage(rc)
                + ": " + header_value);
            return -1;
        }

        if (m_mpp->m_name.empty()) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Content-Disposition header missing " \
                "name field.");

            error->assign("Multipart: Content-Disposition header missing " \
                "name field.");

            return -1;
        }

        /* Some parsers use crude methods to extract the name and filename
         * values from the C-D header. We need to check for the case where they
         * didn't understand C-D but we did: whitespace before or after the
         * "=" of "filename", "filename*" or "name". Each parameter is checked
         * on its own, so the presence of the other one (or of "filename="
         * somewhere else in the header, e.g. inside the name value) does not
         * hide it.
         */
        if (filename_param_space) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Invalid Content-Disposition " \
                "header (filename).");

            error->assign("Multipart: Invalid Content-Disposition " \
                "header (filename).");
            return -1;
        }

        if (name_param_space) {
            ms_dbg_a(m_transaction, 1,
                "Multipart: Invalid Content-Disposition " \
                "header (name).");

            error->assign("Multipart: Invalid Content-Disposition " \
                "header (name).");
            return -1;
        }

        /* Only a non-empty filename parameter makes a part a file. filename* alone
         * (already flagged as an invalid part) is not enough: backends
         * which only know filename= read such a part as a form field, so
         * it has to reach ARGS too.
         */
        if (!m_mpp->m_filename.empty()) {
            m_mpp->m_type = MULTIPART_FILE;
        } else {
            m_mpp->m_type = MULTIPART_FORMDATA;
        }

        /* A part that declares a multipart media type of its own holds a
         * nested multipart body. It is not parsed (at any depth), so the
         * files inside it never reach FILES, while some backends unpack
         * them, whatever the part's filename says. Report every such
         * part; its body is still passed on as an opaque value (ARGS, or
         * FILES for a file part), and its headers to
         * MULTIPART_PART_HEADERS.
         * MULTIPART_INVALID_PART makes the reason visible in the message
         * of the recommended strict-validation rule.
         *
         * This also rejects an ordinary saved web page (.mht), which is
         * uploaded as a file part with multipart/related; a site that
         * accepts such uploads needs an exception.
         */
        if (m_mpp->m_headers.count("Content-Type") > 0) {
            const std::string &part_ct =
                m_mpp->m_headers.at("Content-Type").second;
            /* Skip every leading byte up to 0x20 and every leading byte
             * from 0x80 up: backends trim control characters and
             * (Unicode) white space from a header value before they read
             * the media type.
             */
            size_t ct_start = 0;
            while (ct_start < part_ct.size()
                && (static_cast<unsigned char>(part_ct[ct_start]) <= 0x20
                    || static_cast<unsigned char>(part_ct[ct_start])
                        >= 0x80)) {
                ct_start++;
            }
            /* A multipart media type, matched case-insensitively:
             * "multipart" followed by '/', by ';', by a skipped byte or
             * by the end of the value (a bare "multipart"). If the
             * first 9 bytes match, media_type[9] exists: it is the next
             * byte or the terminating NUL.
             */
            const unsigned char *media_type =
                reinterpret_cast<const unsigned char *>(part_ct.c_str())
                + ct_start;
            if ((strncasecmp(reinterpret_cast<const char *>(media_type),
                    "multipart", 9) == 0)
                && ((media_type[9] == '/') || (media_type[9] == ';')
                    || (media_type[9] <= 0x20)
                    || (media_type[9] >= 0x80))) {
                // cppcheck-suppress unreadVariable ; read by ms_dbg_a(), which is empty with NO_LOGS
                std::string msg("Multipart: Invalid part (nested " \
                    "multipart body is not inspected): name \""
                    + utils::string::toHexIfNeeded(m_mpp->m_name, true)
                    + "\", Content-Type: "
                    + utils::string::toHexIfNeeded(part_ct, true));
                if (m_flag_nested_multipart == 0) {
                    ms_dbg_a(m_transaction, 3, msg);
                } else {
                    ms_dbg_a(m_transaction, 4, msg);
                }
                m_flag_nested_multipart = 1;
                m_flag_invalid_part = 1;
            }
        }

        m_mpp_state = 1;
        m_mpp_substate_part_data_read = 0;
        m_mpp->m_last_header_name.assign("");
    } else {  /* Header line. */
        if (isspace(m_buf[0])) {
            std::string header_value;
            char *data;
            std::string new_value;

            /* header folding, add data to the header we are building */
            m_flag_header_folding = 1;

            /* RFC-2557 states header folding is SP / HTAB, but PHP and
             * perhaps others will take any whitespace.  So, we accept,
             * but with a flag set.
             */
            if ((m_buf[0] != '\t') && (m_buf[0] != ' ')) {
                m_flag_invalid_header_folding = 1;
            }

            if (m_mpp->m_last_header_name.empty()) {
                /* we are not building a header at this moment */
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Invalid part header (folding error).");

                error->assign("Multipart: Invalid part header " \
                    "(folding error).");
                return -1;
            }

            /* locate the beginning of data */
            data = m_buf;
            while (isspace(*data)) {
                /* Flag invalid header folding if an invalid RFC-2557
                 * character is used anywhere in the folding prefix.
                 */
                if ((*data != '\t') && (*data != ' ')) {
                    m_flag_invalid_header_folding = 1;
                }
                data++;
                i++;
            }

            new_value = std::string(data);
            utils::string::chomp(new_value);

            /* update the header value in the table */
            header_value = m_mpp->m_headers.at(
                m_mpp->m_last_header_name).second;
            new_value = header_value + " " +  new_value;
            m_mpp->m_headers.at(m_mpp->m_last_header_name).second = new_value;

            ms_dbg_a(m_transaction, 9,
                "Multipart: Continued folder header \"" \
                + m_mpp->m_last_header_name + "\" with \"" \
                + std::string(data) + "\"");

            if (new_value.size() > MULTIPART_BUF_SIZE) {
                ms_dbg_a(m_transaction, 1, "Multipart: Part header too long.");

                error->assign("Multipart: Part header too long.");
                return -1;
            }

            m_mpp->m_last_header_line = m_mpp->m_last_header_name + ": " + new_value;
        } else {
            char *data;
            std::string header_value;
            std::string header_name;
            /* new header */

            /* record the previous completed header */
            if (!m_mpp->m_last_header_line.empty()) {
                m_mpp->m_header_lines.push_back(std::make_pair(
                    offset-m_mpp->m_last_header_line.length(), m_mpp->m_last_header_line));
                m_mpp->m_last_header_line.assign("");
            }

            data = m_buf;
            while ((*data != ':') && (*data != '\0')) {
                data++;
                i++;
            }
            if (*data == '\0') {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Invalid part header (colon missing): " \
                    + std::string(m_buf));

                error->assign("Multipart: Invalid part header " \
                    "(colon missing): " + std::string(m_buf));
                return -1;
            }

            /* extract header name */
            header_name = std::string(m_buf, data - m_buf);
            if (data == m_buf) {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Invalid part header " \
                    "(header name missing).");

                error->assign("Multipart: Invalid part header " \
                    "(header name missing).");
                 return -1;
            }

            /* check if multipart header contains any invalid characters */
            // replaced the following code with std::any_of to avoid issues with signed char
            // and to avoid cppcheck warning:
            if (std::any_of(header_name.begin(), header_name.end(), [](unsigned char ch) { return ch < 33 || ch > 126; })) {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Invalid part header (contains invalid character).");
                error->assign("Multipart: Invalid part header (contains invalid character).");
                return -1;
            }

            /* extract the value value */
            data++;
            i++;
            while ((*data == '\t') || (*data == ' ')) {
                data++;
                i++;
            }
            header_value = std::string(data);
            utils::string::chomp(header_value);

            /* error if the name already exists */
            if (m_mpp->m_headers.count(header_name) > 0) {
                m_flag_duplicate_part_header = 1;
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Duplicate part header: " \
                    + header_name + ".");
                error->assign("Multipart: Duplicate part header: " \
                    + header_name + ".");
                return -1;
            }

            m_mpp->m_last_header_name.assign(header_name);


            m_mpp->m_headers.emplace(
                std::string(header_name), std::make_pair(offset - len + i,
                    std::string(header_value)));

            ms_dbg_a(m_transaction, 9,
                "Multipart: Added part header \"" + header_name \
                + "\" \"" + header_value + "\".");
            if (len_without_termination > 0) {
                m_mpp->m_last_header_line.assign(m_buf, len_without_termination);
            } else {
                m_mpp->m_last_header_line.assign("");
            }
        }
    }

    return 1;
}


int Multipart::process_boundary(int last_part) {
    /* if there was a part being built finish it */
    if (m_mpp != NULL) {
        /* record all the part header lines from the part into the transaction collection */
        const auto &noFilesLimitConfig =
            m_transaction->m_rules->m_requestBodyNoFilesLimit;
        /* Without SecRequestBodyNoFilesLimit the other no-files data has
         * no limit, as before; only the name copies are bounded then, on
         * their own, by kRequestBodyNoFilesDefaultLimit.
         */
        const uint64_t noFilesLimit = noFilesLimitConfig.m_set
            ? noFilesLimitConfig.m_value : kRequestBodyNoFilesDefaultLimit;
        size_t &counted = noFilesLimitConfig.m_set
            ? m_reqbody_no_files_length : m_part_headers_name_length;
        for (const auto& header_line : m_mpp->m_header_lines) {
            /* Every entry stores its own copy of the part name. The header
             * line itself was already counted as body data (see
             * process_part_header()), but the name copies were not, so they
             * count against SecRequestBodyNoFilesLimit too (or, without it,
             * on their own against kRequestBodyNoFilesDefaultLimit). Once
             * the limit is exceeded the request body is in error (see
             * Transaction::processRequestBody()), and no more lines are
             * stored.
             */
            if (counted > noFilesLimit) {
                break;
            }
            counted += m_mpp->m_name.size();
            if (counted > noFilesLimit) {
                m_part_headers_limit_exceeded = !noFilesLimitConfig.m_set;
                ms_dbg_a(m_transaction, 4, "Multipart: " \
                    "MULTIPART_PART_HEADERS reached " \
                    + std::string(noFilesLimitConfig.m_set ? "" : "the default ") \
                    + "SecRequestBodyNoFilesLimit " \
                    "(" + std::to_string(noFilesLimit) + "), " \
                    "remaining part header lines are not stored.");
                break;
            }
            m_transaction->m_variableMultipartPartHeaders.set(m_mpp->m_name,
                header_line.second, header_line.first);
            ms_dbg_a(m_transaction, 9, "Multipart: Added part header line:" + header_line.second );
        }

        /* close the temp file */
        if ((m_mpp->m_type == MULTIPART_FILE) && (m_mpp->m_tmp_file)
            && (m_mpp->m_tmp_file->isValid())) {
            m_mpp->m_tmp_file->Close();
        }

        if (m_mpp->m_type != MULTIPART_FILE) {
            /* now construct a single string out of the parts */
            for (const auto &i : m_mpp->m_value_parts) {
                if (m_mpp->m_valueOffset == 0) {
                    m_mpp->m_valueOffset = i.second;
                }
                m_mpp->m_value.append(i.first);
            }
        }

        if (m_mpp->m_name.empty() == false) {
            /* add the part to the list of parts */
            m_parts.push_back(m_mpp);

            // see the inline condition
            // filename* takes precedence over filename, so we set the variable accordingly
            if (m_mpp->m_type == MULTIPART_FILE) {
                ms_dbg_a(m_transaction, 9,
                    "Multipart: Added file part to the list: name \"" \
                    + m_mpp->m_name + "\" "
                    "file name \"" + (!m_mpp->m_filenameStar.empty() ?  m_mpp->m_filenameStar : m_mpp->m_filename) + "\" (offset " \
                    + std::to_string(m_mpp->m_offset) +
                    ", length " + std::to_string(m_mpp->m_length) + ")");
            } else {
                ms_dbg_a(m_transaction, 9,
                    "Multipart: Added part to the list: name \"" \
                    + m_mpp->m_name + "\" "
                    "(offset " + std::to_string(m_mpp->m_offset) \
                    + ", length " + std::to_string(m_mpp->m_length) + ")");
            }
        } else {
            m_flag_invalid_part = true;
            ms_dbg_a(m_transaction, 3,
                "Multipart: Skipping invalid part (part name missing): "
                "(offset " + std::to_string(m_mpp->m_offset) + ", length "
                + std::to_string(m_mpp->m_length) + ")");

            delete m_mpp;
        }

        m_mpp = NULL;
    }

    if (last_part == 0) {
        /* start building a new part */
        m_mpp = new MultipartPart();

        m_mpp_state = 0;
        m_mpp_substate_part_data_read = 0;

        m_reserve[0] = 0;
        m_reserve[1] = 0;
        m_reserve[2] = 0;
        m_reserve[3] = 0;
    }

    return 1;
}


/**
 * Finalize multipart processing. This method is invoked at the end, when it
 * is clear that there is no more data to be processed.
 */
int Multipart::multipart_complete(std::string *error) {
    m_transaction->m_variableMultipartUnmatchedBoundary.set(
        std::to_string(m_flag_unmatched_boundary),
        m_transaction->m_variableOffset);

    m_transaction->m_variableMultipartDataBefore.set(
        std::to_string(m_flag_data_before),
        m_transaction->m_variableOffset);
    if (m_flag_data_before) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: seen data before first boundary.");
    }

    m_transaction->m_variableMultipartDataAfter.set(
        std::to_string(m_flag_data_after),
        m_transaction->m_variableOffset);
    if (m_flag_data_after) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: seen data after last boundary.");
    }

    m_transaction->m_variableMultipartDuplicatePartHeader.set(
        std::to_string(m_flag_duplicate_part_header),
        m_transaction->m_variableOffset);
    if (m_flag_duplicate_part_header) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: seen duplicate part header.");
    }

    m_transaction->m_variableMultipartBoundaryQuoted.set(
        std::to_string(m_flag_boundary_quoted),
        m_transaction->m_variableOffset);
    if (m_flag_boundary_quoted) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: boundary was quoted.");
    }

    m_transaction->m_variableMultipartBoundaryWhiteSpace.set(
        std::to_string(m_flag_boundary_whitespace),
        m_transaction->m_variableOffset);
    if (m_flag_boundary_whitespace) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: boundary whitespace in C-T header.");
    }

    m_transaction->m_variableMultipartHeaderFolding.set(
        std::to_string(m_flag_header_folding),
        m_transaction->m_variableOffset);
    if (m_flag_header_folding) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: header folding used.");
    }
    m_transaction->m_variableMultipartLFLine.set(
        std::to_string(m_flag_lf_line),
        m_transaction->m_variableOffset);
    m_transaction->m_variableMultipartCrlfLFLines.set(
        std::to_string(m_flag_crlf_line && m_flag_lf_line),
        m_transaction->m_variableOffset);
    if (m_flag_crlf_line && m_flag_lf_line) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: mixed line endings used (CRLF/LF).");
    } else if (m_flag_lf_line) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: incorrect line endings used (LF).");
    }
    m_transaction->m_variableMultipartMissingSemicolon.set(
        std::to_string(m_flag_missing_semicolon),
        m_transaction->m_variableOffset);
    if (m_flag_missing_semicolon) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: missing semicolon in C-T header.");
    }

    m_transaction->m_variableMultipartInvalidQuoting.set(
        std::to_string(m_flag_invalid_quoting),
        m_transaction->m_variableOffset);
    if (m_flag_invalid_quoting) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: invalid quoting used.");
    }
    m_transaction->m_variableMultipartInvalidPart.set(
        std::to_string(m_flag_invalid_part),
        m_transaction->m_variableOffset);
    if (m_flag_invalid_part) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: invalid part parsing.");
    }

    m_transaction->m_variableMultipartInvalidHeaderFolding.set(
        std::to_string(m_flag_invalid_header_folding),
        m_transaction->m_variableOffset);
    if (m_flag_invalid_header_folding) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: invalid header folding used.");
    }

    if (m_flag_nested_multipart) {
        ms_dbg_a(m_transaction, 4,
            "Multipart: Warning: nested multipart part not inspected.");
    }

    m_transaction->m_variableMultipartStrictError.set(
        std::to_string(m_flag_error || m_flag_boundary_quoted != 0
        || m_flag_boundary_whitespace != 0 || m_flag_data_before != 0
        || m_flag_data_after != 0 || m_flag_duplicate_part_header != 0
        || m_flag_header_folding != 0  || m_flag_lf_line != 0
        || m_flag_missing_semicolon != 0 || m_flag_invalid_quoting != 0
        || m_flag_invalid_part != 0 || m_flag_invalid_header_folding != 0
        || m_flag_file_limit_exceeded != 0
        || m_flag_nested_multipart != 0), m_transaction->m_variableOffset);


    if ((m_seen_data != 0) && (m_is_complete == 0)) {
        if (m_boundary_count > 0) {
            /* Check if we have the final boundary (that we haven't
             * processed yet) in the buffer.
             */
            if (m_buf_contains_line) {
                if (((unsigned int)(MULTIPART_BUF_SIZE - m_bufleft)
                        == (4 + m_boundary.size()))
                    && (*(m_buf) == '-')
                    && (*(m_buf + 1) == '-')
                    && (strncmp(m_buf + 2, m_boundary.c_str(),
                        m_boundary.size()) == 0)
                    && (*(m_buf + 2 + m_boundary.size()) == '-')
                    && (*(m_buf + 2 + m_boundary.size() + 1) == '-')) {
                    // these next two checks may result in repeating work from earlier in this fn
                    // ignore the duplication for now to minimize refactoring
                    if ((m_crlf_state_buf_end == 2) && (m_flag_lf_line != 1)) {
                        m_flag_lf_line = 1;
                        m_transaction->m_variableMultipartLFLine.set(std::to_string(m_flag_lf_line),
                            m_transaction->m_variableOffset);
                        m_transaction->m_variableMultipartCrlfLFLines.set(std::to_string(m_flag_crlf_line && m_flag_lf_line),
                            m_transaction->m_variableOffset);
                        if (m_flag_crlf_line && m_flag_lf_line) {
                            ms_dbg_a(m_transaction, 4, "Multipart: Warning: mixed line endings used (CRLF/LF).");
                        } else if (m_flag_lf_line) {
                            ms_dbg_a(m_transaction, 4, "Multipart: Warning: incorrect line endings used (LF).");
                        }
                        m_transaction->m_variableMultipartStrictError.set(
                            std::to_string(m_flag_lf_line) , m_transaction->m_variableOffset);
                    }
                    if ((m_mpp_substate_part_data_read == 0) && (m_flag_invalid_part != 1)) {
                        // it looks like the final boundary, but it's where part data should begin
                        m_flag_invalid_part = 1;
                        ms_dbg_a(m_transaction, 3, "Multipart: Invalid part (data contains final boundary)");
                        m_transaction->m_variableMultipartStrictError.set(
                            std::to_string(m_flag_invalid_part) , m_transaction->m_variableOffset);
                        m_transaction->m_variableMultipartInvalidPart.set(std::to_string(m_flag_invalid_part),
                            m_transaction->m_variableOffset);
                        ms_dbg_a(m_transaction, 4, "Multipart: Warning: invalid part parsing.");
                    }

                    /* Looks like the final boundary - process it. */
                    if (process_boundary(1 /* final */) < 0) {
                        m_flag_error = 1;
                        return -1;
                    }

                    /* Same transition as in process(): the unmatched line
                       was followed by a valid (final) boundary. The variable
                       was already set at the beginning of this function, so
                       update it here too. */
                    if (m_flag_unmatched_boundary == 1
                        && m_flag_unmatched_boundary_preamble == 0) {
                        m_flag_unmatched_boundary = 2;
                        m_transaction->m_variableMultipartUnmatchedBoundary.set(
                            std::to_string(m_flag_unmatched_boundary),
                            m_transaction->m_variableOffset);
                    }

                    /* The payload is complete after all. */
                    m_is_complete = 1;
                }
            }

            if (m_is_complete == 0) {
                ms_dbg_a(m_transaction, 1,
                    "Multipart: Final boundary missing.");
                /* keep the error of a processing step that failed; a
                 * non-fatal message (e.g. the upload file limit) does not
                 * replace this one
                 */
                if (m_flag_error == 0 || error->empty()) {
                    error->assign("Multipart: Final boundary missing.");
                }
                return false;
            }
        } else {
            ms_dbg_a(m_transaction, 1,
                "Multipart: No boundaries found in payload.");
            /* keep the error of a processing step that failed; a
             * non-fatal message (e.g. the upload file limit) does not
             * replace this one
             */
            if (m_flag_error == 0 || error->empty()) {
                error->assign("Multipart: No boundaries found in payload.");
            }
            return false;
        }
    }

    int file_combined_size = 0;
    for (MultipartPart *m : m_parts) {
        if (m->m_name.empty()) {
            continue;
        }
        size_t offset = m_transaction->m_variableOffset + 1;

        if (m->m_type == MULTIPART_FILE) {
            if (m->m_tmp_file && !m->m_tmp_file->getFilename().empty()) {
                m_transaction->m_variableFilesTmpNames.set(m->m_name,
                    m->m_tmp_file->getFilename(), m->m_filenameOffset);
            }

            // Expose both filename and filename* when they differ, see
            // parse_content_disposition().
            if (!m->m_filenameStar.empty()) {
                m_transaction->m_variableFiles.set(m->m_name,
                    m->m_filenameStar, m->m_filenameStarOffset);
            }
            if (!m->m_filename.empty() && m->m_filename != m->m_filenameStar) {
                m_transaction->m_variableFiles.set(m->m_name,
                    m->m_filename, m->m_filenameOffset);
            }

            m_transaction->m_variableFilesNames.set(m->m_name,
                m->m_name, m->m_nameOffset);

            m_transaction->m_variableFilesSizes.set(m->m_name,
                std::to_string(m->m_tmp_file_size.first),
                m->m_tmp_file_size.second,
                m->m_tmp_file_size.first);

            m_transaction->m_variableFilesTmpContent.set(m->m_name,
               m->m_value, m->m_valueOffset);

            file_combined_size = file_combined_size + m->m_tmp_file_size.first;

            m_transaction->m_variableFilesCombinedSize.set(
               std::to_string(file_combined_size),
               m->m_tmp_file_size.second, m->m_tmp_file_size.first);
        } else {
            // Through the transaction, so that SecArgumentsLimit and
            // ARGS_COMBINED_SIZE count form fields as they count the
            // arguments of the other body processors. A field over the
            // limit is skipped; the remaining ones are still tried, as in
            // v2, and the transaction reports the skip in REQBODY_ERROR.
            if (!m_transaction->addArgumentWithOffsets("BODY", m->m_name,
                m->m_value, offset + m->m_nameOffset,
                offset + m->m_valueOffset)) {
                m_arguments_limit_exceeded = true;
            }
        }
    }


    return true;
}


int Multipart::count_boundary_params(const std::string& str_header_value) {
    int count = 0;

    const auto lower = utils::string::tolower(str_header_value);
    const char *s = lower.c_str();
    while ((s = strstr(s, "boundary")) != NULL) {
        s += 8;

        if (strchr(s, '=') != NULL) {
            count++;
        }
    }

    return count;
}


bool Multipart::init(std::string *error) {
    m_bufleft = MULTIPART_BUF_SIZE;
    m_bufptr = m_buf;
    m_buf_contains_line = true;
    m_mpp = NULL;
    const char *m_boundary_tmp = NULL;

    if (m_header.empty()) {
        m_flag_error = true;
        ms_dbg_a(m_transaction, 4,
            "Multipart: Content-Type header not available.");
        error->assign("Multipart: Content-Type header not available.");
        return false;
    }

    if (m_header.size() > 1024) {
        m_flag_error = 1;
        ms_dbg_a(m_transaction, 4,
            "Multipart: Invalid boundary in C-T (length).");
        error->assign("Multipart: Invalid boundary in C-T (length).");
        return false;
    }

    if (strncasecmp(m_header.c_str(), "multipart/form-data", 19) != 0) {
        m_flag_error = 1;
        ms_dbg_a(m_transaction, 4, "Multipart: Invalid MIME type.");
        error->assign("Multipart: Invalid MIME type.");
        return false;
    }

    /* Count how many times the word "boundary" appears in the C-T header. */
    if (count_boundary_params(m_header) > 1) {
        m_flag_error = 1;
        ms_dbg_a(m_transaction, 4,
            "Multipart: Multiple boundary parameters in C-T.");
        error->assign("Multipart: Multiple boundary parameters in C-T.");
        return false;
    }

    m_boundary_tmp = strstr(m_header.c_str(), "boundary");
    if (m_boundary_tmp) {
        m_boundary = std::string(m_boundary_tmp);
        const char *p = NULL;
        const char *b = NULL;
        int seen_semicolon = 0;
        int len = 0;

        /* Check for extra characters before the boundary. */
        for (p = m_header.c_str() + 19;
            p < m_boundary_tmp; p++) {
            if (!isspace(*p)) {
                if ((seen_semicolon == 0) && (*p == ';')) {
                    seen_semicolon = 1; /* It is OK to have one semicolon. */
                } else {
                    m_flag_error = 1;
                    ms_dbg_a(m_transaction, 4,
                        "Multipart: Invalid boundary in C-T " \
                        "(malformed).");
                    error->assign("Multipart: Invalid boundary in C-T " \
                        "(malformed).");
                    return false;
                }
            }
        }

        /* Have we seen the semicolon in the header? */
        if (seen_semicolon == 0) {
            m_flag_missing_semicolon = 1;
        }

        b = strchr(m_boundary_tmp + 8, '=');
        if (b == NULL) {
            m_flag_error = 1;
            ms_dbg_a(m_transaction, 4,
                "Multipart: Invalid boundary in C-T (malformed).");
            error->assign("Multipart: Invalid boundary in C-T (malformed).");
            return false;
        }

        /* Check parameter name ends well. */
        if (b != (m_boundary.c_str() + 8)) {
            /* Check all characters between the end of the boundary
             * and the = character.
             */
            for (p = m_boundary_tmp + 8; p < b; p++) {
                if (isspace(*p)) {
                    /* Flag for whitespace after parameter name. */
                    m_flag_boundary_whitespace = 1;
                } else {
                    m_flag_error = 1;
                    ms_dbg_a(m_transaction, 4,
                        "Multipart: Invalid boundary in C-T " \
                        "(parameter name).");
                    error->assign("Multipart: Invalid boundary in C-T " \
                        "(parameter name).");
                    return false;
                }
            }
        }

        b++; /* Go over the = character. */
        len = strlen(b);

        /* Flag for whitespace before parameter value. */
        if (isspace(*b)) {
            m_flag_boundary_whitespace = 1;
        }

        /* Is the boundary quoted? */
        if ((len >= 2) && (*b == '"') && (*(b + len - 1) == '"')) {
            /* Quoted. */
            m_boundary.assign(std::string(b + 1, len - 2));
            m_flag_boundary_quoted = 1;
        } else {
            /* Not quoted. */

            /* Test for partial quoting. */
            if ((*b == '"')
                || ((len >= 2) && (*(b + len - 1) == '"'))) {
                m_flag_error = 1;
                ms_dbg_a(m_transaction, 4,
                    "Multipart: Invalid boundary in C-T (quote).");
                error->assign("Multipart: Invalid boundary in C-T (quote).");
                return false;
            }

            m_boundary.assign(b);
            m_flag_boundary_quoted = 0;
        }

        /* Case-insensitive test for the string "boundary" in the boundary. */
        if (count_boundary_params(m_boundary) != 0) {
            m_flag_error = 1;
            ms_dbg_a(m_transaction, 4,
                "Multipart: Invalid boundary in C-T (content).");
            error->assign("Multipart: Invalid boundary in C-T (content).");
            return false;
        }

        /* Some frameworks are known to incorrectly include a charset= parameter */
        /* after the boundary. Doing so is not RFC-compliant, but we will tolerate it.*/
        if (boundary_characters_valid(m_boundary.c_str()) != 1) {
            size_t semicolon_after_boundary = m_boundary.find(';');
            if (semicolon_after_boundary != std::string::npos) {
                ms_dbg_a(m_transaction, 3,
                    "Multipart: Invalid parameter after boundary in C-T (tolerated).");
                m_boundary = m_boundary.substr(0, semicolon_after_boundary);
            }
        }
        /* Validate the characters used in the boundary. */
        if (boundary_characters_valid(m_boundary.c_str()) != 1) {
            m_flag_error = 1;
            ms_dbg_a(m_transaction, 4,
                "Multipart: Invalid boundary in C-T (characters).");
            error->assign("Multipart: Invalid boundary in C-T (characters).");
            return false;
        }

        /* Unquoted, only letters, digits, '+', '_', '-' and '.' are safe.
         * The other RFC 2046 bchars (space ' ( ) , / : = ?) are allowed
         * only inside quotes: a backend that ends an unquoted parameter
         * value at a tspecial or a blank, or that strips single quotes,
         * uses another boundary.
         */
        if (m_flag_boundary_quoted == 0) {
            for (const unsigned char c : m_boundary) {
                if (!(('0' <= c && c <= '9') || ('A' <= c && c <= 'Z')
                    || ('a' <= c && c <= 'z') || (c == '+') || (c == '_')
                    || (c == '-') || (c == '.'))) {
                    m_flag_invalid_quoting = 1;
                    ms_dbg_a(m_transaction, 4,
                        "Multipart: Invalid boundary in C-T (character " \
                        "that needs quoting).");
                    break;
                }
            }
        }

        ms_dbg_a(m_transaction, 9, "Multipart: Boundary" +
            (m_flag_boundary_quoted ?
                std::string(" (quoted)") : std::string("")) +
            std::string(": ") + m_boundary);

        if (m_boundary.size() == 0) {
            m_flag_error = 1;
            ms_dbg_a(m_transaction, 4,
                "Multipart: Invalid boundary in C-T (empty).");
            error->assign("Multipart: Invalid boundary in C-T (empty).");
            return false;
        }

        boundary_search_init();
    } else { /* Could not find boundary in the C-T header. */
        m_flag_error = 1;

        /* Test for case-insensitive boundary. Allowed by the RFC but
         * highly unusual. */
        if (count_boundary_params(m_header) > 0) {
            ms_dbg_a(m_transaction, 4,
                "Multipart: Invalid boundary in C-T (case sensitivity).");
            error->assign("Multipart: Invalid boundary in C-T " \
                "(case sensitivity).");
            return false;
        }

        ms_dbg_a(m_transaction, 4, "Multipart: Boundary not found in C-T.");
        error->assign("Multipart: Boundary not found in C-T.");
        return false;
    }

    return 1;
}


/*
 * Assuming that all data is on data. We are not processing chunks.
 *
 */
bool Multipart::process(const std::string& data, std::string *error,
    int offset) {
    const char *inptr = data.c_str();
    unsigned int inleft = data.size();
    size_t z = 0;

    if (data.size() == 0) return true;
    m_seen_data = true;

    if (m_is_complete) {
        m_flag_data_before = true;

        ms_dbg_a(m_transaction, 4,
            "Multipart: Ignoring data after last boundary (received " \
            + std::to_string(data.size()) + " bytes)");

        return true;
    }

    if (m_bufleft == 0) {
        m_flag_error = 1;
        ms_dbg_a(m_transaction, 4,
            "Multipart: Internal error in process_chunk: no space left " \
            "in the buffer");
        return false;
    }

    /* here we loop through the available data, one byte at a time */
    while (inleft > 0) {
        char c = *inptr;
        int process_buffer = 0;

        z++;

        if ((c == '\r') && (m_bufleft == 1)) {
            /* we don't want to take \r as the last byte in the buffer */
            process_buffer = 1;
        } else {
            inptr++;
            inleft = inleft - 1;

            *(m_bufptr) = c;
            m_bufptr++;
            m_bufleft--;

            boundary_search_feed(c);
        }

        /* until we either reach the end of the line
         * or the end of our internal buffer
         */
        if ((c == '\n') || (m_bufleft == 0) || (process_buffer)) {
            int processed_as_boundary = 0;

            *(m_bufptr) = 0;

            /* Do we have something that looks like a boundary? No minimum
             * line length: a short line such as "--" LF, or "--a" NUL CRLF
             * for the boundary "a" (strlen() stops at the NUL), must be
             * tested too. The tests below only read up to the terminating
             * NUL of m_buf. A line that does not match the boundary, a bare
             * "--" line included, is no strict error by itself (unless the
             * quote or whitespace check below rejects it): it sets the
             * unmatched-boundary flag, as such lines are ordinary data too
             * (SQL dumps, binary files).
             */
            if (m_buf_contains_line && (*(m_buf) == '-')
                && (*(m_buf + 1) == '-')) {
                /* Does it match our boundary? */
                if ((strlen(m_buf) >= m_boundary.size() + 2)
                    && (strncmp(m_buf + 2, m_boundary.c_str(),
                        m_boundary.size()) == 0)) {
                    if (m_crlf_state_buf_end == 2) {
                        m_flag_lf_line = 1;
                    }
                    if ((m_mpp_substate_part_data_read == 0) && (m_boundary_count > 0)) {
                        /* string matches our boundary, but it's where part data should begin */
                        m_flag_invalid_part = 1;
                        ms_dbg_a(m_transaction, 3, "Multipart: Invalid part (data contains boundary)");

                    } else {
                        char *boundary_end = m_buf + 2 + m_boundary.size();
                        int is_final = 0;

                        /* Is this the final boundary? */
                        if ((*boundary_end == '-')
                            && (*(boundary_end + 1)== '-')) {
                            is_final = 1;
                            boundary_end += 2;

                            if (m_is_complete != 0) {
                                m_flag_error = 1;
                                ms_dbg_a(m_transaction, 4,
                                    "Multipart: Invalid boundary " \
                                    "(final duplicate).");

                                error->assign("Multipart: Invalid boundary " \
                                    "(final duplicate).");
                                return false;
                            }
                        }

                        /* Allow for CRLF and LF line endings. */
                        if (((*boundary_end == '\r')
                            && (*(boundary_end + 1) == '\n')
                            && (*(boundary_end + 2) == '\0'))
                            || ((*boundary_end == '\n')
                            && (*(boundary_end + 1) == '\0'))) {
                            if (*boundary_end == '\n') {
                                m_flag_lf_line = 1;
                            } else {
                                m_flag_crlf_line = 1;
                            }

                            if (process_boundary((is_final ? 1 : 0)) < 0) {
                                m_flag_error = true;
                                return false;
                            }

                            /* The line is a valid boundary. If an unmatched
                               boundary was seen earlier inside a part (flag is 1),
                               set the flag to 2: the suspicious line was followed
                               by a valid boundary, so it was most likely part data
                               starting with "--". An unmatched line seen before
                               the first boundary (preamble) is not part data, so
                               the flag stays 1 in that case.
                               If no unmatched boundary was seen, the flag stays 0.
                               Rules using "!@eq 0" (strict) catch both 1 and 2,
                               while "@eq 1" (permissive) catches only unmatched
                               boundaries that are not followed by a valid one.
                               The same transition is done in multipart_complete()
                               for a final boundary without a trailing newline.
                            */
                            if (m_flag_unmatched_boundary == 1
                                && m_flag_unmatched_boundary_preamble == 0) {
                                m_flag_unmatched_boundary = 2;
                            }

                            if (is_final) {
                                m_is_complete = 1;
                            }

                            processed_as_boundary = 1;
                            m_boundary_count++;
                        } else {
                            /* error */
                            m_flag_error = 1;
                            ms_dbg_a(m_transaction, 4,
                                "Multipart: Invalid boundary: " \
                                + std::string(m_buf));
                            error->assign("Multipart: Invalid boundary: " \
                                + std::string(m_buf));
                            return false;
                        }
                    }
                } else { /* It looks like a boundary but */
                         /* we couldn't match it. */
                    const char *p = NULL;

                    /* Check if an attempt to use quotes around the
                     * boundary was made. */
                    if ((m_flag_boundary_quoted)
                        && (strlen(m_buf) >= m_boundary.size() + 3)
                        && (*(m_buf + 2) == '"')
                        && (strncmp(m_buf + 3, m_boundary.c_str(),
                            m_boundary.size()) == 0)) {
                        m_flag_error = 1;
                        ms_dbg_a(m_transaction, 4,
                            "Multipart: Invalid boundary (quotes).");
                        error->assign("Multipart: Invalid boundary (quotes).");
                        return false;
                    }

                    /* Check the beginning of the boundary for whitespace. */
                    p = m_buf + 2;
                    while (isspace(*p)) {
                        p++;
                    }

                    if ((p != m_buf + 2)
                        && (strncmp(p, m_boundary.c_str(),
                            m_boundary.size()) == 0)) {
                        /* Found whitespace in front of a boundary. */
                        m_flag_error = 1;
                        ms_dbg_a(m_transaction, 4,
                            "Multipart: Invalid boundary (whitespace).");
                        error->assign("Multipart: Invalid boundary " \
                            "(whitespace).");
                        return false;
                    }

                    m_flag_unmatched_boundary = 1;
                    if (m_boundary_count == 0) {
                        /* Seen before the first boundary (preamble): it is not
                           part data, so it must not be changed to 2 later. */
                        m_flag_unmatched_boundary_preamble = 1;
                    }
                }
            } else { /* We do not think the buffer contains a boundary. */
                /* "--" and the boundary at the start of the line, but the
                 * line was not tested as a boundary above.
                 */
                if (m_boundary_search_found & BOUNDARY_SEARCH_AT_LINE_START) {
                    m_flag_unmatched_boundary = 1;
                    if (m_boundary_count == 0) {
                        /* Preamble, not part data: the flag
                           must not be changed to 2 later. */
                        m_flag_unmatched_boundary_preamble = 1;
                    }
                }
            }

            /* "--" and the boundary inside a line, wherever the line was
             * cut into buffers: a backend that does not require a line
             * break before the boundary splits the part there.
             */
            if ((m_boundary_search_found & BOUNDARY_SEARCH_MID_LINE)
                && (processed_as_boundary == 0)) {
                m_flag_unmatched_boundary = 1;
                if (m_boundary_count == 0) {
                    /* Preamble, not part data: the flag
                       must not be changed to 2 later. */
                    m_flag_unmatched_boundary_preamble = 1;
                }
                m_flag_invalid_part = 1;
                ms_dbg_a(m_transaction, 3,
                    "Multipart: Invalid part (boundary inside a line).");
            }
            m_boundary_search_found = 0;

            /* Process as data if it was not a boundary. */
            if (processed_as_boundary == 0) {
                if (m_mpp == NULL) {
                    m_flag_data_before = 1;
                    ms_dbg_a(m_transaction, 4,
                        "Multipart: Ignoring data before first " \
                        "boundary.");
                } else {
                    if (m_mpp_state == 0) {
                        if ((m_bufleft == 0) || (process_buffer)) {
                            /* part header lines must be shorter than
                             * MULTIPART_BUF_SIZE bytes
                             */
                            m_flag_error = 1;
                            m_flag_invalid_part = 1;
                            ms_dbg_a(m_transaction, 4,
                                "Multipart: Part header line over " \
                                + std::to_string(MULTIPART_BUF_SIZE) \
                                + " bytes long");
                            error->assign("Multipart: Part header line over " \
                                + std::to_string(MULTIPART_BUF_SIZE) \
                                + " bytes long");
                            return false;
                        }

                        if (process_part_header(error, offset + z) < 0) {
                            m_flag_error = 1;
                            m_flag_invalid_part = 1;
                            return false;
                        }

                    } else {
                        if (process_part_data(error, offset + z) < 0) {
                            m_flag_error = 1;
                            return false;
                        }
                    }
                }
            }

            /* Update the offset of the data we are about
             * to process. This is to allow us to know the
             * offsets of individual files and variables.
             */
            m_buf_offset += (MULTIPART_BUF_SIZE - m_bufleft);

            /* reset the pointer to the beginning of the buffer
             * and continue to accept input data
             */
            m_bufptr = m_buf;
            m_bufleft = MULTIPART_BUF_SIZE;
            m_buf_contains_line = (c == 0x0a) ? 1 : 0;

            if (c == 0x0a) {
                if (m_crlf_state == 1) {
                    m_crlf_state = 3;
                } else {
                    m_crlf_state = 2;
                }
            }
            m_crlf_state_buf_end = m_crlf_state;

        }

        if (c == 0x0d) {
            m_crlf_state = 1;
        } else if (c != 0x0a) {
            m_crlf_state = 0;
        }


        if ((m_is_complete) && (inleft != 0)) {
            m_flag_data_after = 1;
            ms_dbg_a(m_transaction, 4,
                "Multipart: Ignoring data after last boundary (" \
                + std::to_string(inleft) + "bytes left)");
            return true;
        }
    }

    return true;
}


}  // namespace RequestBodyProcessor
}  // namespace modsecurity
