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

#include "src/request_body_processor/xml.h"

#include <list>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>

#include "src/utils/string.h"


namespace modsecurity {
namespace RequestBodyProcessor {

#ifdef WITH_LIBXML2

/*
* NodeData for parsing XML into args
*/
NodeData::NodeData() {
    has_child = false;
    text_is_set = false;
}

NodeData::~NodeData() {};

/*
* XMLNodes for parsing XML into args
*/
XMLNodes::XMLNodes(Transaction *transaction) 
    : nodes{},
    node_depth(0),
    currpath(""),
    currval(""),
    currval_is_set(false),
    m_transaction(transaction),
    parsing_ctx_arg(NULL),
    dtd_rejected(false)
    {}

XMLNodes::~XMLNodes() {};

/*
* SAX handler for parsing XML into args
*/
/*
 * Without entity substitution libxml2 hands an ampersand in an attribute
 * value ("&amp;" or "&#38;" in the body) to the SAX handler as the five
 * characters "&#38;"; the other predefined entities and character references
 * arrive decoded. Turn "&#38;" back into "&". A reference to any other entity
 * is not resolved by this parser and not decoded here: it is left to the ARGS
 * parser's getEntity handler, which reports it as a request body error.
 */
static std::string attributeValue(const char *value, size_t len) {
    std::string out;
    out.reserve(len);
    size_t i = 0;
    while (i < len) {
        if (value[i] == '&' && len - i >= 5
            && std::memcmp(value + i, "&#38;", 5) == 0) {
            out.push_back('&');
            i += 5;
        } else {
            out.push_back(value[i]);
            i++;
        }
    }
    return out;
}

/*
 * Copies a namespace URI (NULL for xmlns=""). libxml2 before 2.13 hands an
 * ampersand in it over as "&#38;" like in an attribute value; later
 * versions always decode namespace URIs.
 */
static std::string namespaceValue(const char *uri) {
    if (uri == nullptr) {
        return std::string();
    }
    if (std::atoi(xmlParserVersion) < 21300) {
        return attributeValue(uri, std::strlen(uri));
    }
    return std::string(uri);
}

/*
 * Tells whether the text is only the white space between two tags (line
 * ends, indentation).
 */
static bool isBlank(const std::string &text) {
    return text.find_first_not_of(" \t\r\n") == std::string::npos;
}

/*
 * Charges one argument against the budget of argument bytes. Going over it
 * stops parsing and is reported as a body processor error (see
 * ArgumentBudget).
 */
static bool chargeArgument(XMLNodes *xml_data, const std::string &name,
    const std::string &value) {
    if (xml_data->argument_budget.charge(name.size(), value.size())) {
        return true;
    }
    ms_dbg_a(xml_data->m_transaction, 4, "XML: "
        + xml_data->argument_budget.exceededMessage());
    if (xml_data->parsing_ctx_arg != NULL) {
        xmlStopParser(xml_data->parsing_ctx_arg);
    }
    return false;
}

class MSCSAXHandler {
    public:
        void onStartElement(void * ctx, const xmlChar *localname,
            int nb_namespaces, const xmlChar **namespaces,
            int nb_attributes, const xmlChar **attributes) {

            std::string name = reinterpret_cast<const char*>(localname);

            XMLNodes* xml_data = static_cast<XMLNodes*>(ctx);
            // the parent keeps the text it collected so far (mixed
            // content); it is restored when this child ends, so the
            // parent's own text stays together
            if (!xml_data->nodes.empty()) {
                const std::shared_ptr<NodeData>& parent = xml_data->nodes.back();
                parent->text = std::move(xml_data->currval);
                parent->text_is_set = xml_data->currval_is_set;
            }
            xml_data->nodes.push_back(std::make_shared<NodeData>());
            xml_data->node_depth++;
            // FIXME - later if we want to check the depth of XML tree
            /* if (max_depth > 0 && max_depth > xml_data->node_depth) {
                std::cout << "Depth of XML tree reached the given maximum value " << xml_data->node_depth << std::endl;
                exit(1);
            } */
            // if it's not the first (root) item, then append a '.'
            // note, the condition should always be true because there is always a pseudo root element: 'xml'
            if (xml_data->nodes.size() > 1) {
                xml_data->currpath.append(".");
                xml_data->nodes[xml_data->nodes.size()-2]->has_child = true;
            }
            xml_data->currpath.append(name);
            // set the current value empty
            // this is necessary because if there is any text between the tags (new line, etc)
            // it will be added to the current value
            xml_data->currval = "";
            xml_data->currval_is_set = false;

            // every namespace declaration becomes an argument named
            // <path>.@xmlns or <path>.@xmlns:<prefix>; libxml2 passes them
            // as (prefix, URI) pairs, not as attributes, and a parser that
            // is not namespace aware reads them as ordinary attributes
            for (int i = 0; i < nb_namespaces; i++) {
                const char *nsprefix =
                    reinterpret_cast<const char *>(namespaces[i * 2]);
                const char *nsuri =
                    reinterpret_cast<const char *>(namespaces[i * 2 + 1]);
                std::string argname = xml_data->currpath + ".@xmlns";
                if (nsprefix != nullptr) {
                    argname.append(":");
                    argname.append(nsprefix);
                }
                const std::string argvalue = namespaceValue(nsuri);
                if (chargeArgument(xml_data, argname, argvalue) == false) {
                    return;
                }
                if (xml_data->m_transaction->addArgument("XML", argname,
                        argvalue, 0) == false) {
                    if (xml_data->parsing_ctx_arg != NULL) {
                        xmlStopParser(xml_data->parsing_ctx_arg);
                    }
                    return;
                }
            }

            // every attribute becomes an argument named <path>.@<name>
            // (<path>.@<prefix>:<name> with a namespace prefix); libxml2
            // passes them as 5-tuples (localname, prefix, URI, value, value
            // end), and the value is not NUL terminated; the last
            // nb_defaulted ones are defaults from an <!ATTLIST> declaration,
            // which is part of the body as well (an external DTD is not
            // loaded here), and a parser that applies DTD defaults sees
            // them like written attributes
            for (int i = 0; i < nb_attributes; i++) {
                const char *attrname =
                    reinterpret_cast<const char *>(attributes[i * 5]);
                const char *attrprefix =
                    reinterpret_cast<const char *>(attributes[i * 5 + 1]);
                const char *value =
                    reinterpret_cast<const char *>(attributes[i * 5 + 3]);
                const char *valueend =
                    reinterpret_cast<const char *>(attributes[i * 5 + 4]);
                std::string argname = xml_data->currpath + ".@";
                if (attrprefix != nullptr) {
                    argname.append(attrprefix);
                    argname.append(":");
                }
                argname.append(attrname);
                const std::string argvalue =
                    attributeValue(value, valueend - value);
                if (chargeArgument(xml_data, argname, argvalue) == false) {
                    break;
                }
                if (xml_data->m_transaction->addArgument("XML", argname,
                        argvalue, 0) == false) {
                    if (xml_data->parsing_ctx_arg != NULL) {
                        xmlStopParser(xml_data->parsing_ctx_arg);
                    }
                    break;
                }
            }
        }

