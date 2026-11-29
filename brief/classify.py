"""以關鍵字規則判斷地區與行業（不需要模型）。接入模型後，模型的判斷會覆蓋這裡的結果。"""
import re

REGIONS = ["美洲", "歐洲", "東亞", "南亞及東南亞", "中東", "非洲", "大洋洲"]
INDUSTRIES = [
    "宏觀與央行", "貿易與地緣政治", "能源", "礦業與原物料", "半導體與硬體", "軟體、AI 與網路",
    "汽車與電動車", "航空、航運與物流", "工業製造與國防", "銀行與保險", "股市、併購與加密",
    "房地產與建設", "醫療與製藥", "零售與消費品", "電信、媒體與娛樂", "旅遊與餐飲",
    "農業與食品", "氣候與環境",
]
CLASSIFIER_VERSION = "5"
FALLBACK_INDUSTRY = "綜合財經"

REGION_KW = {
    "美洲": "los angeles|lax|california|new york|texas|florida|chicago|silicon valley|seattle|boston|u.s.|us|america|american|washington|wall street|fed|federal reserve|trump|canada|canadian|mexico|mexican|brazil|brazilian|argentina|argentine|chile|chilean|peru|colombia|venezuela|ecuador|bolivia|uruguay|paraguay|caribbean|latin america|panama|美國|美股|華爾街|聯準會|加拿大|墨西哥|巴西|阿根廷|智利|秘魯|哥倫比亞|委內瑞拉|拉美|拉丁美洲",
    "歐洲": "europe|european|eu|eurozone|euro area|ecb|uk|britain|british|england|london|germany|german|france|french|italy|italian|spain|spanish|netherlands|dutch|switzerland|swiss|sweden|norway|denmark|finland|poland|ukraine|russia|russian|ireland|belgium|austria|greece|portugal|歐洲|歐盟|歐元|英國|德國|法國|義大利|意大利|西班牙|荷蘭|瑞士|瑞典|挪威|丹麥|波蘭|烏克蘭|俄羅斯|愛爾蘭",
    "東亞": "china|chinese|beijing|shanghai|shenzhen|hong kong|taiwan|taiwanese|taipei|tsmc|japan|japanese|tokyo|boj|yen|korea|korean|seoul|samsung|mongolia|中國|北京|上海|深圳|香港|台灣|臺灣|台積電|日本|東京|日圓|日銀|日本央行|韓國|南韓|首爾|三星|蒙古|兩岸|大陸|人民幣",
    "南亞及東南亞": "bhutan|maldives|india|indian|delhi|mumbai|rbi|rupee|pakistan|bangladesh|sri lanka|nepal|singapore|malaysia|indonesia|jakarta|thailand|thai|vietnam|vietnamese|philippines|philippine|myanmar|cambodia|asean|印度|巴基斯坦|孟加拉|斯里蘭卡|新加坡|馬來西亞|印尼|泰國|越南|菲律賓|緬甸|柬埔寨|東協|東南亞",
    "中東": "middle east|saudi|riyadh|uae|emirates|dubai|abu dhabi|qatar|kuwait|oman|bahrain|iran|iranian|iraq|israel|israeli|gaza|lebanon|syria|jordan|turkey|turkish|yemen|red sea|opec|gulf|中東|沙烏地|沙特|阿聯|杜拜|卡達|卡塔爾|科威特|伊朗|伊拉克|以色列|加薩|黎巴嫩|敘利亞|土耳其|葉門|紅海|歐佩克|波斯灣",
    "非洲": "africa|african|nigeria|nigerian|kenya|kenyan|south africa|egypt|egyptian|ethiopia|ghana|morocco|algeria|tanzania|uganda|zambia|zimbabwe|angola|congo|drc|senegal|ivory coast|cote d'ivoire|rwanda|mozambique|sudan|tunisia|libya|naira|rand|非洲|奈及利亞|尼日利亞|肯亞|肯尼亞|南非|埃及|衣索比亞|埃塞俄比亞|迦納|摩洛哥|剛果|蘇丹",
    "大洋洲": "australia|australian|sydney|melbourne|rba|asx|new zealand|zealand|auckland|wellington|rbnz|fiji|papua|pacific islands|澳洲|澳大利亞|紐西蘭|新西蘭|斐濟",
}

