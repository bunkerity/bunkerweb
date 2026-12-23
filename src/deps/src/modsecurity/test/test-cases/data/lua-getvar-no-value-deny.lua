function main()
    local version = tonumber(m.getvar("REQUEST_HEADERS.X-Api-Version")) or 0;
    if version < 2 then
        return "API version too old.";
    end
    return nil;
end
