
<img src="https://github.com/owasp-modsecurity/ModSecurity/raw/v3/master/others/modsec.png" width="50%">

[![Quality Assurance](https://github.com/owasp-modsecurity/ModSecurity-nginx/actions/workflows/test.yml/badge.svg)](https://github.com/owasp-modsecurity/ModSecurity-nginx/actions/workflows/test.yml)


The ModSecurity-nginx connector is the connection point between nginx and libmodsecurity (ModSecurity v3). Said another way, this project provides a communication channel between nginx and libmodsecurity. This connector is required to use LibModSecurity with nginx. 

The ModSecurity-nginx connector takes the form of an nginx module. The module simply serves as a layer of communication between nginx and ModSecurity.

Notice that this project depends on libmodsecurity rather than ModSecurity (version 2.9 or less).

### What is the difference between this project and the old ModSecurity add-on for nginx?

The old version uses ModSecurity standalone, which is a wrapper for
Apache internals to link ModSecurity to nginx. This current version is closer
to nginx, consuming the new libmodsecurity which is no longer dependent on
Apache. As a result, this current version has less dependencies, fewer bugs, and is faster. In addition, some new functionality is also provided - such as the possibility of use of global rules configuration with per directory/location customizations (e.g. SecRuleRemoveById).


# Compilation

Before compile this software make sure that you have libmodsecurity installed.
You can download it from the [ModSecurity git repository](https://github.com/owasp-modsecurity/ModSecurity). For information pertaining to the compilation and installation of libmodsecurity please consult the documentation provided along with it.

With libmodsecurity installed, you can proceed with the installation of the ModSecurity-nginx connector, which follows the nginx third-party module installation procedure. From the nginx source directory:

```
./configure --add-module=/path/to/ModSecurity-nginx
```

Or, to build a dynamic module:

```
./configure --add-dynamic-module=/path/to/ModSecurity-nginx --with-compat
```

Note that when building a dynamic module, your nginx source version
needs to match the version of nginx you're compiling this for.

If libmodsecurity is not installed in the system library path or in
`/usr/local/modsecurity`, point the build at it with the `MODSECURITY_INC` and
`MODSECURITY_LIB` environment variables. If libyajl is also in a non-standard
location, set `YAJL_LIB` to the directory that contains it (not to the library
file); `YAJL_LIB` is only honoured together with `MODSECURITY_INC` /
`MODSECURITY_LIB` and is ignored when the library is auto-discovered (including
from `/usr/local/modsecurity`). `config` turns it into `-L`/`-lyajl` linker
flags, so it does not work for MSVC builds. On Linux, set
`NGX_IGNORE_RPATH=YES` to avoid embedding the library path in the resulting
binary; the dynamic loader then has to find libmodsecurity at runtime, for
example through `ld.so.conf` or `LD_LIBRARY_PATH`. On platforms where nginx
uses `-R` (such as Solaris), the path is always embedded.

For building on Windows with MSVC, see [win32/README.md](win32/README.md).

Further information about building nginx third-party modules is available [here](https://nginx.org/en/docs/dev/development_guide.html#adding_new_modules).


# Usage

ModSecurity for nginx extends your nginx configuration directives.
It adds six new directives and they are:

modsecurity
-----------
**syntax:** *modsecurity on | off*

**context:** *http, server, location*

**default:** *off*

Turns on or off ModSecurity functionality.
Note that this configuration directive is no longer related to the SecRule state.
Instead, it now serves solely as an nginx flag to enable or disable the module.

The setting of the location that handles a request applies to its whole
response, including the content its subrequests add to it, such as SSI
includes. A location with `modsecurity off` that is reached only through such a
subrequest is still inspected as part of the including response. The included
content cannot be left out of the inspection on its own: a setting or exclusion
in the including location (for example `SecResponseBodyAccess Off` in its
`modsecurity_rules`, or a rule with `ctl:ruleRemoveById`) applies to its whole
response.

While ModSecurity is on for a request, the output of its subrequests (SSI
includes, `slice`) is read into memory instead of being sent with `sendfile`,
even when its type is not inspected. When the response's type is inspected
(its Content-Type is listed in `SecResponseBodyMimeType`), that output counts
toward `SecResponseBodyLimit`: with `SecResponseBodyLimitAction Reject`, a
response with large included or sliced content is cut off once it reaches the
limit, so check the limit for such setups.

ModSecurity inspects the request (phases 1 and 2) in the access phase of nginx, after `limit_req` and `limit_conn`.
With `satisfy any`, an access module whose handler runs before the connector's can admit the client and end the access phase first; an access module loaded with `load_module` usually does, whatever the order of the `load_module` lines.
ModSecurity then inspects the request in the precontent phase, before `try_files` and `mirror`, unless another module loaded with `load_module` ends that phase or the request in its own precontent handler first.
nginx versions older than 1.13.4 have no precontent phase: there, under `satisfy any`, ModSecurity does not inspect the request in a location where such a module admits the client.
A request that has not been inspected yet then goes uninspected, and one that an internal redirect (such as `try_files` or `error_page`) brought there from a location with other ModSecurity rules is inspected only with the rules of that earlier location.

When nginx fails to read a request body that is already being read (an
invalid chunk, or a chunked or HTTP/2 body that goes over
`client_max_body_size`), it redirects the request to the `error_page` target
without inspecting the body. When the client aborts or times out, only a
`post_action` target is run. The part of the body that was read is inspected
only when the target is processed, and only if the target has
`modsecurity on`.
A target that can forward the request body (`proxy_pass`, `fastcgi_pass`,
`grpc_pass`, `uwsgi_pass`, `scgi_pass`) must therefore keep `modsecurity on`.
Otherwise the partial body reaches the backend without phase 2 inspection.
On that target, the phase 2 verdict on the partial body is enforced. A body
that fails to parse because it was cut short (for example, a multipart body
without its final boundary) can then be denied by a `REQBODY_ERROR` rule, and
the client gets that deny instead of the configured error page.

Once ModSecurity has ended a request (a deny or a redirect in any phase up to
phase 3, or a 500 of the module), nginx can run the request through its
phases again: an `error_page` for that status to a named location, or a
`post_action`. The request is then still the one that was ended, with its
method, URI, headers and body. ModSecurity ends it again with the same
status, and nginx answers with its own page for it, not with an
`error_page`. This happens in the named or `post_action` location and in
every location the request is sent on to from there (`rewrite ... last`,
`if`, `try_files`), whether ModSecurity is on or off there, unless the
location sets `modsecurity off` itself (or a location that encloses it
does). `modsecurity off` at the server or http level does not count. The status comes from the location that ended
the request, so the rules of the named location do not change it: it is
ended again even if they set `SecRuleEngine DetectionOnly`. A `return` in
the named location, or a `rewrite` with `redirect` or `permanent`, still
answers, as it runs before ModSecurity. Everything else is replaced by
nginx's page: a static page (`rewrite ^ /403.html break;`), `try_files`,
`proxy_pass`, `fastcgi_pass` and the like. To serve a custom page for a
ModSecurity deny from a named location, set `modsecurity off` in it; that
location then gets the request as the client sent it, body included. If it
sends the request on to another location (for example the last parameter
of `try_files`), that location needs `modsecurity off` of its own too, or
the request is ended again there.

nginx runs a `post_action` pass as HTTP/0.9. For a request that nginx
accepted, the rules see the HTTP version of the client's request line there
(`REQUEST_PROTOCOL`, and in `REQUEST_LINE`), as in the first pass, also
after a location that passed the request to an upstream. After a request
line that nginx rejected, the `post_action` pass stays HTTP/0.9.

An `error_page` to a URI (`error_page 403 /403.html;`) still serves the
page, with the method changed to `GET`, whether ModSecurity is on or off in
the location of the URI. nginx passes the request body on to that location,
but ModSecurity drops it there: the body does not reach a backend that
serves the page, and `$content_length` is 0 or empty (`fastcgi_pass`,
`uwsgi_pass` and `scgi_pass` still pass the client's `Content-Length` header
line on as `HTTP_CONTENT_LENGTH`). This is done in the access phase: a `set`,
`if` or `map` evaluated before it, also in the rewrite phase of the location
of the URI, still sees the body and its length. A body that ModSecurity read (a request ended
in phase 2) stays in the audit log. For a request ended in phase 1, before
its body was read, the connection is closed after the response, so that
the body, which was never inspected, is not read as a next request; a
request without a body keeps its connection. If the location of the URI
sends the request on to a named location (for example the last parameter of
`try_files`), ModSecurity ends it again there, as above.

A request that nginx rejects before the access phase (for example a missing
`Host` header, or a `return` in the rewrite phase) is inspected when nginx
serves an `error_page` for it, and the rules can block it there. When nginx
did not accept the request line of an HTTP/1.x request itself (an invalid or
too long request line, an invalid URI, an unsupported HTTP version: 400, 414,
505), the rules still run and log on the error page, but their phase 1 and
phase 2 interventions are not enforced (with `modsecurity_use_error_log on`,
the error log line says "not enforced"): the rules see neither the URI nor
the headers the client sent, and the error page is served as configured.
This holds even for a phase 1 or phase 2 rule that matches on the client
address alone, such as an IP block list. It does not apply to HTTP/2 and
HTTP/3, where nginx may have read the headers already when it rejects the
pseudo-headers: there the interventions are enforced, and a request that
nginx rejected before it stored `:path` (or a `:path` that does not parse)
is inspected with an empty `REQUEST_URI`, not the error page's URI. From
libmodsecurity 3.0.15, the JSON audit log still reports an
intervention that is not enforced with `"is_interrupted": true`:
libmodsecurity sets it when the module fetches the intervention, which it
does whether or not it enforces it. The phase 3 and phase 4
rules inspect the response nginx sends for such a request, and their
interventions are enforced as for any other response: a phase 3 rule that
matches on the client address or on a value set in phase 1 or 2 can still
replace the error page. With CRS, a custom response rule on the inbound
anomaly score would do so for every such request, since the rule on a
missing `Host` header always matches there. A phase 4 rule can only cut the
response off, as its headers are already sent. A request that nginx rejects
after it has stored the URI (an invalid host in the request line, an invalid
or too large header: 400, 494) can still be blocked, with a 403, by rules
that match only because of what nginx did not read, such as a rule on a
missing `Host` header. When nginx refused the body of an HTTP/1.x request
(`Content-Length` together with `Transfer-Encoding`, `Transfer-Encoding` on
HTTP/1.0, an unknown `Transfer-Encoding`, a `TRACE` or `CONNECT` request
with a body: 400, 405, 501), the body is not read on the error page, and,
when the module is on where the error page is served, it does not reach the
error page's target either; the phase 2 rules run without it.

With `modsecurity on`, nginx does not answer range requests. Once the request
headers have been inspected, the connector removes the client's `Range` and
`If-Range`, so static files, cached responses and the slice module send the
complete response that the library inspects, and no `Accept-Ranges` header is
sent. The connector cannot see `SecResponseBodyAccess` or
`SecResponseBodyMimeType`, so this also applies to responses whose body the
library does not inspect: clients that rely on ranges (video seeking, download
resume) get the whole response.

Upstream modules still forward the client's `Range` and `If-Range`, and the
backend may answer `206` itself: an uncached `proxy_pass`, `fastcgi_pass`,
`uwsgi_pass` and `scgi_pass` (as `HTTP_RANGE` and `HTTP_IF_RANGE`), and
`grpc_pass`. So does a cached location that sets
`proxy_set_header Range $http_range;` to cache ranges. In locations whose
responses are inspected, do not forward `$http_range`, and stop the client's
headers:

```nginx
proxy_set_header Range "";
proxy_set_header If-Range "";

fastcgi_param HTTP_RANGE "";
fastcgi_param HTTP_IF_RANGE "";
# the same with uwsgi_param and scgi_param

grpc_set_header Range "";
grpc_set_header If-Range "";
```

nginx inherits each of these directives only into levels that define none of
their own, so add them next to the existing ones.

modsecurity_rules_file
----------------------
**syntax:** *modsecurity_rules_file &lt;path to rules file&gt;*

**context:** *http, server, location*

**default:** *no*

Specifies the location of the modsecurity configuration file, e.g.:

```nginx
server {
    modsecurity on;
    location / {
        root /var/www/html;
        modsecurity_rules_file /etc/my_modsecurity_rules.conf;
    }
}
```

modsecurity_rules_remote
------------------------
**syntax:** *modsecurity_rules_remote &lt;key&gt; &lt;URL to rules&gt;*

**context:** *http, server, location*

**default:** *no*

Specifies from where (on the internet) a modsecurity configuration file will be downloaded.
It also specifies the key that will be used to authenticate to that server:

```nginx
server {
    modsecurity on;
    location / {
        root /var/www/html;
        modsecurity_rules_remote my-server-key https://my-own-server/rules/download;
    }
}
```

modsecurity_rules
-----------------
**syntax:** *modsecurity_rules &lt;modsecurity rule&gt;*

**context:** *http, server, location*

**default:** *no*

Allows for the direct inclusion of a ModSecurity rule into the nginx configuration.
The following example is loading rules from a file and injecting specific configurations per directory/alias:

```nginx
server {
    modsecurity on;
    location / {
        root /var/www/html;
        modsecurity_rules_file /etc/my_modsecurity_rules.conf;
    }
    location /ops {
        root /var/www/html/opts;
        modsecurity_rules '
          SecRuleEngine On
          SecDebugLog /path/to/modsec_debug.log
          SecDebugLogLevel 9
          SecRuleRemoveById 10
        ';
    }
}
```

Replace `/path/to/modsec_debug.log` with a real path. The directory must
already exist, otherwise the rules fail to load and nginx refuses to start, or,
on a reload, rejects the new configuration and keeps running with the old one.
The debug log is opened by the nginx master process (usually running as root)
when the configuration is loaded, so unless the log file already exists, the
directory must be writable by the user nginx is started as. Neither the
directory nor any of its parent directories may be writable by anyone else (in
particular not by the worker user, for example `www-data` or `nginx`, nor
through a group or ACL): anyone who can write there could replace the log file,
or a directory on its path, with a symlink and have root append request data to
any file. The debug log contains request data, so also keep the directory and
file unreadable by unprivileged users (see the
[Hardening Notes](SECURITY.md#hardening-notes)).

Rules after an internal redirect: when an internal redirect (`try_files`,
`index`, `X-Accel-Redirect`, `error_page`) takes a request into a location
whose rules differ from those of the location the current transaction was
started in (its own `modsecurity_rules*`, or inherited from a different block),
the request is inspected again in a new transaction with the rules of the
location it is redirected to. The rules of that location apply in all phases:
to the request (phases 1 and 2), to the response (phases 3 and 4) and to
logging. Rules that only the location the transaction was started in defines do
not apply there (its request rules have already run before the redirect), and
neither do rule exclusions and other tuning that only it has
(`SecRuleRemoveById`, `SecRuleUpdateTargetById`, ...): a request that passes
the location the transaction was started in can be blocked in the location it
is redirected to. Exclusions that only that location has do apply there. Put
rules, exclusions and tuning for redirected requests in the location that
serves the request, or at `server` or `http` level. No new transaction is
started after an intervention or once the response headers were sent. Nor is
one started when the location the request is redirected to has
`modsecurity off`: the current transaction goes on, and unless it raised an
intervention, its rules apply to the response there (phases 3 and 4) and to
logging.

Rules that both locations inherit run once in each transaction. Counters in
persistent collections (`ip`, `global`, `session`, `user`), such as those of
rate limiting or brute force detection, are therefore updated twice for such a
request. The audit log gets a record for each transaction: the first one is
written before the request has a final status (it shows 200) and has no
response data, and with `modsecurity_transaction_id` both records have the
same id.

modsecurity_transaction_id
--------------------------
**syntax:** *modsecurity_transaction_id string*

**context:** *http, server, location*

**default:** *no*

Allows to pass transaction ID from nginx instead of generating it in the library.
This can be useful for tracing purposes, e.g. consider this configuration:

```nginx
log_format extended '$remote_addr - $remote_user [$time_local] '
                    '"$request" $status $body_bytes_sent '
                    '"$http_referer" "$http_user_agent" $request_id';

server {
    server_name host1;
    modsecurity on;
    modsecurity_transaction_id "host1-$request_id";
    access_log logs/host1-access.log extended;
    error_log logs/host1-error.log;
    location / {
        ...
    }
}

server {
    server_name host2;
    modsecurity on;
    modsecurity_transaction_id "host2-$request_id";
    access_log logs/host2-access.log extended;
    error_log logs/host2-error.log;
    location / {
        ...
    }
}
```

Using a combination of log_format and modsecurity_transaction_id you will
be able to find correlations between access log and error log entries
using the same unique identificator.

String can contain variables.

Evaluating the string leaves the numbered regex captures the request
already has (`$1`, `$2`, ..., for example from the `location`, `server_name`,
`if` or `rewrite` regex) unchanged for the directives evaluated after it,
such as `proxy_pass`, `alias` or `proxy_set_header`, even when the string
contains a `map` with regex keys.
Numbered captures made by such a `map` while the string is evaluated are not
available to later directives; its named captures and its value are.

modsecurity_use_error_log
-------------------------
**syntax:** *modsecurity_use_error_log on | off*

**context:** *http, server, location*

**default:** *on*

Turns on or off ModSecurity error log functionality.

modsecurity_early_hints
-----------------------
**syntax:** *modsecurity_early_hints drop | pass*

**context:** *http, server, location*

**default:** *drop*

Sets what happens to a `103 Early Hints` response that a proxied server
sends before its final response (nginx 1.29.0 or later, with nginx's
`early_hints` directive enabled). nginx sends the headers of a 103 to the
client before the final response arrives, and ModSecurity never sees
them: phase 3 (`RESPONSE_HEADERS`) inspects the final response only, and
the 103 headers are not in the audit log.

- `drop`: the 103 is not forwarded. The final response is not affected.
  With `modsecurity on`, this turns Early Hints off for the location.
- `pass`: the 103 is forwarded to the client uninspected, as nginx does
  without ModSecurity. Any header the proxied server puts into a 103 then
  reaches the client past the rules and the audit log. Set it only if the
  proxied server is trusted to send nothing in a 103 that the rules would
  block.

When a location with a content handler (such as `proxy_pass` or
`grpc_pass`) has both `early_hints` and `modsecurity on`, and
`modsecurity_early_hints` is set at no level, nginx logs a warning once
when it loads the configuration, naming the first such location and its
server. `nginx -t` always shows it; on a reload it reaches the error log
only if `error_log` is at level `warn` or more verbose. Set
`modsecurity_early_hints drop` explicitly to silence it. The check sees
only the configuration. A location whose `early_hints` values are all a
constant `0` or empty string has Early Hints off and is not warned
about; a value with variables is not evaluated. A location whose
handler never sends a 103 (one set by `fastcgi_pass`, for example) is
warned about too. The check does not cover a request redirected into a
`modsecurity off` location (see below), or a third-party module that
sends Early Hints from a location without a content handler.

The setting applies whenever the request has a ModSecurity transaction,
so `drop` also drops the 103 under `SecRuleEngine DetectionOnly` and
`SecRuleEngine Off`: the connector cannot read the rule engine state,
which `ctl:ruleEngine` can change per request. Set `pass` explicitly
where you want Early Hints with these modes. The transaction is created
in the access phase. A request without a transaction (`modsecurity off`
wherever it went through the access phase) forwards the 103 as usual.
After an internal redirect (`try_files`, `error_page`,
`X-Accel-Redirect`) the `modsecurity_early_hints` setting of the location
that proxies the request applies, even if that location has
`modsecurity off`: a transaction created before the redirect is kept
there. A request that reaches such a location without going through the
access phase of a `modsecurity on` location first (after a `rewrite`, for
example) has no transaction.

On nginx versions before 1.29.0, and on freenginx, which has no Early
Hints, the directive is accepted and has no effect.

## Compressed responses

The connector does not decompress response bodies. When a response's
`Content-Encoding` names a compression coding (`gzip`, `x-gzip`, `deflate`,
`br`, `zstd`, `dcb`, `dcz`, `pack200-gzip`, `compress` or `x-compress`, also
as one element of a list), its body is not passed to libmodsecurity. Examples are a backend that compresses
its output, a `gzip_static` file, `add_header Content-Encoding` on a
pre-compressed file and a cache entry stored compressed. For these responses:

- `RESPONSE_BODY` rules do not see the body; phase 4 runs with an empty body;
- `SecResponseBodyLimit` and `SecResponseBodyLimitAction` do not apply;
- the audit log has no response body (part E).

The connector logs this once per request at `info` level, after phase 3, for
responses that have a body. Other `Content-Encoding` values, such as
`identity` or `none`, are inspected as before. Responses that nginx's own gzip
filter compresses are not affected: the connector sees them before that
filter.

To have proxied responses inspected, keep the backend from compressing them in
the locations you inspect:

```nginx
location / {
    modsecurity on;
    proxy_set_header Accept-Encoding "";
    proxy_pass http://backend;
}
```

This does not change compression towards the client, because nginx's gzip
filter decides from the client's own `Accept-Encoding`. It does not help for
`gzip_static` files, pre-compressed files or cache entries that already hold
compressed content. gRPC message compression (`grpc-encoding`) is not covered
either. ModSecurity v2 had `SecDisableBackendCompression` for the proxy case;
libmodsecurity v3 does not support that directive.

To refuse compressed responses instead of passing them on uninspected, use a
phase 3 rule. It leaves out `HEAD` requests and `204` and `304` responses,
which have no body:

```
SecRule RESPONSE_HEADERS:Content-Encoding "@rx (?:^|,)[ \t]*(?:x-gzip|gzip|deflate|br|zstd|dcb|dcz|pack200-gzip|x-compress|compress)[ \t]*(?:,|$)" \
    "id:1000,phase:3,t:lowercase,deny,status:502,log,msg:'Compressed response body not inspected',chain"
    SecRule REQUEST_METHOD "!@streq HEAD" "chain"
        SecRule RESPONSE_STATUS "!@rx ^(?:204|304)$"
```

# Contributing

As an open source project we invite (and encourage) anyone from the community to contribute to our project. This may take the form of: new
functionality, bug fixes, bug reports, beginners user support, and anything else that you
are willing to help with. Thank you.


## Providing Patches

We prefer to have your patch within the GitHub infrastructure to facilitate our
review work, and our QA integration. GitHub provides an excellent
documentation on how to perform “Pull Requests”. More information available
here: https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request

Please respect the coding style in use. Pull requests can include various commits, so
provide one fix or one functionality per commit. Do not change anything outside
the scope of your target work (e.g. coding style in a function that you have
passed by). 

### Don’t know where to start?

Within our code there are various items marked as TODO or FIXME that may need
your attention. Check the list of items by performing a grep:

```
$ cd /path/to/modsecurity-nginx
$ egrep -Rin "TODO|FIXME" -R *
```

You may also take a look at recent bug reports and open issues to get an idea of what kind of help we are looking for.

### Testing your patch

Along with the manual testing, we strongly recommend that you to use the nginx test
utility to make sure that you patch does not adversely affect the behavior or performance of nginx. 

The nginx tests are available on: https://github.com/nginx/nginx-tests

To use those tests, make sure you have the Perl utility prove (part of Perl 5)
and proceed with the following commands:

```
$ cp -r /path/to/ModSecurity-nginx/tests/* /path/to/nginx/test/repository
$ cd /path/to/nginx/test/repository
$ TEST_NGINX_BINARY=/path/to/your/nginx prove .
```

`modsecurity-satisfy-access-module.t` needs the test access module in `tests/modules/access`, built next to nginx with `--add-dynamic-module=/path/to/ModSecurity-nginx/tests/modules/access` and `make modules`; it is skipped otherwise. The module is for the tests only: do not load it in production.

If you are facing problems getting your added functionality to pass all the nginx tests, feel free to open a GitHub issue.

### Debugging 

We respect the nginx debugging schema. By using the configuration option
"--with-debug" during the nginx configuration you will also be enabling the
connector's debug messages, see https://nginx.org/en/docs/debugging_log.html.
Core dumps and crashes are expected to be debugged in the same fashion that is
used to debug nginx; to get a core dump from a worker, set
[`worker_rlimit_core`](https://nginx.org/en/docs/ngx_core_module.html#worker_rlimit_core)
and
[`working_directory`](https://nginx.org/en/docs/ngx_core_module.html#working_directory).


## Reporting Issues

If you are facing a configuration issue or if something is not working as you
expect it to be, please open an issue on
[GitHub](https://github.com/owasp-modsecurity/ModSecurity-nginx/issues).
Don’t forget to look for an existing issue before opening a new one.

Lastly, If you are planning to open an issue on GitHub, please don’t forget to tell us the
version of your libmodsecurity and the version of the nginx connector you are running.

### Security issue

Please do not report security issues publicly. See [SECURITY.md](SECURITY.md)
for how to report them privately.


## Feature Request

We would love to discuss any ideas that you may have for a new feature. Please keep in mind this is a community driven project, so feel free to open
GitHub issues requesting new features and to gather feedback there. Before opening a new issue, please check if there is an existing feature request for the desired functionality.


## Packaging

Having our packages in distros on time is something we highly desire. Let us know if
there is anything we can do to facilitate your work as a packager.
