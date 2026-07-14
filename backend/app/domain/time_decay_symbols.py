from __future__ import annotations

TIME_DECAY_SYMBOL_CATEGORIES: dict[str, tuple[str, ...]] = {
    "指数": (
        "100GBP", "100GBP-R", "100GBPecn", "200AUD", "200AUD-R", "200AUDecn", "225JPY", "225JPY-R", "225JPYecn",
        "CHINA50Roll", "ChinaA50", "ChinaA50-R", "ChinaA50ecn", "D30EUR", "D30EUR-R", "D30EURecn", "F40EUR",
        "F40EUR-R", "F40EURecn", "H33HKD", "H33HKD-R", "H33HKDecn", "NASUSD", "NASUSD-R", "NASUSDecn", "SPXUSD",
        "SPXUSD-R", "SPXUSDecn", "U30USD", "U30USD-R", "U30USDecn", "USDX", "USDXecn",
    ),
    "外汇": (
        "AUDCAD", "AUDCAD-R", "AUDCADcent", "AUDCADecn", "AUDCHF", "AUDCHF-R", "AUDCHFcent", "AUDCHFecn", "AUDJPY",
        "AUDJPY-R", "AUDJPYcent", "AUDJPYecn", "AUDNZD", "AUDNZD-R", "AUDNZDcent", "AUDNZDecn", "AUDSGD",
        "AUDSGDcent", "AUDSGDecn", "AUDUSD", "AUDUSD-R", "AUDUSDcent", "AUDUSDecn", "CADCHF", "CADCHF-R",
        "CADCHFcent", "CADCHFecn", "CADJPY", "CADJPY-R", "CADJPYcent", "CADJPYecn", "CHFJPY", "CHFJPY-R",
        "CHFJPYcent", "CHFJPYecn", "CHFSGD", "CHFSGDcent", "CHFSGDecn", "EURAUD", "EURAUD-R", "EURAUDcent",
        "EURAUDecn", "EURCAD", "EURCAD-R", "EURCADcent", "EURCADecn", "EURCHF", "EURCHF-R", "EURCHFcent",
        "EURCHFecn", "EURGBP", "EURGBP-R", "EURGBPcent", "EURGBPecn", "EURJPY", "EURJPY-R", "EURJPYcent",
        "EURJPYecn", "EURNOK", "EURNOKcent", "EURNOKecn", "EURNZD", "EURNZD-R", "EURNZDcent", "EURNZDecn",
        "EURPLN", "EURPLNcent", "EURPLNecn", "EURSEK", "EURSEKcent", "EURSEKecn", "EURSGD", "EURSGDcent",
        "EURSGDecn", "EURUSD", "EURUSD-R", "EURUSDcent", "EURUSDecn", "EURZAR", "EURZARcent", "EURZARecn",
        "GBPAUD", "GBPAUD-R", "GBPAUDcent", "GBPAUDecn", "GBPCAD", "GBPCAD-R", "GBPCADcent", "GBPCADecn", "GBPCHF",
        "GBPCHF-R", "GBPCHFcent", "GBPCHFecn", "GBPJPY", "GBPJPY-R", "GBPJPYcent", "GBPJPYecn", "GBPNOK",
        "GBPNOKcent", "GBPNOKecn", "GBPNZD", "GBPNZD-R", "GBPNZDcent", "GBPNZDecn", "GBPSEK", "GBPSEKcent",
        "GBPSEKecn", "GBPSGD", "GBPSGDcent", "GBPSGDecn", "GBPUSD", "GBPUSD-R", "GBPUSDcent", "GBPUSDecn",
        "NOKJPY", "NOKJPYcent", "NOKJPYecn", "NOKSEK", "NOKSEKcent", "NOKSEKecn", "NZDCAD", "NZDCAD-R",
        "NZDCADcent", "NZDCADecn", "NZDCHF", "NZDCHF-R", "NZDCHFcent", "NZDCHFecn", "NZDJPY", "NZDJPY-R",
        "NZDJPYcent", "NZDJPYecn", "NZDUSD", "NZDUSD-R", "NZDUSDcent", "NZDUSDecn", "SEKJPY", "SEKJPYcent",
        "SEKJPYecn", "SGDJPY", "SGDJPYcent", "SGDJPYecn", "USDCAD", "USDCAD-R", "USDCADcent", "USDCADecn",
        "USDCHF", "USDCHF-R", "USDCHFcent", "USDCHFecn", "USDCNH", "USDCNH-R", "USDCNHcent", "USDCNHecn", "USDHKD",
        "USDHKD-R", "USDHKDcent", "USDHKDecn", "USDJPY", "USDJPY-R", "USDJPYcent", "USDJPYecn", "USDNOK",
        "USDNOK-R", "USDNOKcent", "USDNOKecn", "USDPLN", "USDPLNcent", "USDPLNecn", "USDSEK", "USDSEK-R",
        "USDSEKcent", "USDSEKecn", "USDSGD", "USDSGDcent", "USDSGDecn", "USDUSC", "USDUSCcent", "USDZAR",
        "USDZARcent", "USDZARecn", "ZARJPY", "ZARJPYcent", "ZARJPYecn",
    ),
    "贵金属": (
        "GCQ6", "GCQ6ecn", "GCU6", "GCU6ecn", "GCV6", "GCV6ecn", "GCX6", "GCX6ecn", "GCZ6", "GCZ6ecn", "XAGUSD",
        "XAGUSD-R", "XAGUSDcent", "XAGUSDecn", "XAUTUSDT", "XAUUSD", "XAUUSD-R", "XAUUSDcent", "XAUUSDecn",
        "XPTUSD", "XPTUSD-R", "XPTUSDcent", "XPTUSDecn",
    ),
    "加密货币": (
        "ADAUSD", "ADAUSD-R", "ADAUSDcent", "ADAUSDecn", "BCHUSD", "BCHUST", "BCHUST-R", "BCHUSTcent", "BCHUSTecn",
        "BNBUSD", "BNBUSD-R", "BNBUSDcent", "BNBUSDecn", "BTCUSD", "BTCUST", "BTCUST-R", "BTCUSTcent", "BTCUSTecn",
        "DOGUSD", "DOGUSD-R", "DOGUSDcent", "DOGUSDecn", "DOTUSD", "DOTUSD-R", "DOTUSDcent", "DOTUSDecn", "DSHUSD",
        "DSHUSD-R", "DSHUSDcent", "DSHUSDecn", "ETHUSD", "ETHUST", "ETHUST-R", "ETHUSTcent", "ETHUSTecn", "LNKUSD",
        "LNKUSD-R", "LNKUSDcent", "LNKUSDecn", "LTCUSD", "LTCUSD-R", "LTCUSDcent", "LTCUSDecn", "SOLUSD",
        "SOLUSD-R", "SOLUSDcent", "SOLUSDecn", "TRXUSD", "TRXUSD-R", "TRXUSDcent", "TRXUSDecn", "UNIUSD",
        "UNIUSD-R", "UNIUSDcent", "UNIUSDecn", "XLMUSD", "XLMUSD-R", "XLMUSDcent", "XLMUSDecn", "XRPUSD",
        "XRPUSD-R", "XRPUSDcent", "XRPUSDecn", "XTZUSD", "XTZUSD-R", "XTZUSDcent", "XTZUSDecn",
    ),
    "股票": (
        "Adidas", "Adidasecn", "Adobe", "Adobeecn", "Airbus", "Airbusecn", "Alibaba", "Alibabaecn", "Allianz",
        "Allianzecn", "Alphabet", "Alphabetecn", "Amazon", "Amazonecn", "Apache", "Apacheecn", "Apple", "Appleecn",
        "AstraZeneca", "AstraZenecaecn", "BankAmerica", "BankAmericaecn", "Bayer", "Bayerecn", "BMW", "BMWecn",
        "Boeing", "Boeingecn", "BP", "BPecn", "BT", "BTecn", "CCFemsa", "CCFemsaecn", "Chevron", "Chevronecn",
        "Comcast", "Comcastecn", "Daimler", "Daimlerecn", "Disney", "Disneyecn", "DTEGY", "DTEGYecn", "EON",
        "EONecn", "Exxon", "Exxonecn", "Facebook", "Facebookecn", "GenElectric", "GenElectricecn", "GlaxoSmith",
        "GlaxoSmithecn", "Hermes", "Hermesecn", "HomeDepot", "HomeDepotecn", "HSBC", "HSBCecn", "IBM", "IBMecn",
        "Intel", "Intelecn", "JJ", "JJecn", "JPMorgan", "JPMorganecn", "Kering", "Keringecn", "Lloyds",
        "Lloydsecn", "Loreal", "Lorealecn", "Lufthansa", "Lufthansaecn", "LVMH", "LVMHecn", "Mapfre", "Mapfreecn",
        "Microsoft", "Microsoftecn", "Netflix", "Netflixecn", "NIKE", "NIKEecn", "NVIDIA", "NVIDIAecn", "Pfizer",
        "Pfizerecn", "Salesforce", "Salesforceecn", "Sanofi", "Sanofiecn", "Santander", "Santanderecn", "SAP",
        "SAPecn", "Shell", "Shellecn", "Siemens", "Siemensecn", "SocGen", "SocGenecn", "SpaceX", "SpaceXecn",
        "Tesla", "Teslaecn", "Unilever", "Unileverecn", "Verizon", "Verizonecn", "Visa", "Visaecn", "Vodafone",
        "Vodafoneecn", "VW", "VWecn", "Walmart", "Walmartecn",
    ),
    "能源": (
        "UKOILQ6", "UKOILQ6ecn", "UKOILU6", "UKOILU6ecn", "UKOILV6", "UKOILV6ecn", "UKOILX6", "UKOILX6ecn",
        "UKOILZ6", "UKOILZ6ecn", "UKOUSD", "UKOUSD-R", "UKOUSDcent", "UKOUSDecn", "USOILN6", "USOILN6ecn",
        "USOILQ6", "USOILQ6ecn", "USOILU6", "USOILU6ecn", "USOILV6", "USOILV6ecn", "USOILX6", "USOILX6ecn",
        "USOILZ6", "USOILZ6ecn", "USOUSD", "USOUSD-R", "USOUSDcent", "USOUSDecn", "XBRUSD", "XNGUSD", "XNGUSD-R",
        "XNGUSDecn", "XTIUSD",
    ),
    "其他": (
        "PnL",
    ),
}

