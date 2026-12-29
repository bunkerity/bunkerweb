-- Stores ARGS:v with m.setvar() in every collection
function main()
    local v = m.getvar("ARGS.v")
    if v ~= nil then
        m.setvar("tx.stored", v)
        m.setvar("ip.stored", v)
        m.setvar("global.stored", v)
        m.setvar("resource.stored", v)
        m.setvar("session.stored", v)
        m.setvar("user.stored", v)
    end
    return nil
end
