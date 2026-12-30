# Reusing service renders

The worker's database-backed multisite push builds a fresh, private tree for each generation.
The generator always writes the trust bundle, global templates and `variables.env`.
It can skip Jinja evaluation for individual service templates when their sources,
effective settings, shared inputs and previously observed file reads still match.
It writes every output file into the new tree
under the current user and umask. Startup with `--variables` always renders from scratch.

The worker keeps the last complete local render in `/var/tmp/bunkerweb/render-cache`
(mode `0600`). Treat this file as sensitive configuration. It stays outside job caches,
instance archives and recovery state. Missing, invalid or incompatible state triggers
a full render. Removing it costs one cold generation. Instance delivery and acknowledgement
still use the complete tree, even when every service was reused.

## Changing templates

The generator checks the Jinja syntax tree of the source selected by the loader, including
external plugins. Literal includes and parent templates must also qualify. Changing any
of these sources invalidates its callers. An unknown operation, a computed import,
randomness or an unobserved file read makes that template render on every run.
Other templates remain eligible. Each service template gets its own settings maps.

Before extending the allowlist in `render_cache.py`, check how each input reaches the
output. Include it in the key or record its value during rendering and check it again
before reuse. Exercise the change against a clean render in
`tests/unit/gen/test_render_cache.py`. These checks govern reuse only. Plugins can
execute Python and must still be trusted.

## Publishing a render

The worker loads global settings and the service roster for the core push job.
The generator reads service settings under the publication lock. Other jobs still
receive the full environment.

The push keeps the private render open through confirmation. For multiple instances
it compresses the common files once, then finishes a separate gzip stream for each
instance with its own `variables.env`. Recovery copies still have independent files.
Promotion checks each copy against the contents and modes sent to that instance.