        void onEndElement(void * ctx, const xmlChar *localname) {
            std::string name = reinterpret_cast<const char*>(localname);
            XMLNodes* xml_data = static_cast<XMLNodes*>(ctx);
            const std::shared_ptr<NodeData>& nd = xml_data->nodes[xml_data->nodes.size()-1];
            // a leaf is added as argument; an element with children is
            // added too when its own text (mixed content) is more than the
            // white space between the tags
            if (nd->has_child == false || !isBlank(xml_data->currval)) {
                // every argument name repeats the names of all its parent
                // elements; going over the budget stops parsing and is
                // reported as a body processor error (see ArgumentBudget)
                if (xml_data->argument_budget.charge(xml_data->currpath.size(),
                        xml_data->currval.size()) == false) {
                    ms_dbg_a(xml_data->m_transaction, 4, "XML: "
                        + xml_data->argument_budget.exceededMessage());
                    if (xml_data->parsing_ctx_arg != NULL) {
                        xmlStopParser(xml_data->parsing_ctx_arg);
                    }
                } else if (xml_data->m_transaction->addArgument("XML", xml_data->currpath, xml_data->currval, 0) == false
		        && xml_data->parsing_ctx_arg != NULL) {
                    // the number of arguments reached the limit: stop parsing
                    xmlStopParser(xml_data->parsing_ctx_arg);
                }
            }
            if (xml_data->currpath.length() > 0) {
                // set an offset to store whether this is the first item, in order to know whether to remove the '.'
                int offset = (xml_data->nodes.size() > 1) ? 1 : 0;
                xml_data->currpath.erase(xml_data->currpath.length() - (name.length()+offset));
            }
            xml_data->nodes.pop_back();
            xml_data->node_depth--;
            // continue with the text the parent collected before this child
            if (!xml_data->nodes.empty()) {
                const std::shared_ptr<NodeData>& parent = xml_data->nodes.back();
                xml_data->currval = std::move(parent->text);
                xml_data->currval_is_set = parent->text_is_set;
                parent->text.clear();
                parent->text_is_set = false;
            } else {
                xml_data->currval = "";
                xml_data->currval_is_set = false;
            }
        }

