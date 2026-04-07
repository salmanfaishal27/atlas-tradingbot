def resolve_gold_symbol(mt5):
    symbols = mt5.symbols_get() or []
    names = [s.name for s in symbols]

    preferred = [
        "XAUUSD",
        "XAUUSDm",
        "XAUUSD.",
        "XAUUSDz",
        "GOLD",
        "GOLDm",
    ]

    for candidate in preferred:
        if candidate in names:
            symbol = mt5.symbol_info(candidate)
            if symbol is not None:
                if not symbol.visible:
                    mt5.symbol_select(candidate, True)
                    symbol = mt5.symbol_info(candidate)
                return symbol

    scored = []
    for name in names:
        upper = name.upper()
        if "XAU" in upper and "USD" in upper:
            score = 100
        elif "GOLD" in upper:
            score = 80
        else:
            continue
        if name.endswith("m"):
            score += 5
        if "." in name:
            score += 2
        scored.append((score, name))

    scored.sort(reverse=True)
    for _, candidate in scored:
        symbol = mt5.symbol_info(candidate)
        if symbol is not None:
            if not symbol.visible:
                mt5.symbol_select(candidate, True)
                symbol = mt5.symbol_info(candidate)
            return symbol

    return None
