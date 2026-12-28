-- Returns the value it inspects (@inspectFile) or ARGS:v (SecRuleScript)
function main(value)
    if value ~= nil then
        return value
    end
    return m.getvar("ARGS.v")
end