        void onCharacters(void *ctx, const xmlChar *ch, int len) {
            XMLNodes* xml_data = static_cast<XMLNodes*>(ctx);
            std::string content(reinterpret_cast<const char *>(ch), len);

            // libxml2 SAX parser will call this function multiple times
            // during the parsing of a single node, if the value has multibyte
            // characters, so we need to concatenate the values
            if (xml_data->currval_is_set == false) {
                xml_data->currval = content;
                xml_data->currval_is_set = true;
            } else {
                xml_data->currval += content;
            }
        }
};

extern "C" {
    void MSC_startElement(void *userData,
        const xmlChar *name,
        const xmlChar *prefix,
        const xmlChar *URI,
        int nb_namespaces,
        const xmlChar **namespaces,
        int nb_attributes,
        int nb_defaulted,
        const xmlChar **attributes) {

            MSCSAXHandler* handler = static_cast<MSCSAXHandler*>(userData);
            handler->onStartElement(userData, name, nb_namespaces,
                namespaces, nb_attributes, attributes);
    }

    void MSC_endElement(
        void *userData,
        const xmlChar *name,
        const xmlChar* prefix,
        const xmlChar* URI) {

            MSCSAXHandler* handler = static_cast<MSCSAXHandler*>(userData);
            handler->onEndElement(userData, name);
    }

    void MSC_xmlcharacters(void *userData, const xmlChar *ch, int len) {
        MSCSAXHandler* handler = static_cast<MSCSAXHandler*>(userData);
        handler->onCharacters(userData, ch, len);
    }

    /*
     * The ARGS parser does not resolve entities: libxml2 asks this handler
     * for every reference to an entity other than the five predefined ones,
     * in element text and in attribute values. When the DOCTYPE has an
     * external identifier, or the internal subset has a parameter entity
     * reference (hasPErefs), libxml2 only warns about an entity it cannot
     * find and goes on without its text, so the text would silently be
     * missing from the argument while the application may expand it. Such
     * a reference is reported as a parse error of the document for ARGS
     * when the parse completes. References in attribute values are reported
     * as well: with the attribute fix of the same release attribute values
     * become ARGS too (<path>.@<name>), and would lose the text the same way. The parser is not stopped, so
     * the rest of the document still reaches ARGS for rules that do not
     * deny on REQBODY_ERROR. Inside the DTD (inSubset) libxml2 also calls
     * this handler for each entity declaration; those are not references
     * in the document.
     */
    xmlEntityPtr MSC_getEntity(void *userData, const xmlChar *name) {
        XMLNodes* xml_data = static_cast<XMLNodes*>(userData);
        if (xml_data->parsing_ctx_arg != NULL
            && xml_data->parsing_ctx_arg->inSubset != 0) {
            return NULL;
        }
        // keep the first one for the error message
        if (xml_data->unresolved_entity.empty()) {
            xml_data->unresolved_entity = utils::string::toHexIfNeeded(
                reinterpret_cast<const char *>(name));
        }
        return NULL;
    }
}

namespace {

const char *kInternalSubsetError = "XML: DTD internal subset is not allowed.";

/*
 * A request body with an internal DTD subset is refused: its entity and
 * attribute-list declarations would make the tree (and the ARGS view)
 * differ from what the application's parser reads, and expanding them costs
 * memory and CPU. Every internal subset is refused, an empty one too; a
 * DOCTYPE with only an external identifier is accepted (the external subset
 * is never loaded). The parser is stopped at the DOCTYPE, so nothing after
 * it is parsed.
 *
 * libxml2 calls internalSubset right after the DOCTYPE name and external
 * identifier; the next byte is '[' when an internal subset follows.
 */
bool doctypeHasInternalSubset(xmlParserCtxtPtr ctxt) {
    return ctxt != nullptr && ctxt->input != nullptr
        && ctxt->input->cur != nullptr && *ctxt->input->cur == '[';
}

void rejectInternalSubset(bool *flag, xmlParserCtxtPtr ctxt) {
    *flag = true;
    if (ctxt != nullptr) {
        xmlStopParser(ctxt);
    }
}

/* Tree parser: userData is the parser context, _private the xml_data. */
void treeOnInternalSubset(void *ctx, const xmlChar *name,
    const xmlChar *ExternalID, const xmlChar *SystemID) {
    xmlParserCtxtPtr ctxt = static_cast<xmlParserCtxtPtr>(ctx);
    xml_data *data = static_cast<xml_data *>(ctxt->_private);
    if (doctypeHasInternalSubset(ctxt)) {
        rejectInternalSubset(&data->dtd_rejected, ctxt);
        return;
    }
    xmlSAX2InternalSubset(ctx, name, ExternalID, SystemID);
}

/* Defence in depth: the parser stops at the DOCTYPE, so no declaration
 * reaches these handlers; if one ever did, it is refused as well. */
void treeOnEntityDecl(void *ctx, const xmlChar *name, int type,
    const xmlChar *publicId, const xmlChar *systemId, xmlChar *content) {
    xmlParserCtxtPtr ctxt = static_cast<xmlParserCtxtPtr>(ctx);
    xml_data *data = static_cast<xml_data *>(ctxt->_private);
    rejectInternalSubset(&data->dtd_rejected, ctxt);
}

void treeOnAttributeDecl(void *ctx, const xmlChar *elem,
    const xmlChar *fullname, int type, int def,
    const xmlChar *defaultValue, xmlEnumerationPtr tree) {
    xmlParserCtxtPtr ctxt = static_cast<xmlParserCtxtPtr>(ctx);
    xml_data *data = static_cast<xml_data *>(ctxt->_private);
    if (tree != nullptr) {
        xmlFreeEnumeration(tree);
    }
    rejectInternalSubset(&data->dtd_rejected, ctxt);
}

/* ARGS (SAX) parser: userData is the XMLNodes state. */
void argsOnInternalSubset(void *ctx, const xmlChar *name,
    const xmlChar *ExternalID, const xmlChar *SystemID) {
    XMLNodes *nodes = static_cast<XMLNodes *>(ctx);
    if (doctypeHasInternalSubset(nodes->parsing_ctx_arg)) {
        rejectInternalSubset(&nodes->dtd_rejected, nodes->parsing_ctx_arg);
    }
}

void argsOnEntityDecl(void *ctx, const xmlChar *name, int type,
    const xmlChar *publicId, const xmlChar *systemId, xmlChar *content) {
    XMLNodes *nodes = static_cast<XMLNodes *>(ctx);
    rejectInternalSubset(&nodes->dtd_rejected, nodes->parsing_ctx_arg);
}

void argsOnAttributeDecl(void *ctx, const xmlChar *elem,
    const xmlChar *fullname, int type, int def,
    const xmlChar *defaultValue, xmlEnumerationPtr tree) {
    XMLNodes *nodes = static_cast<XMLNodes *>(ctx);
    if (tree != nullptr) {
        xmlFreeEnumeration(tree);
    }
    rejectInternalSubset(&nodes->dtd_rejected, nodes->parsing_ctx_arg);
}

/*
 * libxml2 implements XML 1.0 only: a document declared as another 1.x
 * version is parsed by the 1.0 rules with only a warning. XML 1.1 reads
 * U+0085 and U+2028 as line ends (white space), XML 1.0 does not, so an
 * XML 1.1 application would read the body differently from the rules.
 * Only version 1.0 (or no XML declaration) is accepted.
 */
bool versionIsSupported(xmlParserCtxtPtr ctxt) {
    return ctxt->version == nullptr
        || xmlStrEqual(ctxt->version, reinterpret_cast<const xmlChar *>("1.0"));
}

/*
 * Character encodings accepted for an XML request body, by family. libxml2
 * decodes the body in the encoding its first bytes show or its XML
 * declaration names; one that does not read the ASCII bytes as ASCII
 * (7-bit national variants such as KOI-7 or ISO646-DE, EBCDIC code pages,
 * UTF-7, multi-byte sets whose bytes after the first can be ASCII, such as
 * Shift_JIS, Big5, GBK, GB18030 or ISO-2022) turns markup-free ASCII text
 * into other letters, so the rules would read something else than an
 * application that decodes the body as UTF-8 or by its Content-Type. Names
 * are compared upper case and without punctuation ("utf-8", "UTF8" and
 * "Utf_8" are the same).
 */
enum class EncodingFamily { Refused, Ascii, Utf16, Ucs4 };

const char *const kAsciiEncodings[] = {
    "UTF8",
    "USASCII", "ASCII",
    "ISOLATIN1", "LATIN1", "LATIN2", "LATIN3", "LATIN4", "LATIN5",
    "LATIN6", "LATIN7", "LATIN8", "LATIN9", "LATIN10",
    "ISO88591", "ISO88592", "ISO88593", "ISO88594", "ISO88595",
    "ISO88596", "ISO88597", "ISO88598", "ISO88599", "ISO885910",
    "ISO885911", "ISO885913", "ISO885914", "ISO885915", "ISO885916",
    "WINDOWS1250", "WINDOWS1251", "WINDOWS1252", "WINDOWS1253",
    "WINDOWS1254", "WINDOWS1255", "WINDOWS1256", "WINDOWS1257",
    "WINDOWS1258", "WINDOWS874",
    "CP1250", "CP1251", "CP1252", "CP1253", "CP1254", "CP1255",
    "CP1256", "CP1257", "CP1258", "CP874",
    "KOI8R", "KOI8U",
    "TIS620",
    // multi-byte, but every byte of a multi-byte character is >= 0x80
    "EUCJP", "EUCKR", "EUCCN", "GB2312",
};

const char *const kUtf16Encodings[] = {
    "UTF16", "UTF16LE", "UTF16BE", "UCS2", "UCS2LE", "UCS2BE",
    "ISO10646UCS2",
};

const char *const kUcs4Encodings[] = {
    "UCS4", "UCS4LE", "UCS4BE", "ISO10646UCS4", "UTF32", "UTF32LE",
    "UTF32BE",
};

template <size_t N>
bool nameIn(const std::string &name, const char *const (&list)[N]) {
    for (const char *entry : list) {
        if (name == entry) {
            return true;
        }
    }
    return false;
}

/* The family of an encoding name, Refused if it is not accepted. */
EncodingFamily encodingFamily(const char *encoding) {
    std::string name;
    for (const char *p = encoding; *p != '\0'; p++) {
        char c = *p;
        if (c >= 'a' && c <= 'z') {
            c = static_cast<char>(c - 'a' + 'A');
        }
        if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) {
            if (name.size() >= 31) {
                return EncodingFamily::Refused;
            }
            name.push_back(c);
        }
    }
    if (nameIn(name, kAsciiEncodings)) {
        return EncodingFamily::Ascii;
    }
    if (nameIn(name, kUtf16Encodings)) {
        return EncodingFamily::Utf16;
    }
    if (nameIn(name, kUcs4Encodings)) {
        return EncodingFamily::Ucs4;
    }
    return EncodingFamily::Refused;
}

/*
 * The family the first bytes of the body show, as libxml2 detects it: a
 * UTF-16 or UCS-4 byte order mark or "<?" in UTF-16 / UCS-4; "<?xm" in
 * EBCDIC is refused; anything else is read as ASCII-compatible.
 */
EncodingFamily bodyFamily(const xml_data &data) {
    switch (xmlDetectCharEncoding(data.head, static_cast<int>(data.head_len))) {
        case XML_CHAR_ENCODING_UTF16LE:
        case XML_CHAR_ENCODING_UTF16BE:
            return EncodingFamily::Utf16;
        case XML_CHAR_ENCODING_UCS4LE:
        case XML_CHAR_ENCODING_UCS4BE:
        case XML_CHAR_ENCODING_UCS4_2143:
        case XML_CHAR_ENCODING_UCS4_3412:
            return EncodingFamily::Ucs4;
        case XML_CHAR_ENCODING_EBCDIC:
            return EncodingFamily::Refused;
        default:
            return EncodingFamily::Ascii;
    }
}

/*
 * Tells whether the body is in an accepted encoding. This is decided from
 * the body, not from names alone: the first bytes of the body must show an
 * accepted family, and both the encoding the XML declaration names (if
 * any) and the decoder libxml2 actually used (none means UTF-8) must be of
 * that same family. So EBCDIC is refused whatever the declaration says,
 * and so is a UTF-16 or UCS-4 declaration inside a prolog that starts in
 * ASCII.
 */
bool encodingIsAllowed(const xml_data &data, xmlParserCtxtPtr ctxt) {
    EncodingFamily family = bodyFamily(data);
    const char *decoder = "UTF-8";

    if (family == EncodingFamily::Refused) {
        return false;
    }
    if (ctxt->encoding != nullptr
        && encodingFamily(reinterpret_cast<const char *>(ctxt->encoding))
            != family) {
        return false;
    }
    // after libxml2 stopped the parse (a fatal error, or xmlStopParser()),
    // libxml2 before 2.14 has freed the input buffer and its decoder: the
    // first bytes and the declared name are all there is to check then
    if (ctxt->input == nullptr || ctxt->input->buf == nullptr) {
        return true;
    }
    if (ctxt->input->buf->encoder != nullptr
        && ctxt->input->buf->encoder->name != nullptr) {
        decoder = ctxt->input->buf->encoder->name;
    }
    return encodingFamily(decoder) == family;
}

}  // namespace

XML::XML(Transaction *transaction)
    : m_transaction(transaction) {
    m_data.doc = NULL;
    m_data.parsing_ctx = NULL;
    m_data.sax_handler = NULL;
    m_data.xml_error = "";
    m_data.parsing_ctx_arg = NULL;
    m_data.xml_parser_state = NULL;
}


XML::~XML() {
    if (m_data.parsing_ctx != NULL) {
        xmlFreeParserCtxt(m_data.parsing_ctx);
        m_data.parsing_ctx = NULL;
    }
    freeArgsParserCtx();
    if (m_data.doc != NULL) {
        xmlFreeDoc(m_data.doc);
        m_data.doc = NULL;
    }
}


void XML::freeArgsParserCtx() {
    if (m_data.parsing_ctx_arg != nullptr) {
        /* Even in SAX mode libxml2 creates myDoc to keep the internal
         * general entity declarations of the DTD in, and xmlFreeParserCtxt()
         * does not free it. A body with an internal subset is now refused
         * before any declaration is parsed, so this is defensive cleanup:
         * libxml2 before 2.13 never frees it itself in a push parse; later
         * versions do, but not after a well-formedness error or
         * xmlStopParser(). */
        if (m_data.parsing_ctx_arg->myDoc != nullptr) {
            xmlFreeDoc(m_data.parsing_ctx_arg->myDoc);
            m_data.parsing_ctx_arg->myDoc = nullptr;
        }
        xmlFreeParserCtxt(m_data.parsing_ctx_arg);
        m_data.parsing_ctx_arg = nullptr;
    }
    if (m_data.xml_parser_state) {
        m_data.xml_parser_state->parsing_ctx_arg = nullptr;
    }
}

bool XML::init() {
    //xmlParserInputBufferCreateFilenameFunc entity;
    if (m_transaction->m_rules->m_secXMLExternalEntity
        == RulesSetProperties::TrueConfigBoolean) {
        /*entity = */xmlParserInputBufferCreateFilenameDefault(
            __xmlParserInputBufferCreateFilename);
    } else {
        /*entity = */xmlParserInputBufferCreateFilenameDefault(
            this->unloadExternalEntity);
    }
    if (m_transaction->m_secXMLParseXmlIntoArgs
        == RulesSetProperties::TrueConfigXMLParseXmlIntoArgs ||
        m_transaction->m_secXMLParseXmlIntoArgs
        == RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs) {
        ms_dbg_a(m_transaction, 9,
                "XML: SecParseXmlIntoArgs is set to " \
                + RulesSetProperties::configXMLParseXmlIntoArgsString(static_cast<RulesSetProperties::ConfigXMLParseXmlIntoArgs>(m_transaction->m_secXMLParseXmlIntoArgs)));
        m_data.sax_handler = std::make_unique<xmlSAXHandler>();
        memset(m_data.sax_handler.get(), 0, sizeof(xmlSAXHandler));

        m_data.sax_handler->initialized = XML_SAX2_MAGIC;
        m_data.sax_handler->startElementNs = &MSC_startElement;
        m_data.sax_handler->endElementNs = &MSC_endElement;
        m_data.sax_handler->characters = &MSC_xmlcharacters;
        m_data.sax_handler->internalSubset = &argsOnInternalSubset;
        m_data.sax_handler->entityDecl = &argsOnEntityDecl;
        m_data.sax_handler->attributeDecl = &argsOnAttributeDecl;
        m_data.sax_handler->getEntity = &MSC_getEntity;

        // set the parser state struct
        m_data.xml_parser_state                  = std::make_unique<XMLNodes>(m_transaction);
        m_data.xml_parser_state->node_depth      = 0;
        m_data.xml_parser_state->currval         = "";
        // the XML will contain at least one node, which is the pseudo root node 'xml'
        m_data.xml_parser_state->currpath        = "xml.";
    }

    return true;
}


xmlParserInputBufferPtr XML::unloadExternalEntity(const char *URI,
    xmlCharEncoding enc) {
    return NULL;
}


bool XML::processChunk(const char *buf, unsigned int size,
    std::string *error) {
    // keep the first bytes of the body: they show the encoding family the
    // document is in (see encodingIsAllowed())
    if (size > 0 && m_data.head_len < sizeof(m_data.head)) {
        unsigned int n = static_cast<unsigned int>(sizeof(m_data.head))
            - m_data.head_len;
        if (n > size) {
            n = size;
        }
        memcpy(m_data.head + m_data.head_len, buf, n);
        m_data.head_len += n;
    }

    if (m_data.xml_parser_state) {
        m_data.xml_parser_state->argument_budget.addBodyBytes(size);
    }

    /* We want to initialise our parsing context here, to
     * enable us to pass it the first chunk of data so that
     * it can attempt to auto-detect the encoding.
     */
    if (m_data.parsing_ctx == NULL && m_data.parsing_ctx_arg == NULL) {
        /* First invocation. */

        ms_dbg_a(m_transaction, 4, "XML: Initialising parser.");

        /* NOTE When Sax interface is used libxml will not
         *      create the document object, but we need it.

        msr->xml->sax_handler = (xmlSAXHandler *)apr_pcalloc(msr->mp,
            sizeof(xmlSAXHandler));
        if (msr->xml->sax_handler == NULL) return -1;
        msr->xml->sax_handler->error = xml_receive_sax_error;
        msr->xml->sax_handler->warning = xml_receive_sax_error;
        msr->xml->parsing_ctx = xmlCreatePushParserCtxt(msr->xml->sax_handler,
            msr, buf, size, "body.xml");

        */

        if (m_transaction->m_secXMLParseXmlIntoArgs
            != RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs) {
            m_data.parsing_ctx = xmlCreatePushParserCtxt(NULL, NULL,
                buf, size, "body.xml");

            if (m_data.parsing_ctx == NULL) {
                ms_dbg_a(m_transaction, 4,
                    "XML: Failed to create parsing context.");
                error->assign("XML: Failed to create parsing context.");
                return false;
            }
            // disable parser errors being printed to stderr; never fetch
            // anything over the network; never load the external subset,
            // validate or substitute entities, whatever the process-wide
            // libxml2 defaults are (the options not given are turned off)
            xmlCtxtUseOptions(m_data.parsing_ctx,
                XML_PARSE_NOWARNING | XML_PARSE_NOERROR | XML_PARSE_NONET);
            // the context owns its copy of the default SAX2 handler
            m_data.parsing_ctx->sax->externalSubset = nullptr;
            m_data.parsing_ctx->_private = &m_data;
            m_data.parsing_ctx->sax->internalSubset = &treeOnInternalSubset;
            m_data.parsing_ctx->sax->entityDecl = &treeOnEntityDecl;
            m_data.parsing_ctx->sax->attributeDecl = &treeOnAttributeDecl;
        }

        if (m_transaction->m_secXMLParseXmlIntoArgs
            == RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs ||
            m_transaction->m_secXMLParseXmlIntoArgs
            == RulesSetProperties::TrueConfigXMLParseXmlIntoArgs) {
            m_data.parsing_ctx_arg = xmlCreatePushParserCtxt(
                m_data.sax_handler.get(),
                m_data.xml_parser_state.get(),
                buf,
                size,
                NULL);
            if (m_data.parsing_ctx_arg == NULL) {
                error->assign("XML: Failed to create parsing context for ARGS.");
                return false;
            }
            // disable parser errors being printed to stderr; never fetch
            // anything over the network; never load the external subset,
            // validate or substitute entities
            xmlCtxtUseOptions(m_data.parsing_ctx_arg,
                XML_PARSE_NOWARNING | XML_PARSE_NOERROR | XML_PARSE_NONET);
            // the attribute values handed to the SAX handlers depend on
            // entity substitution (see attributeValue()); the context takes
            // it from the process-wide default, which another module in
            // the same process may have turned on
            // (xmlSubstituteEntitiesDefault()); this parser never
            // substitutes entities
#if LIBXML_VERSION >= 21400
            xmlCtxtSetOptions(m_data.parsing_ctx_arg,
                xmlCtxtGetOptions(m_data.parsing_ctx_arg) & ~XML_PARSE_NOENT);
#else
            m_data.parsing_ctx_arg->replaceEntities = 0;
            m_data.parsing_ctx_arg->options &= ~XML_PARSE_NOENT;
#endif
            // the SAX callback (onEndElement) stops parsing through this
            // context when SecArgumentsLimit is hit; it must be set here,
            // not only in the multi-chunk branch below.
            m_data.xml_parser_state->parsing_ctx_arg = m_data.parsing_ctx_arg;
        }

        return true;
    }

    /* Not a first invocation. */
    if (m_data.parsing_ctx != NULL &&
        m_transaction->m_secXMLParseXmlIntoArgs
        != RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs) {
        // libxml2 can stop on an input it cannot decode without clearing
        // wellFormed, so its return value is checked too
        int rc = xmlParseChunk(m_data.parsing_ctx, buf, size, 0);
        if (m_data.xml_parser_state) {
            m_data.xml_parser_state->parsing_ctx_arg = m_data.parsing_ctx_arg;
        }
        if (m_data.dtd_rejected) {
            error->assign(kInternalSubsetError);
            ms_dbg_a(m_transaction, 4, kInternalSubsetError);
            return false;
        }
        if (rc != 0 || m_data.parsing_ctx->wellFormed != 1) {
            error->assign("XML: Failed to parse document.");
            ms_dbg_a(m_transaction, 4, "XML: Failed to parse document.");
            return false;
        }
    }

    if (m_data.parsing_ctx_arg != NULL &&
        (
            m_transaction->m_secXMLParseXmlIntoArgs
              == RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs
            ||
            m_transaction->m_secXMLParseXmlIntoArgs
              == RulesSetProperties::TrueConfigXMLParseXmlIntoArgs)
        ) {
        int rc = xmlParseChunk(m_data.parsing_ctx_arg, buf, size, 0);
        if (m_data.xml_parser_state->dtd_rejected) {
            error->assign(kInternalSubsetError);
            ms_dbg_a(m_transaction, 4, kInternalSubsetError);
            return false;
        }
        // an unresolved entity reference is reported by complete(), after
        // the rest of the document has been parsed into ARGS
        if (rc != 0 || m_data.parsing_ctx_arg->wellFormed != 1) {
            error->assign("XML: Failed to parse document for ARGS.");
            ms_dbg_a(m_transaction, 4, "XML: Failed to parse document for ARGS.");
            return false;
        }
    }

    return true;
}


bool XML::complete(std::string *error) {
    /* Only if we have a context, meaning we've done some work. */
    if (m_data.parsing_ctx != NULL || m_data.parsing_ctx_arg != NULL) {
        if (m_data.parsing_ctx != NULL &&
            m_transaction->m_secXMLParseXmlIntoArgs
            != RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs) {
            /* This is how we signal the end of parsing to libxml. */
            int rc = xmlParseChunk(m_data.parsing_ctx, NULL, 0, 1);

            /* Preserve the results for our reference. */
            m_data.well_formed = m_data.parsing_ctx->wellFormed;
            if (m_data.dtd_rejected) {
                m_data.well_formed = 0;
            }
            m_data.doc = m_data.parsing_ctx->myDoc;
            /* libxml2 can stop on an input it cannot decode without
             * clearing wellFormed, with no document or with only the part
             * read before the error: that is not a successful parse either. */
            if (rc != 0 || m_data.doc == NULL) {
                m_data.well_formed = 0;
            }
            bool version_ok = versionIsSupported(m_data.parsing_ctx);
            bool encoding_ok = encodingIsAllowed(m_data, m_data.parsing_ctx);

            /* Clean up everything else. */
            xmlFreeParserCtxt(m_data.parsing_ctx);
            m_data.parsing_ctx = NULL;
            ms_dbg_a(m_transaction, 4, "XML: Parsing complete (well_formed " \
                + std::to_string(m_data.well_formed) + ").");

            if (m_data.dtd_rejected) {
                error->assign(kInternalSubsetError);
                ms_dbg_a(m_transaction, 4, kInternalSubsetError);
                freeArgsParserCtx();
                return false;
            }
            // checked first: a body in a refused encoding is refused also
            // when libxml2 could not decode it (no such converter)
            if (!encoding_ok) {
                // a request body error (REQBODY_ERROR is the signal): the
                // tree is dropped, so XML is empty, and well_formed is
                // cleared for @validateDTD / @validateSchema. The ARGS
                // parser is not finished, so with SecParseXmlIntoArgs On
                // the body adds no ARGS; with OnlyArgs (below) the SAX
                // parser has already added them when the encoding is known.
                m_data.well_formed = 0;
                xmlFreeDoc(m_data.doc);
                m_data.doc = NULL;
                error->assign("XML: Unsupported character encoding.");
                ms_dbg_a(m_transaction, 4, "XML: Unsupported character encoding.");
                freeArgsParserCtx();
                return false;
            }
            if (m_data.well_formed != 1) {
                error->assign("XML: Failed to parse document.");
                ms_dbg_a(m_transaction, 4, "XML: Failed to parse document.");
                freeArgsParserCtx();
                return false;
            }
            if (!version_ok) {
                // a request body error (REQBODY_ERROR is the signal): the
                // tree is dropped, so XML is empty, and well_formed is
                // cleared for @validateDTD / @validateSchema. The ARGS
                // parser is not finished, so with SecParseXmlIntoArgs On
                // the body adds no ARGS; with OnlyArgs (below) the SAX
                // parser has already added them when the version is known.
                m_data.well_formed = 0;
                xmlFreeDoc(m_data.doc);
                m_data.doc = NULL;
                error->assign("XML: Unsupported XML version (only 1.0 is accepted).");
                ms_dbg_a(m_transaction, 4, "XML: Unsupported XML version (only 1.0 is accepted).");
                freeArgsParserCtx();
                return false;
            }
        }
        if (m_data.parsing_ctx_arg != NULL &&
            (
                m_transaction->m_secXMLParseXmlIntoArgs
                  == RulesSetProperties::OnlyArgsConfigXMLParseXmlIntoArgs
                  ||
                m_transaction->m_secXMLParseXmlIntoArgs
                  == RulesSetProperties::TrueConfigXMLParseXmlIntoArgs)
            ) {
            /* This is how we signale the end of parsing to libxml. */
            int rc = xmlParseChunk(m_data.parsing_ctx_arg, NULL, 0, 1);
            if (m_data.xml_parser_state->dtd_rejected) {
                error->assign(kInternalSubsetError);
                ms_dbg_a(m_transaction, 4, kInternalSubsetError);
                freeArgsParserCtx();
                return false;
            }
            if (!encodingIsAllowed(m_data, m_data.parsing_ctx_arg)) {
                error->assign("XML: Unsupported character encoding.");
                ms_dbg_a(m_transaction, 4, "XML: Unsupported character encoding.");
                freeArgsParserCtx();
                return false;
            }
            // checked apart from rc: whatever xmlStopParser() makes
            // libxml2 return, the arguments are incomplete
            if (m_data.xml_parser_state->argument_budget.exceeded()) {
                error->assign("XML: " + m_data.xml_parser_state->argument_budget.exceededMessage());
                freeArgsParserCtx();
                return false;
            }
            if (rc != 0
                || !m_data.xml_parser_state->unresolved_entity.empty()) {
                // a parse or limit failure takes precedence over an
                // unresolved entity reference, as in v2
                if (m_data.xml_error != "") {
                    error->assign(m_data.xml_error);
                }
                else if (rc != 0) {
                    error->assign("XML: Failed to parse document for ARGS.");
                }
                else {
                    error->assign("XML: Unresolved entity reference '"
                        + m_data.xml_parser_state->unresolved_entity
                        + "' in document for ARGS.");
                }
                freeArgsParserCtx();
                return false;
            }
            if (!versionIsSupported(m_data.parsing_ctx_arg)) {
                error->assign("XML: Unsupported XML version (only 1.0 is accepted).");
                ms_dbg_a(m_transaction, 4, "XML: Unsupported XML version (only 1.0 is accepted).");
                freeArgsParserCtx();
                return false;
            }
            freeArgsParserCtx();
        }
    }

    return true;
}

#endif

}  // namespace RequestBodyProcessor
}  // namespace modsecurity