INDUSTRY_KW = {
    "宏觀與央行": "central bank|rates|policy rate|rate decision|holds rates|interest rate|interest rates|rate cut|rate cuts|rate hike|monetary policy|inflation|cpi|ppi|gdp|recession|unemployment|jobless|jobs report|payrolls|labour market|labor market|wages|federal reserve|fomc|ecb|boj|rba|rbi|rbnz|bank of england|bank of canada|bank of japan|pboc|treasury yield|bond yield|yields|deficit|budget|fiscal|imf|world bank|economy|economic growth|consumer confidence|pmi|currency|exchange rate|rupee|yen|yuan|euro|dollar|央行|利率|降息|升息|加息|通膨|通脹|通貨膨脹|物價|消費者物價|經濟成長|經濟數據|衰退|失業率|就業|薪資|預算|財政|赤字|匯率|公債|殖利率|貨幣政策|聯準會|日銀|人民幣|新台幣|日圓",
    "貿易與地緣政治": "trade bloc|cptpp|rcep|free trade|trade agreement|tariffs|trade deal|trade war|trade talks|trade deficit|exports|imports|export controls|sanction|sanctions|embargo|wto|g7|g20|summit|geopolitical|ceasefire|war|conflict|blockade|strait of hormuz|red sea|houthi|关税|關稅|貿易戰|貿易協定|出口|進口|出口管制|制裁|禁運|峰會|地緣政治|停火|戰爭|衝突|封鎖|荷莫茲",
    "能源": "oil|crude|brent|wti|opec|opec+|natural gas|lng|petrol|gasoline|diesel|jet fuel|refinery|refiner|pipeline|energy|power grid|grid|electricity|utility|utilities|power plant|solar|wind farm|offshore wind|renewable|renewables|nuclear|reactor|uranium|coal|hydrogen|battery storage|石油|原油|油價|天然氣|液化天然氣|汽油|柴油|煉油|管線|能源|電力|電網|電價|太陽能|光電|風電|離岸風電|再生能源|綠電|核電|核能|鈾|燃煤|氫能|儲能|台電",
    "礦業與原物料": "ore|rio tinto|bhp|vale|glencore|anglo american|freeport|newmont|barrick|codelco|simandou|mining|miner|miners|mine|copper|gold|silver|platinum|palladium|lithium|nickel|cobalt|iron ore|rare earth|rare earths|critical minerals|aluminium|aluminum|zinc|steel|steelmaker|chemicals|chemical|petrochemical|fertiliser|fertilizer|commodity|commodities|礦|銅|黃金|金價|白銀|鉑|鋰|鎳|鈷|鐵礦|稀土|關鍵礦產|鋁|鋅|鋼鐵|鋼價|化工|石化|塑化|原物料|大宗商品",
    "半導體與硬體": "chip|chips|chipmaker|semiconductor|semiconductors|foundry|wafer|tsmc|nvidia|intel|amd|qualcomm|broadcom|asml|arm holdings|micron|sk hynix|samsung electronics|hbm|memory chip|dram|nand|gpu|cpu|smartphone|iphone|pc shipments|server|hardware|晶片|芯片|半導體|晶圓|代工|台積電|聯發科|輝達|英偉達|英特爾|超微|高通|記憶體|封裝|伺服器|手機|鴻海|廣達|硬體",
    "軟體、AI 與網路": "ai|artificial intelligence|openai|anthropic|chatgpt|gemini|llm|software|saas|cloud|data center|data centre|datacenter|cyber|cyberattack|hack|hacker|ransomware|breach|startup|startups|google|alphabet|microsoft|meta|amazon web services|aws|apple|app store|social media|tiktok|internet|online platform|antitrust|big tech|tech giant|人工智慧|人工智能|生成式|大模型|軟體|雲端|資料中心|數據中心|網路安全|資安|駭客|勒索軟體|新創|谷歌|微軟|蘋果|社群媒體|平台|科技巨頭",
    "汽車與電動車": "automaker|automakers|carmaker|carmakers|auto industry|car sales|vehicle sales|electric vehicle|electric vehicles|ev|evs|tesla|byd|toyota|volkswagen|vw|stellantis|ford|general motors|gm|hyundai|nissan|honda|mercedes|bmw|rivian|charging|robotaxi|self-driving|autonomous driving|汽車|車廠|車市|電動車|新能源車|特斯拉|比亞迪|豐田|福斯|充電樁|自駕|自動駕駛",
    "航空、航運與物流": "airline|airlines|aviation|airport|boeing|airbus|jet|flights|shipping|shipper|container|freight|cargo|port|ports|vessel|vessels|ship|ships|tanker|tankers|maritime|suez|panama canal|logistics|trucking|rail|railway|supply chain|courier|fedex|ups|maersk|航空|航空公司|機場|波音|空巴|班機|航運|貨櫃|運費|海運|港口|貨輪|油輪|物流|貨運|鐵路|供應鏈|長榮|陽明|萬海",
    "工業製造與國防": "manufacturing|manufacturer|factory|factories|industrial|industrials|machinery|robotics|robot|automation|aerospace|defence|defense|military|weapons|missile|drone|drones|shipbuilding|shipyard|engineering|conglomerate|製造|製造業|工廠|工業|機械|機器人|自動化|航太|國防|軍工|軍購|武器|飛彈|無人機|造船",
    "銀行與保險": "bank|banks|banking|lender|lenders|loan|loans|lending|mortgage|mortgages|credit card|deposit|deposits|insurance|insurer|insurers|reinsurance|basel|capital requirements|fintech|payments|money laundering|fraud|bad loans|銀行|金控|放款|貸款|房貸|信用卡|存款|保險|壽險|產險|再保|金融科技|支付|洗錢|詐騙|呆帳",
    "股市、併購與加密": "stock market|stocks|shares|equities|equity|s&p 500|s&p|nasdaq|dow|ftse|dax|nikkei|hang seng|kospi|sensex|nifty|asx|wall street|ipo|listing|merger|mergers|acquisition|acquire|acquires|takeover|buyout|deal|private equity|hedge fund|asset manager|etf|earnings|quarterly results|profit|revenue|sec|securities|crypto|cryptocurrency|bitcoin|ether|ethereum|stablecoin|binance|coinbase|股市|股票|股價|美股|台股|港股|a股|陸股|日股|大盤|加權指數|指數|漲停|跌停|ipo|上市|上櫃|併購|收購|合併|私募|基金|etf|財報|獲利|營收|eps|證交會|證券|加密貨幣|比特幣|以太幣|穩定幣",
    "房地產與建設": "real estate|property|properties|housing|home prices|house prices|home sales|homebuilder|homebuilders|developer|developers|evergrande|country garden|vanke|commercial property|office space|reit|reits|rent|rents|construction|infrastructure|building permits|房地產|房市|房價|樓市|樓價|住宅|建商|開發商|恒大|碧桂園|萬科|商辦|租金|營建|建設|基建|基礎建設|都更",
    "醫療與製藥": "health|healthcare|hospital|hospitals|drug|drugs|drugmaker|drugmakers|pharma|pharmaceutical|biotech|biotechnology|vaccine|fda|ema|clinical trial|trial|medicine|medical|medicare|medicaid|disease|outbreak|virus|cancer|obesity|weight-loss|glp-1|ozempic|wegovy|insulin|pfizer|moderna|eli lilly|novo nordisk|merck|astrazeneca|醫療|醫院|藥|製藥|藥廠|藥品|生技|疫苗|臨床|疾病|疫情|病毒|癌症|減重|健保",
    "零售與消費品": "retail|retailer|retailers|consumer|consumers|shoppers|shopping|black friday|cyber monday|holiday sales|holiday season|consumer spending|e-commerce|ecommerce|luxury|lvmh|fashion|apparel|cosmetics|beauty|supermarket|grocery|walmart|target|costco|amazon|alibaba|jd.com|pdd|temu|shein|nike|household goods|零售|消費|消費者|購物|黑色星期五|雙十一|電商|精品|奢侈品|時尚|服飾|美妝|超市|量販|百貨|便利商店|超商",
    "電信、媒體與娛樂": "telecom|telecoms|telco|5g|6g|broadband|satellite|starlink|spectrum|mobile operator|media|streaming|netflix|disney|warner|paramount|box office|hollywood|music|video game|gaming|nintendo|sony|advertising|newspaper|broadcaster|電信|5g|寬頻|衛星|媒體|串流|影音|電影|票房|音樂|遊戲|電玩|廣告|娛樂",
    "旅遊與餐飲": "tourism|tourist|tourists|travel|travellers|travelers|hotel|hotels|hospitality|cruise|airbnb|booking holdings|visa-free|restaurant|restaurants|fast food|mcdonald|starbucks|food delivery|觀光|旅遊|旅客|遊客|飯店|酒店|郵輪|免簽|餐飲|餐廳|速食|咖啡店|外送",
    "農業與食品": "agriculture|agricultural|farm|farms|farmer|farmers|crop|crops|harvest|wheat|corn|maize|soybean|soybeans|soy|rice|coffee|cocoa|sugar|palm oil|cattle|beef|pork|poultry|dairy|milk|eggs|bird flu|grain|grains|food prices|food security|fishing|fisheries|nestle|農業|農民|農產|農產品|作物|收成|小麥|玉米|大豆|稻米|咖啡|可可|糖|棕櫚油|牛肉|豬肉|雞蛋|禽流感|穀物|糧食|食品|漁業",
    "氣候與環境": "climate|climate change|cop31|cop30|emissions|carbon|carbon price|net zero|net-zero|greenhouse|esg|pollution|weather|drought|flood|floods|flooding|heatwave|hurricane|typhoon|cyclone|storm|el nino|la nina|wildfire|wildfires|deforestation|biodiversity|water shortage|earthquake|tsunami|地震|海嘯|氣候|氣候變遷|排放|減碳|碳排|碳費|淨零|溫室氣體|污染|汙染|天氣|乾旱|洪水|水災|熱浪|颶風|颱風|暴雨|聖嬰|反聖嬰|野火|森林|缺水",
}

