-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/plugins/crowdsec/template.lua) at 26314ef0
local template = {}

function template.compile(template_str, args)

    for k, v in pairs(args) do
        local var = "{{" .. k .. "}}"
        template_str = template_str:gsub(var, v)
    end

    return template_str
end

return template
