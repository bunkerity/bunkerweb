# Reusing service renders

The worker's database-backed multisite push builds a fresh, private tree for each generation.
The generator always writes the trust bundle, global templates and `variables.env`.
It can skip Jinja evaluation for a service when its effective settings, shared inputs and
previously observed file reads still match. It writes every output file into the new tree
under the current user and umask. Startup with `--variables` always renders from scratch.

The worker keeps the last complete local render in `/var/tmp/bunkerweb/render-cache`
(mode `0600`). Treat this file as sensitive configuration. It stays outside job caches,
instance archives and recovery state. Missing, invalid or incompatible state triggers
a full render. Removing it costs one cold generation. Instance delivery and acknowledgement
still use the complete tree, even when every service was reused.

## Changing templates

Jinja templates can import Python and read arbitrary files. A new or modified template,
including one from an external plugin, disables reuse until its inputs have been reviewed.
The generator logs the digest of the resolved source set when this happens.

Before updating `REVIEWED_TEMPLATES` in `render_cache.py`, check every changed service
template and any helper or include it uses. Each input must be in the shared or service
key, or recorded during rendering and checked again on reuse. Leave reuse disabled for
untracked inputs such as time or randomness. Add a change case to
`tests/unit/gen/test_render_cache.py` and compare against a clean render. Only use the
digest from the reviewed checkout with its stock plugin set.