# 與財經無關、常混進財經 RSS 的內容（彩券、體育賽事等）
EXCLUDE = re.compile(r"樂透|今彩|威力彩|統一發票|大樂透|(?<![a-z])(world cup|premier league|football|soccer|cricket|nba|nfl|tennis|golf|olympic|horoscope|lottery)(?![a-z])", re.I)

_ASCII = re.compile(r"^[\x00-\x7f]+$")


def _compile(table):
    out = {}
    for key, words in table.items():
        en, zh = [], []
        for w in words.split("|"):
            (en if _ASCII.match(w) else zh).append(w)
        # 英文用字邊界，避免 "us" 命中 "business"
        en_re = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(w) if w != r"cop3\d" else w for w in en) + r")(?![a-z0-9])") if en else None
        zh_re = re.compile("|".join(re.escape(w) for w in zh)) if zh else None
        out[key] = (en_re, zh_re)
    return out


_REGION = _compile(REGION_KW)
_INDUSTRY = _compile(INDUSTRY_KW)
# 這些詞太短或太常見，單獨出現時權重較低
_WEAK = {"us", "gas", "deal", "economy", "ai", "ev", "evs", "port", "war", "trial", "grid", "jet", "consumer", "consumers", "property", "media", "storm", "dollar", "euro", "profit", "revenue", "listing", "rent", "health", "summit", "conflict", "mine", "drug", "drugs", "flights", "rail", "trading", "earnings", "budget", "currency", "bank", "banks", "rates", "exports", "imports", "ship", "ships", "vessel", "red sea", "deal", "sec", "chips"}