CATEGORY_ALL = "all-categories"
CATEGORY_NONE = "none"


def time_decay_symbols_for_category(category: str | None) -> list[str]:
    normalized = normalize_time_decay_symbol_category(category)
    if normalized in {None, CATEGORY_NONE}:
        return []
    if normalized == CATEGORY_ALL:
        symbols: list[str] = []
        for category_symbols in TIME_DECAY_SYMBOL_CATEGORIES.values():
            symbols.extend(category_symbols)
        return _dedupe_symbols(symbols)
    return list(TIME_DECAY_SYMBOL_CATEGORIES.get(normalized, ()))


def time_decay_symbol_category(symbol: str | None) -> str | None:
    key = _symbol_key(symbol)
    if not key:
        return None
    return TIME_DECAY_SYMBOL_CATEGORY_BY_SYMBOL.get(key)


def normalize_time_decay_symbol_category(category: str | None) -> str | None:
    value = str(category or "").strip()
    if not value:
        return None
    aliases = {
        CATEGORY_ALL: CATEGORY_ALL,
        "all": CATEGORY_ALL,
        "全部": CATEGORY_ALL,
        "全部分类": CATEGORY_ALL,
        CATEGORY_NONE: CATEGORY_NONE,
        "无": CATEGORY_NONE,
        "不筛选": CATEGORY_NONE,
    }
    if value in TIME_DECAY_SYMBOL_CATEGORIES:
        return value
    lowered = value.lower()
    if lowered in aliases:
        return aliases[lowered]
    return aliases.get(value)


def _dedupe_symbols(symbols: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for symbol in symbols:
        key = _symbol_key(symbol)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(symbol)
    return result


def _symbol_key(symbol: str | None) -> str:
    return str(symbol or "").strip().upper()


TIME_DECAY_SYMBOL_CATEGORY_BY_SYMBOL = {
    _symbol_key(symbol): category
    for category, symbols in TIME_DECAY_SYMBOL_CATEGORIES.items()
    for symbol in symbols
}
