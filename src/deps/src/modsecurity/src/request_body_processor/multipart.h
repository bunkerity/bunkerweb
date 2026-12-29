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
#include <iostream>
#include <list>
#include <unordered_map>
#include <utility>
#include <vector>
#include <cstdint>

#ifndef SRC_REQUEST_BODY_PROCESSOR_MULTIPART_H_
#define SRC_REQUEST_BODY_PROCESSOR_MULTIPART_H_

#include "modsecurity/transaction.h"

namespace modsecurity {
namespace RequestBodyProcessor {

#define MULTIPART_BUF_SIZE 4096
#define MULTIPART_FORMDATA 1
#define MULTIPART_FILE 2

#define BOUNDARY_SEARCH_AT_LINE_START 1
#define BOUNDARY_SEARCH_MID_LINE 2
/* SecRequestBodyNoFilesLimit when the directive is not set: 1 MiB, the
 * default of ModSecurity v2.
 */
constexpr uint64_t kRequestBodyNoFilesDefaultLimit = 1048576;


struct MyHash {
    size_t operator()(const std::string& Keyval) const {
        size_t h = 0;
        std::for_each(Keyval.begin(), Keyval.end(), [&](char c) {
            h += tolower(c);
        });
        return h;
    }
};


struct MyEqual {
    bool operator()(const std::string& Left, const std::string& Right) const {
        return Left.size() == Right.size()
             && std::equal(Left.begin(), Left.end(), Right.begin(),
            [](char a, char b) {
                return tolower(a) == tolower(b);
            });
    }
};


class MultipartPartTmpFile {
 public:
     explicit MultipartPartTmpFile(Transaction *transaction)
        : m_transaction(transaction)
    { }

    ~MultipartPartTmpFile();

    // forbid copying
    MultipartPartTmpFile(const MultipartPartTmpFile&) = delete;
    MultipartPartTmpFile& operator=(const MultipartPartTmpFile&) = delete;

    int getFd() const {return m_tmp_file_fd;}
    void setFd(int fd) {m_tmp_file_fd = fd;}
    const std::string& getFilename() const {return m_tmp_file_name;}
    void setDelete() {m_delete = true;}

    bool isValid() const {return ((m_tmp_file_fd >= 0) && (!m_tmp_file_name.empty()));}

    void Open();
    void Close();

 private:
    Transaction *m_transaction;
    int m_tmp_file_fd = -1;
    std::string m_tmp_file_name;
    bool m_tmp_file_created = false;
    bool m_delete = false; // whether to delete when transaction is done
};


class MultipartPart {
 public:
    MultipartPart()
     : m_type(MULTIPART_FORMDATA),
     m_name(""),
     m_nameOffset(0),
     m_hasName(false),
     m_value(""),
     m_valueOffset(0),
     m_value_parts(),
     m_tmp_file_size(),
     m_filename(""),
     m_filenameStar(""),
     m_filenameOffset(0),
     m_filenameStarOffset(0),
     m_hasFilename(false),
     m_hasFilenameStar(false),
     m_filename_charset(""),
     m_filename_charsetOffset(0),
     m_filename_language(""),
     m_filename_languageOffset(0),
     m_last_header_name(""),
     m_headers(),
     m_offset(0),
     m_length(0) {
         m_tmp_file_size.first = 0;
         m_tmp_file_size.second = 0;
    }

    ~MultipartPart() {
        m_headers.clear();
        m_value_parts.clear();
    }

    /* part type, can be MULTIPART_FORMDATA or MULTIPART_FILE */
    int m_type;

    /* the name */
    std::string m_name;
    size_t m_nameOffset;
    // name present in Content-Disposition, even if empty
    bool m_hasName;

    /* variables only, variable value */
    std::string m_value;
    size_t m_valueOffset;

    std::list<std::pair<std::string, int>> m_value_parts;

    /* files only, the content type (where available) */
    /* std::string m_content_type; */

