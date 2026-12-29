-- m.getvar() returns exactly one result, nil, for a variable with no value
function main()
    m.log(4, "m.getvar() of an absent header: "
        .. select("#", m.getvar("REQUEST_HEADERS.X-Api-Version")) .. " result(s).");
    m.log(4, "m.getvar() of an empty argument: "
        .. select("#", m.getvar("ARGS.v")) .. " result(s).");
    m.log(4, "m.getvar() of an empty argument, transformed: "
        .. select("#", m.getvar("ARGS.v", "lowercase")) .. " result(s).");
    m.log(4, "m.getvar() of an absent header has type "
        .. type(m.getvar("REQUEST_HEADERS.X-Api-Version")) .. ".");
    return nil;
end
