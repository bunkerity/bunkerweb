-- Approver for the @inspectFile value tests: rejects a value that
-- contains ATTACK anywhere, also after a NUL byte.
function main(value)
    if string.find(value, "ATTACK", 1, true) then
        return "value contains ATTACK"
    end
    return nil
end
