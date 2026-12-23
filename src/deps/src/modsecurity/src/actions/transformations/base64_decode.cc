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

#include "base64_decode.h"

#include "src/utils/base64.h"

#include <utility>


namespace modsecurity::actions::transformations {


bool Base64Decode::transform(std::string &value, const Transaction *trans) const {
    if (value.empty()) return false;

    // Decode the whole value with the decoder of base64DecodeExt, over the
    // standard alphabet only: bytes outside it, including '=', NUL, '-' and
    // '_', are skipped instead of ending decoding or leaving the value
    // encoded. Utils::Base64::decode() stays strict for its other callers.
    std::string transformedValue;
    if (!Utils::Base64::decode_forgiven_std(value, &transformedValue)) {
        return false;
    }

    value = std::move(transformedValue);
    return true;
}


}  // namespace modsecurity::actions::transformations
