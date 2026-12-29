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

#include "src/utils/base64.h"

#include <string.h>

#include <string>
#include <utility>

#include "mbedtls/base64.h"

namespace {

// t:base64DecodeExt: the standard alphabet (RFC 4648, section 4) plus the
// URL-safe digits '-' (62) and '_' (63) of section 5, read since 3.0.17.
// Every other byte, including '=' and NUL, maps to a negative value and is
// skipped; -1 and -2 are no longer told apart.
const int b64ExtReverse[256] = {
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -1, -1, -2, -2, -1, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -1, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, 62, -2, 62, -2, 63,
    52, 53, 54, 55, 56, 57, 58, 59, 60, 61, -2, -2, -2, -2, -2, -2,
    -2, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14,
    15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, -2, -2, -2, -2, 63,
    -2, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40,
    41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2
};

// t:base64Decode: the standard alphabet only (RFC 4648, section 4). '-' and
// '_' are skipped like every other byte outside it.
const int b64StdReverse[256] = {
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -1, -1, -2, -2, -1, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -1, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, 62, -2, -2, -2, 63,
    52, 53, 54, 55, 56, 57, 58, 59, 60, 61, -2, -2, -2, -2, -2, -2,
    -2, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14,
    15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, -2, -2, -2, -2, -2,
    -2, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40,
    41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2,
    -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2, -2
};

void decodeForgivenTable(unsigned char *plain_text,
        size_t plain_text_size, size_t *aiming_size,
        const unsigned char *encoded, size_t input_len, const int *table) {
    int i = 0, j = 0;

    // Decode the whole input as one stream of digits. Bytes outside the
    // alphabet are skipped wherever they occur, so a stray '=' does not
    // end or empty the result. Leftover digits at the end give one byte for
    // two digits, two bytes for three, and nothing for a single one.
    while (input_len-- > 0) {
        const int ch = table[*encoded++];
        if (ch < 0) {
            continue;
        }
        switch (i % 4) {
            case 0:
                if (plain_text_size != 0) {
                    plain_text[j] = ch << 2;
                }
                break;
            case 1:
                if (plain_text_size == 0) {
                    j++;
                } else {
                    plain_text[j++] |= ch >> 4;
                    plain_text[j] = (ch & 0x0f) << 4;
                }
                break;
            case 2:
                if (plain_text_size == 0) {
                    j++;
                } else {
                    plain_text[j++] |= ch >>2;
                    plain_text[j] = (ch & 0x03) << 6;
                }
                break;
            case 3:
                if (plain_text_size == 0) {
                    j++;
                } else {
                    plain_text[j++] |= ch;
                }
                break;
        }
        i++;
    }

    if (plain_text_size != 0) {
        plain_text[j] = '\0';
    }

    if (plain_text_size == 0) {
        *aiming_size = j + 1;
    } else {
        *aiming_size = j;
    }
}

template<typename Base64MbedtlsOperation>
bool base64HelperMbedtls(const char *data, const unsigned int len,
    Base64MbedtlsOperation op, std::string *output) {
    if (output == nullptr) {
        return false;
    }

    size_t out_len = 0;

    if (const int sizingRet = op(nullptr, 0, &out_len,
            reinterpret_cast<const unsigned char *>(data), len);
        sizingRet != 0 && sizingRet != MBEDTLS_ERR_BASE64_BUFFER_TOO_SMALL) {
        return false;
    }

    std::string ret(out_len, {});
    if (out_len > 0) {
        if (const int retCode = op(reinterpret_cast<unsigned char *>(ret.data()),
                ret.size(), &out_len,
                reinterpret_cast<const unsigned char *>(data), len);
            retCode != 0) {
            return false;
        }

        ret.resize(out_len);
    }

    *output = std::move(ret);
    return true;
}

template<typename Base64ForgivenOperation>
bool base64HelperForgiven(const char *data, const unsigned int len,
    Base64ForgivenOperation op, std::string *output) {
    if (output == nullptr) {
        return false;
    }

    size_t out_len = 0;

    op(nullptr, 0, &out_len,
        reinterpret_cast<const unsigned char *>(data), len);

    std::string ret(out_len, {});
    if (out_len > 0) {
        op(reinterpret_cast<unsigned char *>(ret.data()), ret.size(), &out_len,
            reinterpret_cast<const unsigned char *>(data), len);

        ret.resize(out_len);
    }

    *output = std::move(ret);
    return true;
}
}  // namespace

namespace modsecurity {
namespace Utils {


bool Base64::encode(const std::string& data, std::string *output) {
    return base64HelperMbedtls(data.c_str(), data.size(), mbedtls_base64_encode, output);
}


bool Base64::decode(const std::string& data, std::string *output, bool forgiven) {
    if (forgiven) {
        return decode_forgiven(data, output);
    }

    return decode(data, output);
}


bool Base64::decode(const std::string& data, std::string *output) {
    return base64HelperMbedtls(data.c_str(), strlen(data.c_str()), mbedtls_base64_decode, output);
}


bool Base64::decode_forgiven(const std::string& data, std::string *output) {
    return base64HelperForgiven(data.c_str(), data.size(), decode_forgiven_engine, output);
}


bool Base64::decode_forgiven_std(const std::string& data, std::string *output) {
    return base64HelperForgiven(data.c_str(), data.size(), decode_forgiven_std_engine, output);
}


void Base64::decode_forgiven_engine(unsigned char *plain_text,
        size_t plain_text_size, size_t *aiming_size,
        const unsigned char *encoded, size_t input_len) {
    decodeForgivenTable(plain_text, plain_text_size, aiming_size, encoded,
        input_len, b64ExtReverse);
}


void Base64::decode_forgiven_std_engine(unsigned char *plain_text,
        size_t plain_text_size, size_t *aiming_size,
        const unsigned char *encoded, size_t input_len) {
    decodeForgivenTable(plain_text, plain_text_size, aiming_size, encoded,
        input_len, b64StdReverse);
}

}  // namespace Utils
}  // namespace modsecurity