    /* files only, the name of the temporary file holding data */
    std::shared_ptr<RequestBodyProcessor::MultipartPartTmpFile> m_tmp_file;
    std::pair<size_t, size_t> m_tmp_file_size;

    /* files only, filename as supplied by the browser */
    std::string m_filename;
    // Note: Every consumer reading the filename must evaluate m_filenameStar first
    // to respect RFC precedence rules before falling back to m_filename.
    std::string m_filenameStar; // need to keep track of this for filename* parsing
    size_t m_filenameOffset;
    size_t m_filenameStarOffset;
    // filename / filename* present in Content-Disposition, even if empty
    bool m_hasFilename;
    bool m_hasFilenameStar;

    std::string m_filename_charset;
    size_t m_filename_charsetOffset;

    std::string m_filename_language;
    size_t m_filename_languageOffset;

    std::string m_last_header_name;
    std::unordered_map<std::string, std::pair<size_t, std::string>,
        MyHash, MyEqual> m_headers;
    std::string m_last_header_line;
    std::vector<std::pair<size_t, std::string>> m_header_lines;


    unsigned int m_offset;
    unsigned int m_length;
};



/* Return codes of Multipart::parse_content_disposition(). The numeric
 * values are the ones ModSecurity v2 (msc_multipart.c) uses and they are
 * part of the REQBODY_ERROR_MSG text, so keep them stable; add new codes
 * at the end. Use contentDispositionErrorMessage() for the description.
 */
enum ContentDispositionError {
    CD_ERR_NOT_FORM_DATA = -1,
    CD_ERR_SEMICOLON_EXPECTED = -2,
    CD_ERR_PARAMETER_MISSING = -3,
    CD_ERR_VALUE_MISSING = -4,
    CD_ERR_EQUALS_MISSING = -5,
    CD_ERR_VALUE_EMPTY = -6,
    CD_ERR_QUOTE_EMPTY_UNTERMINATED = -7,
    CD_ERR_ESCAPE_INCOMPLETE = -8,
    /* -9 is unused: v2 reserved it for improper escaping, which v3
     * tolerates. */
    CD_ERR_QUOTE_UNTERMINATED = -10,
    CD_ERR_UNKNOWN_PARAMETER = -11,
    CD_ERR_SEMICOLON_EXPECTED_AFTER_VALUE = -12,
    CD_ERR_EQUALS_EXPECTED = -13,
    CD_ERR_DUPLICATE_NAME = -14,
    /* A duplicate filename or filename* parameter; the debug log says
     * which one. */
    CD_ERR_DUPLICATE_FILENAME = -15,
    CD_ERR_FILENAME_STAR_CHARSET = -16,
    CD_ERR_FILENAME_STAR_LANGUAGE = -17,
    CD_ERR_FILENAME_STAR_PCT_ENCODING = -18,
    CD_ERR_FILENAME_STAR_CHARACTER = -19,
    CD_ERR_EXCEPTION = -99,
};

const char *contentDispositionErrorMessage(int rc);


class Multipart {
 public:
    Multipart(const std::string &header, Transaction *transaction);

    Multipart(const Multipart&) = delete;
    Multipart& operator=(const Multipart&) = delete;

    ~Multipart();

    bool init(std::string *err);

    static int boundary_characters_valid(const char *boundary);
    static int count_boundary_params(const std::string& str_header_value);
    static int is_token_char(unsigned char c);
    int multipart_complete(std::string *err);

    /* *filename_param_space is set when "filename" or "filename*" has
     * whitespace before or after "=", *name_param_space when "name" has;
     * crude parsers looking for "filename=" or "name=\"" miss them or read
     * another value
     */
    int parse_content_disposition(const char *c_d_value, int offset,
        bool *filename_param_space, bool *name_param_space);
    bool process(const std::string& data, std::string *err, int offset);
    int process_boundary(int last_part);
    int process_part_header(std::string *error, int offset);
    int process_part_data(std::string *error, size_t offset);

