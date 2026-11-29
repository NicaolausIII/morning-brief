"""以關鍵字規則判斷地區與行業（不需要模型）。接入模型後，模型的判斷會覆蓋這裡的結果。"""
import re

REGIONS = ["美洲", "歐洲", "東亞", "南亞及東南亞", "中東", "非洲", "大洋洲"]
INDUSTRIES = ["宏觀與央行", "能源與礦業", "科技與半導體", "工業與交通", "金融", "醫療", "消費", "農業與環境"]
FALLBACK_INDUSTRY = "綜合財經"

REGION_KW = {
    "美洲": "united states|u.s.|us|america|american|washington|wall street|fed|federal reserve|trump|canada|canadian|mexico|mexican|brazil|brazilian|argentina|argentine|chile|chilean|peru|colombia|venezuela|ecuador|bolivia|uruguay|paraguay|caribbean|latin america|panama|美國|美股|華爾街|聯準會|加拿大|墨西哥|巴西|阿根廷|智利|秘魯|哥倫比亞|委內瑞拉|拉美|拉丁美洲",
    "歐洲": "europe|european|eu|eurozone|euro area|ecb|uk|britain|british|england|london|germany|german|france|french|italy|italian|spain|spanish|netherlands|dutch|switzerland|swiss|sweden|norway|denmark|finland|poland|ukraine|russia|russian|ireland|belgium|austria|greece|portugal|歐洲|歐盟|歐元|英國|德國|法國|義大利|意大利|西班牙|荷蘭|瑞士|瑞典|挪威|丹麥|波蘭|烏克蘭|俄羅斯|愛爾蘭",
    "東亞": "china|chinese|beijing|shanghai|shenzhen|hong kong|taiwan|taiwanese|taipei|tsmc|japan|japanese|tokyo|boj|yen|korea|korean|seoul|samsung|mongolia|中國|北京|上海|深圳|香港|台灣|臺灣|台積電|日本|東京|日圓|日銀|日本央行|韓國|南韓|首爾|三星|蒙古|兩岸|大陸|人民幣",
    "南亞及東南亞": "bhutan|maldives|india|indian|delhi|mumbai|rbi|rupee|pakistan|bangladesh|sri lanka|nepal|singapore|malaysia|indonesia|jakarta|thailand|thai|vietnam|vietnamese|philippines|philippine|myanmar|cambodia|asean|印度|巴基斯坦|孟加拉|斯里蘭卡|新加坡|馬來西亞|印尼|泰國|越南|菲律賓|緬甸|柬埔寨|東協|東南亞",
    "中東": "middle east|saudi|riyadh|uae|emirates|dubai|abu dhabi|qatar|kuwait|oman|bahrain|iran|iranian|iraq|israel|israeli|gaza|lebanon|syria|jordan|turkey|turkish|yemen|red sea|opec|gulf|中東|沙烏地|沙特|阿聯|杜拜|卡達|卡塔爾|科威特|伊朗|伊拉克|以色列|加薩|黎巴嫩|敘利亞|土耳其|葉門|紅海|歐佩克|波斯灣",
    "非洲": "africa|african|nigeria|nigerian|kenya|kenyan|south africa|egypt|egyptian|ethiopia|ghana|morocco|algeria|tanzania|uganda|zambia|zimbabwe|angola|congo|drc|senegal|ivory coast|cote d'ivoire|rwanda|mozambique|sudan|tunisia|libya|naira|rand|非洲|奈及利亞|尼日利亞|肯亞|肯尼亞|南非|埃及|衣索比亞|埃塞俄比亞|迦納|摩洛哥|剛果|蘇丹",
    "大洋洲": "australia|australian|sydney|melbourne|rba|asx|new zealand|zealand|auckland|wellington|rbnz|fiji|papua|pacific islands|澳洲|澳大利亞|紐西蘭|新西蘭|斐濟",
}