def _score(table, title, summary):
    t, s = title.lower(), summary.lower()
    scores = {}
    for key, (en_re, zh_re) in table.items():
        sc = 0.0
        for text, w in ((t, 2.0), (s, 1.0)):
            hits = []
            if en_re:
                hits += en_re.findall(text)
            if zh_re:
                hits += zh_re.findall(text)
            for h in hits:
                sc += w * (0.5 if h in _WEAK else 1.0)
        if sc:
            scores[key] = sc
    return scores


def classify(title, summary, source):
    """回傳 (region, industry, relevant)。"""
    summary = summary or ""
    r = _score(_REGION, title, summary)
    region = source.get("region")
    if r:
        best = max(r, key=r.get)
        # 內文明確指向其他地區時才改判
        if best != region and r[best] >= 2 and r[best] > r.get(region, 0):
            region = best
    ind = _score(_INDUSTRY, title, summary)
    for broad in ("宏觀與央行", "貿易與地緣政治"):  # 範圍較廣的類別，平手時讓位給具體行業
        if broad in ind:
            ind[broad] *= 0.8
    hint = source.get("industry_hint")
    content_best = max(ind.values()) if ind else 0
    if hint:
        # 來源的預設行業只是備案：內文有明確訊號（>=2）時只加一點分當平手參考，否則才當主要依據
        ind[hint] = ind.get(hint, 0) + (0.5 if content_best >= 2 else 2.5)
    if ind:
        industry = max(ind, key=ind.get)
        strength = ind[industry]
    else:
        industry, strength = FALLBACK_INDUSTRY, 0
    # 綜合新聞來源（如 BBC 中文、Al Jazeera）需要有明確的行業訊號才收錄
    relevant = True
    if source.get("general") and strength < 2:
        relevant = False
    if EXCLUDE.search(title) and strength < 4:
        relevant = False
    return region, industry, relevant


def classify_event(texts, fallback):
    """事件層級的行業判斷：把同一事件所有報導的標題與摘要合起來評分（不使用來源預設）。
    texts: [(title, summary)]；內容訊號不足時回傳 fallback（各篇文章的多數標籤）。"""
    total = {}
    for title, summary in texts:
        for k, v in _score(_INDUSTRY, title, summary or "").items():
            total[k] = total.get(k, 0) + v
    for broad in ("宏觀與央行", "貿易與地緣政治"):
        if broad in total:
            total[broad] *= 0.8
    if total:
        best = max(total, key=total.get)
        if total[best] >= 2:
            return best
    return fallback