    void validate_quotes(const char *data, char quote);

    void boundary_search_init();
    void boundary_search_feed(char c);

    size_t m_reqbody_no_files_length;
    /* A form field was not added to ARGS because SecArgumentsLimit was
     * reached; the transaction reports it in REQBODY_ERROR, as v2 does.
     */
    bool m_arguments_limit_exceeded;

    /* Without SecRequestBodyNoFilesLimit: the bytes of the
     * MULTIPART_PART_HEADERS name copies, and whether they went over
     * kRequestBodyNoFilesDefaultLimit.
     */
    size_t m_part_headers_name_length;
    bool m_part_headers_limit_exceeded;

    std::list<MultipartPart *> m_parts;

    /* Number of parts that are files */
    int m_nfiles;

    /* mime boundary used to detect when
     * parts end and begin
     */
    std::string m_boundary;
    int  m_boundary_count;

    /* internal buffer and other variables
     * used while parsing
     */
    char m_buf[MULTIPART_BUF_SIZE + 2];
    int m_buf_contains_line;
    char *m_bufptr;
    int m_bufleft;

    unsigned int m_buf_offset;

    /* Search for "--" followed by the boundary anywhere in the body,
     * one byte at a time, so that a line longer than the buffer, or a
     * boundary split across two buffers, is searched too: the pattern,
     * its failure table (Knuth-Morris-Pratt), the number of pattern
     * bytes matched so far, the number of bytes of the current line seen
     * so far, and where in its line a match in the current buffer
     * started (BOUNDARY_SEARCH_AT_LINE_START and/or
     * BOUNDARY_SEARCH_MID_LINE).
     */
    std::string m_boundary_search_pattern;
    std::vector<size_t> m_boundary_search_failure;
    size_t m_boundary_search_matched;
    size_t m_boundary_search_line_pos;
    int m_boundary_search_found;

    /* line ending status seen immediately before current position.
     * 0 = neither LF nor CR; 1 = prev char CR; 2 = prev char LF alone;
     * 3 = prev two chars were CRLF
     */
    int                      m_crlf_state;

    /* crlf_state at end of previous buffer */
    int                      m_crlf_state_buf_end;

    /* pointer that keeps track of a part while
     * it is being built
     */
    MultipartPart *m_mpp;


    /* part parsing state; 0 means we are reading
     * headers, 1 means we are collecting data
     */
    int m_mpp_state;

    /* part parsing substate;  if mpp_state is 1 (collecting
     * data), then for this variable:
     * 0 means we have not yet read any data between the
     * post-headers blank line and the next boundary
     * 1 means we have read at some data after that blank line
     */
    int m_mpp_substate_part_data_read;

    /* because of the way this parsing algorithm
     * works we hold back the last two bytes of
     * each data chunk so that we can discard it
     * later if the next data chunk proves to be
     * a boundary; the first byte is an indicator
     * 0 - no content, 1 - two data bytes available
     */
    char m_reserve[4];

    int m_seen_data;
    int m_is_complete;

    int m_flag_error;
    int m_flag_data_before;
    int m_flag_data_after;
    int m_flag_duplicate_part_header;
    int m_flag_header_folding;
    int m_flag_boundary_quoted;
    int m_flag_lf_line;
    int m_flag_crlf_line;
    int m_flag_unmatched_boundary;
    int m_flag_unmatched_boundary_preamble;
    int m_flag_boundary_whitespace;
    int m_flag_missing_semicolon;
    int m_flag_invalid_quoting;
    int m_flag_invalid_part;
    int m_flag_invalid_header_folding;
    int m_flag_file_limit_exceeded;
    int m_flag_nested_multipart;

 private:
    std::string m_header;
    Transaction *m_transaction;
};


}  // namespace RequestBodyProcessor
}  // namespace modsecurity

#endif  // SRC_REQUEST_BODY_PROCESSOR_MULTIPART_H_