INDUSTRY_KW = {
    "宏觀與央行": "central bank|interest rate|rate cut|rate hike|rates|monetary|inflation|cpi|gdp|recession|unemployment|jobs report|payrolls|fed|federal reserve|ecb|boj|rba|rbi|bank of england|bank of canada|bank of japan|treasury|bond yield|yields|tariff|tariffs|trade deal|trade war|deficit|budget|fiscal|imf|world bank|economy|economic|currency|exchange rate|央行|利率|降息|升息|加息|通膨|通脹|通貨膨脹|物價|gdp|經濟成長|經濟|衰退|失業|就業|關稅|貿易|赤字|預算|財政|匯率|公債|殖利率|貨幣政策",
    "能源與礦業": "oil|crude|brent|wti|opec|gas|lng|natural gas|petrol|gasoline|diesel|refinery|pipeline|energy|power grid|electricity|solar|wind farm|nuclear|coal|uranium|mining|miner|mine|copper|gold|silver|lithium|nickel|cobalt|iron ore|rare earth|aluminium|aluminum|石油|原油|油價|天然氣|液化天然氣|能源|電力|電網|太陽能|風電|核電|煤|鈾|礦|銅|黃金|金價|白銀|鋰|鎳|鈷|鐵礦|稀土|鋁",
    "科技與半導體": "chip|chips|semiconductor|tsmc|nvidia|intel|amd|qualcomm|asml|samsung electronics|ai|artificial intelligence|openai|software|cloud|data center|datacenter|smartphone|apple|google|alphabet|microsoft|meta|amazon web|cyber|hack|startup|tech|technology|5g|quantum|晶片|芯片|半導體|台積電|輝達|英偉達|英特爾|人工智慧|人工智能|ai|軟體|雲端|資料中心|數據中心|手機|蘋果|谷歌|微軟|科技|網路安全|駭客|新創",
    "工業與交通": "manufacturing|factory|factories|industrial|automaker|carmaker|auto|car sales|electric vehicle|ev|tesla|toyota|volkswagen|byd|airline|airlines|aviation|boeing|airbus|shipping|port|ports|freight|logistics|rail|railway|truck|steel|construction|infrastructure|supply chain|defence|defense|pmi|製造|工廠|工業|汽車|車廠|電動車|特斯拉|比亞迪|航空|波音|空巴|航運|港口|貨運|物流|鐵路|鋼鐵|建設|基建|基礎建設|供應鏈|國防|軍工",
    "金融": "bank|banks|banking|lender|stock market|stocks|shares|equities|s&p|nasdaq|dow|ftse|nikkei|hang seng|sensex|ipo|merger|acquisition|takeover|deal|private equity|hedge fund|asset manager|insurance|insurer|crypto|bitcoin|stablecoin|sec|regulator|fintech|bond|debt|credit|loan|mortgage|earnings|profit|revenue|銀行|股市|股票|股價|美股|台股|港股|a股|指數|ipo|上市|併購|收購|私募|基金|保險|加密貨幣|比特幣|穩定幣|監管|金融|債券|債務|信貸|貸款|房貸|財報|獲利|營收",
    "醫療": "health|healthcare|hospital|drug|drugs|drugmaker|pharma|pharmaceutical|biotech|vaccine|fda|clinical trial|medicine|medical|disease|outbreak|virus|cancer|obesity|glp-1|insulin|醫療|醫院|藥|製藥|藥廠|生技|疫苗|臨床|疾病|疫情|病毒|癌|健保",
    "消費": "retail|retailer|consumer|shoppers|shopping|black friday|cyber monday|holiday sales|spending|e-commerce|ecommerce|luxury|fashion|restaurant|food prices|beverage|supermarket|walmart|amazon|alibaba|tourism|travel|hotel|gaming|streaming|零售|消費|購物|黑色星期五|雙十一|電商|精品|奢侈品|餐飲|超市|觀光|旅遊|旅客|飯店|酒店|遊戲|串流",
    "農業與環境": "agriculture|agricultural|farm|farmer|farmers|crop|crops|harvest|wheat|corn|maize|soybean|soy|rice|coffee|cocoa|sugar|palm oil|cattle|beef|fertiliser|fertilizer|drought|flood|floods|climate|cop3\\d|emissions|carbon|weather|el nino|la nina|wildfire|deforestation|農業|農民|農產|作物|收成|小麥|玉米|大豆|稻米|咖啡|可可|糖|棕櫚油|牛肉|肥料|乾旱|洪水|水災|氣候|排放|碳|天氣|聖嬰|反聖嬰|野火|森林",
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
_WEAK = {"us", "fed", "gas", "deal", "rates", "economy", "economic", "tech", "auto", "ai", "ev", "port", "credit", "bond", "debt"}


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
    hint = source.get("industry_hint")
    if hint:
        ind[hint] = ind.get(hint, 0) + 2.5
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
