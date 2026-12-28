-- Stores ARGS:v with m.setvar() in TX and in IP
function main()
    local v = m.getvar("ARGS.v")
    if v ~= nil then
        m.setvar("tx.stored", v)
        m.setvar("ip.stored", v)
    end
    return nil
end
