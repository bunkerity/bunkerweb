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

#include "normalise_path.h"

#include <cstring>


namespace modsecurity::actions::transformations {


bool NormalisePath::transform(std::string &value, const Transaction *trans) const {
    return normalize_path_inplace(value, false);
}


/**
 * Normalise a path in place (t:normalisePath, t:normalisePathWin).
 *
 * The value is split into segments at "/" (and at "\" when win is set):
 * - empty segments (repeated separators) and "." segments are removed;
 * - a ".." segment removes the segment before it; in an absolute path
 *   it cannot go above the root and is dropped, in a relative path a
 *   ".." with nothing left to remove is kept (so "../a/../../b" keeps
 *   both: "../../b"). Only a segment that is exactly ".." counts: a
 *   name that merely ends in two dots ("win.ini..") is a regular name.
 *
 * The result has "/" as its only separator, starts with "/" when the
 * input did (an absolute path that resolves to the root is "/", never
 * empty), and ends with "/" when the input ended with a separator and
 * at least one segment is left.
 *
 * The output is never longer than the input, and each byte is written
 * at or before the position it was read from, so the work is done in
 * place.
 *
 * Returns true exactly when the result differs from the input.
 *
 * ENH: Deal with UNC and drive letters?
 */
bool NormalisePath::normalize_path_inplace(std::string &val, const bool win) {
    const auto input_len = val.length();

    /* Need at least one byte to normalize */
    if (input_len == 0) return false;

    const auto is_sep = [win](char c) {
        return (c == '/') || (win && (c == '\\'));
    };

    std::string::size_type r = 0;     /* read position */
    std::string::size_type w = 0;     /* write position (w <= r) */
    std::string::size_type nseg = 0;  /* segments in the output */
    std::string::size_type nup = 0;   /* leading ".." kept in a relative path */
    bool converted = false;  /* a backslash separator was written as "/" */

    const bool absolute = is_sep(val[0]);
    const bool trailing = is_sep(val[input_len - 1]);

    if (absolute) {
        if (val[0] != '/') converted = true;
        val[w++] = '/';
    }
    const auto base = w;  /* first output position after the root slash */

    while (r < input_len) {
        /* Skip separators. */
        while ((r < input_len) && is_sep(val[r])) r++;
        if (r >= input_len) break;

        /* One segment: val[start .. start + len - 1]. */
        const auto start = r;
        while ((r < input_len) && !is_sep(val[r])) r++;
        const auto len = r - start;

        /* Self-reference: drop. */
        if ((len == 1) && (val[start] == '.')) {
            continue;
        }

        /* Back-reference. */
        if ((len == 2) && (val[start] == '.') && (val[start + 1] == '.')) {
            if (nseg > nup) {
                /* Remove the last segment and the separator before it. */
                nseg--;
                w--;
                while ((w > base) && (val[w] != '/')) w--;
                continue;
            }
            if (absolute) {
                /* Never go above the root. */
                continue;
            }
            /* Relative path with nothing left to remove: keep "..". */
            nup++;
        }

        /* Copy the segment (memmove: source and target may overlap). */
        if (nseg > 0) {
            if (val[start - 1] != '/') converted = true;
            val[w++] = '/';
        }
        if (w != start) std::memmove(&val[w], &val[start], len);
        w += len;
        nseg++;
    }

    if (trailing && (nseg > 0)) {
        if (val[input_len - 1] != '/') converted = true;
        val[w++] = '/';
    }

    /* Nothing was removed exactly when the length is unchanged; then the
     * only possible difference is a backslash written as "/".
     */
    const bool changed = (w != input_len) || converted;

    val.resize(w);
    return changed;
}


}  // namespace modsecurity::actions::transformations
