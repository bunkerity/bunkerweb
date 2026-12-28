-- "delay" was declared here to silence a bare global in limit.lua that nothing ever
-- assigned, so the rate-limit shm mirror was written with no TTL. Keep it out : W113
-- on any future bare `delay` is what stops that regression from coming back.
globals = { "ngx", "unpack" }
ignore = {"411"}
-- The *_by_lua_file phase chunks were *_by_lua_block bodies, which nothing linted: moved as they ran.
-- Unused and shadowed locals and long lines only; globals and syntax stay checked.
files["**/confs/bw-lua/*.lua"] = { ignore = { "211", "213", "421", "431", "631" } }
