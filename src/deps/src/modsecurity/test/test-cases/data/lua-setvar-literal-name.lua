-- A name with a NUL byte is not stored under a shorter name
function main()
    m.setvar("tx.nul\0name", "x")
    return nil
end
