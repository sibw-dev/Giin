# -*- coding: utf-8 -*-
"""Person and organization name cleansing, corporate normalization, local misread repair, and entity keys."""

import re
from typing import Dict, List, Optional, Tuple
import unicodedata

from .loader import load_dictionary
from .models import CleansedField
from .preprocess import preprocess_common

_KANJI_RE = r"\u4e00-\u9fff"
_KANA_RE = r"\u30a1-\u30f6\u30fc"

_HONORIFIC_TAIL_RE = re.compile(r"(?:\s*[\(（]?\s*(?:様|殿)\s*[\)）]?)+$")
_PRE_CORP_EDGE_NOISE_RE = re.compile(
    r"""^[\s\u3000"'`´‘’“”.,、。・:;?/\\|_~〜‐\-–—―+\*=<>＜＞\[\]{}〈〉《》■□●○▲△▼▽◆◇★☆※†‡§¶]+"""
    r"""|[\s\u3000"'`´‘’“”,、。・:;?/\\|_~〜‐\-–—―+\*=<>＜＞\[\]{}〈〉《》■□●○▲△▼▽◆◇★☆※†‡§¶]+$"""
)
_LEAD_STRAY_SYMBOL_RE = re.compile(
    r"""^[\s\u3000"'`´‘’“”.,、。・:;?/\\|_~〜‐\-–—―+\*=<>＜＞\[\]{}〈〉《》■□●○▲△▼▽◆◇★☆※†‡§¶\)\]）】」』〕]+"""
)
_TRAIL_STRAY_SYMBOL_RE = re.compile(
    r"""[\s\u3000"'`´‘’“”,、。・:;?/\\|_~〜‐\-–—―+\*=<>＜＞\[\]{}〈〉《》■□●○▲△▼▽◆◇★☆※†‡§¶\(\[（【「『〔]+$"""
)
_TRAIL_DOT_NON_ASCII_RE = re.compile(r"(?<![A-Za-z])\.+$")
_TRAIL_SPACED_CHECKMARK_RE = re.compile(r"[\s\u3000]+[!！ノﾉ]+$")
_TRAIL_CHECKMARK_NON_KATA_NO_RE = re.compile(
    r"(?<!くとうて)(?<=[\u4e00-\u9fff\u3005\u3040-\u309f\)）\]」』】・、。./])[ノﾉ]+$"
)
_TRAIL_KATA_MULTI_NO_RE = re.compile(r"(?<=[\u30a1-\u30f6\u30fc])[ノﾉ]{2,}$")
_TRAIL_KATA_ORG_SUFFIX_NO_RE = re.compile(
    r"(ホテル|ビル|センター|サービス|システム|リース|レンタカー|モータース|パートナーズ|セミナー|"
    r"プランニング|ホールディングス?|コーポレーション|コーボレーション|ステーション|ストア|ハウス|"
    r"ジャパン|エネルギー|カンパニー|プリント|ダイレクト|スタイル|ワークス|ライオンズクラブ|"
    r"コピー|セゾン|トリガー|フラット|シンプル|ユニゾン|デンキ|ニトリ|コジマ|ジェーシービー|"
    r"アネックス|パック|マックス|リレーションズ|インターナショナル|アオキ|ランボー|プラス|ラボ|"
    r"グループ|ネットワーク|オフィス|ショップ|マート|レストラン|カフェ|クリニック|スタジオ|"
    r"エージェンシー|ツーリスト|トラベル|リゾート|タクシー|クレジット|ファイナンス)[ノﾉ]+$"
)
_GARBLED_SONOTA_KIFU_RE = re.compile(r"^(?:そ(?:の)?他|そ他)[その他の寄寄付害附跡作地市吉は]{2,}$")
_BOILERPLATE_INSTRUCTION_RE = re.compile(
    r"(?:"
    r"その他の支出.*(?:一括|まとめて|欄に)"
    r"|別葉にしてください"
    r"|右上の(?:項|別区分)"
    r"|対価の支払をした者の区分"
    r"|本部又は支[部都]から供与された交付金に係る収入"
    r"|のいすれかを"
    r"|5万円以下の[寄奇][附所]は"
    r"|^\(?[ア-オ]\)(?:個人|法人その他の団体|政治団体)からの寄附$"
    r"|議員関係.*1万円超"
    r")"
)
_ORG_TRAIL_LINE_NOISE_RE = re.compile(
    r"(株式会社|合同会社|有限会社|合資会社|合名会社|本部|総支部連合会|支部連合会|総支部|支部|"
    r"委員会|協議会|事務所|後援会|連盟|組合|協会|学会|研究会|銀行|金庫|病院|大学|学校|"
    r"公明党|参政党|自民党|自由民主党|立憲民主党|国民民主党|社会民主党|日本維新の会|日本保守党|れいわ新選組|チームみらい|日本共産党)"
    r"[\s\u3000]*[ノ一]+$"
)
_JP_CHAR_CLASS = r"\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff\u3005\u3006\u3007\u30fc\uff10-\uff19\uff21-\uff3a\uff41-\uff5a"
_JP_INTERNAL_SPACE_RE = re.compile(rf"([{_JP_CHAR_CLASS}])[\s\u3000]+([{_JP_CHAR_CLASS}])")
_LEADING_DITTO_PREFIX_RE = re.compile(r"^(?:[〃\"”“″′]|同上|上同)[\s\u3000]+(?=[\u4e00-\u9fff\u3040-\u30ffA-Za-z（(])")
_TRAIL_STANDALONE_ICHI_RE = re.compile(r"[\s\u3000]+一$")
_LEAD_PARTY_INDEX_RE = re.compile(
    r"^\d{1,3}[\s\u3000]*(?=(?:自由民主党|立憲民主党|公明党|日本共産党|国民民主党|日本維新の会|参政党|れいわ新選組|社会民主党|日本保守党|チームみらい|"
    r"おきなわ維新の会|おおいた維新の会|広島維新の会|徳島維新の会|大阪維新の会|東京維新の会|兵庫維新の会|京都維新の会|福岡維新の会|神奈川維新の会))"
)
_TRAIL_KOFUKIN_RE = re.compile(r"(本部|総支部連合会|支部連合会|総支部|支部)交付金$")
_TRAIL_SHIBUCHO_RE = re.compile(r"(支部)支部長[\u4e00-\u9fff\u3040-\u30ff]{2,8}$")
_TRAIL_FILE_SUFFIX_RE = re.compile(r"(?:_(?:\d*teiki\d*(?:_\d+)?|unnamed)|\([0-9]{5,}\))$", re.IGNORECASE)
_TRAIL_ATTACHED_AMOUNT_RE = re.compile(
    r"(?<=[\u4e00-\u9fff\u3040-\u30ff\)）])[\s\u3000]*[$¥]?\d{1,3}(?:[,.]\d{2,4})+$"
)
_OCR_GRANT_HEADER_PREFIX_RE = re.compile(r"^交付金の供与を受けた本部又は支部の名称[\s\u3000]*")
_OCR_LEAD_SHORT_ASCII_PARTY_RE = re.compile(
    r"^(?:[A-Z]{2,5}[\s\u3000]+(?=自由民主党|立憲民主党|国民民主党|公明党|日本共産党|日本維新の会|参政党)"
    r"|[A-Z0-9][,.\s\u3000]+(?=自由民主党|立憲民主党|国民民主党|公明党|日本共産党|日本維新の会|参政党|れいわ新選組|社会民主党|日本保守党)"
    r"|[a-z]{3,}[\s\u3000]+(?=[\u4e00-\u9fff]{2,})"
    r"|0[\s\u3000]*\.[\s\u3000]*[A-Za-z]{1,3}[\s\u3000]+(?=[\u4e00-\u9fff]{2,}))"
)
_OCR_TRAIL_CHECKBOX_KOU_RE = re.compile(
    r"(党本部|本部|支部連合会|総支部連合会|政治連盟|連盟|総支部|支部|後援会|委員会|中道改革連合)[\s\u3000]*[口ロ!！]+$"
)
_BALANCED_BRACKET_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("(", ")"),
    ("（", "）"),
    ("「", "」"),
    ("『", "』"),
    ("【", "】"),
    ("〔", "〕"),
)
_NAME_INVALID_SYMBOL_RE = re.compile(r"[$%#@!*+=?<>\\/|{}\[\]~;:,\^`\"']")
_ASCII_WORDS_RE = re.compile(r"\b[A-Za-z]{2,}\b")
_CORP_BRAND_PREFIX_RE = re.compile(
    r"(?:^|[^A-Za-z])"
    r"(?:NTT|JR|ANA|JAL|NHK|JTB|TKC|KDDI|NEC|ENEOS|SONY|CANON|RICOH|FUJITSU|HITACHI|"
    r"TOSHIBA|PANASONIC|SHARP|YAMAHA|HONDA|TOYOTA|NISSAN|SUZUKI|LEXUS|BMW|MAZDA|DAIHATSU|SUBARU|"
    r"AEON|LAWSON|FAMILYMART|SOFTBANK|RAKUTEN|YAHOO|GOOGLE|AMAZON|APPLE|META|LINE|MICROSOFT)"
    r"(?:[^a-z]|$)"
)
_CORP_MIXED_SHOP_RE = re.compile(
    r"(?:ビル(?:ディング)?$|ガス(?:会社|株式会社|事業|供給|料金|代)|"
    r"^(?:東京|大阪|東邦|西部|北海道|京葉|広島|仙台|静岡|日本|中部)ガス|"
    r"(?:TAXI|HOTEL|CAFE|RESORT|STORE|SHOP|STUDIO|OFFICE|GROUP|CORP|INC|LTD|LLC)\b|"
    r"^(?:the\s+[a-z]|(?:[A-Za-z]{4,}|[A-Za-z]+\s+[A-Za-z]+)(?:[\u4e00-\u9fff]{1,6}(?:橋|口|駅|店|堂|亭|屋|館))?)$)",
    re.IGNORECASE,
)

# Shared ditto & subtotal/header leak predicates (single SSoT for L0.5 details, L1 cleansing, L1.5 metadata, L3 core_etl)
DITTO_ONLY_TOKENS = frozenset({
    "〃", '"', "”", "“", "″", "′", "'", "''", "’", "‘", "〝", "〞",
    "!!", "!", "II", "FF", "ff", "ll", "同上", "上同", "同上通り", "同上上同一", "同左", "一一", "〃11",
})
_SUBTOTAL_OR_SHEET_NOISE_RE = re.compile(
    r"^(?:小言十|合合計|計合計|このいな|この[頁項]の.*|の頁の小.*|本頁上記の?.*|上記の小.*|別紙明細書?|別紙.*|明細別紙|"
    r"\(?[小合計総]+計?\)?|\(\d{1,3}\)計|[A-Za-z]計合?|\(?内訳\)?|政党交付金|政党支部交付金.*|"
    r"そ(?:の)?他.*(?:寄|害)附.*|この\([A-Za-z0-9]+\)|"
    r"1?[丁行]番[号方].*|\(\d+\)\(\d+\)|"
    r"[\d,\.\-ー―\s/:()（）\[\]{}・]+(?:円)?|"
    r"(?:\d{1,2}\s+){3,}\d{1,2}.*|"
    r"[\d\$\s\.,\-+*/=・]+|[A-Za-z0-9]{1,2}|[一二三四五六七八九十]{1}|一一+)$"
)
_PURE_NUM_DATE_YEN_RE = re.compile(r"^[\d,\.\-ー―\s/:()（）\[\]{}・]+(?:円)?$")
_SEQUENTIAL_ROW_NUMS_RE = re.compile(r"^(?:\d{1,2}\s+){3,}\d{1,2}")
_ASCII_STUTTER_GIBBERISH_RE = re.compile(r"^[A-Z]{15,}$")
_ASCII_CODE_NOISE_RE = re.compile(
    r"^(?:(?:MAN|TES|TOT|TOTAL|SUB|SUM|NO\.?|ID|PDF|FAX|TEL)|[A-Z]{2,5}(?:\s+\d+){1,4}|[A-Z]\s*\d{1,4})$"
)
_DIGIT_ASCII_GIBBERISH_RE = re.compile(r"^\d+\.\d+.*[A-Za-z]{4,}")
_SHORT_LOWER_GIBBERISH_RE = re.compile(r"^(?:[a-z]{1,2}\s+){1,2}[a-z]{1,2}$")
_MULTIROW_CORRUPT_STUTTER_RE = re.compile(r"TOTAL[\s_]*(?:STALE)?STATE|STATE[\s_]*TOTAL", re.IGNORECASE)
_MULTIROW_ORG_MARKER_RE = re.compile(
    r"(?:株式会社|有限会社|合同会社|一般社団法人|公益社団法人|一般財団法人|公益財団法人|"
    r"自由民主党|立憲民主党|公明党|日本共産党|国民民主党|参政党|れいわ新選組|日本維新の会|日本保守党)"
)
_POLITICAL_PROTECT_RE = re.compile(
    r"(?:国民政治協会|政治連盟|政治団体|後援会|選挙区|総支部|支部|政党|"
    r"医療法人連盟|政治活動|政策活動|政策実現|政策推進|政治・社会連盟|"
    r"推薦議員|をよくする会|を守る会|を応援する会|に政治を活かす会|くらし委員会|交通政策研究会|"
    r"地区委員会|中央委員会|県委員会|府委員会|都委員会|道委員会|党本部|"
    r"自由民主党|立憲民主党|公明党|日本共産党|国民民主党|日本維新の会|参政党|"
    r"れいわ新選組|社会民主党|日本保守党|チームみらい|中道改革連合|幸福実現党)"
)
_LEAD_DATE_CHAIN_RE = re.compile(
    r"^(?:(?:R[67]/\d{1,2}/\d{1,2}|令和\d年\d{1,2}月\d{1,2}日)[\s\u3000]*)+(?=(?:[^\s\dR令]|\d{1,2}世紀))"
)
_PURE_STREET_ADDR_RE = re.compile(
    r"^(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{1,3}県)?[\u4e00-\u9fff]{1,5}[市区町村郡][^\s\u3000]{0,22}\d+[\-－ー丁目番]\d"
)
_NON_ADDR_ORG_MARKER_RE = re.compile(
    r"(?:株式会社|有限会社|合同会社|支部|総支部|連合会|委員会|協議会|後援会|連盟|協会|研究会|懇話会|政治団体|議員団|の会|党|本部|事務所|事務局|病院|銀行|ホテル|ビル)"
)
_LOCAL_ASSEMBLY_GROUP_RE = re.compile(
    r"(?:議会会派|議会議員団|会議員団|(?:県|府|都|道|市|区|町|村)議会[\u4e00-\u9fff]{0,10}議員団$|(?:県|府|都|道|市|区|町|村|指定都市)議会議員連盟|政策研究議員連盟|議員連盟|(?:県|府|都|道|市|区|町|村)議団$|[一二三四五六七八九十\d]+市[一二三四五六七八九十\d]*町議員団$)"
)
_NATIONAL_DIET_CAUCUS_RE = re.compile(r"国会議員団")
_NON_ENTITY_EXACT_GARBAGE = frozenset({"tat", "TOT", "SUM", "SUB", "N/A", "NA", "ing", "res", "(v)", "pric", "theof", "matof", "livet", "marjorj", "toncole", "rease"})
_OCR_CONT_FOOTER_RE = re.compile(r"(?:^|[\s\-:])CONT(?:ENT|ER|ION|HENT|$|[A-Z]{4,})", re.IGNORECASE)
_OCR_TAL_ACH_FOOTER_RE = re.compile(r"^(?:tal|ach|tot)\s+\d{2,3}(?:[\s\.]+\d{1,3}){1,3}$", re.IGNORECASE)
_OCR_PAGE_RANGE_TAIL_RE = re.compile(r"[\s\u3000]*[\(（][Pp]\s*\d+\s*[~〜\-–—]\s*\d+[\)）]$")
_OCR_LEAD_CHECK_V_PARTY_RE = re.compile(
    r"^[Vv✓✔][\s\u3000]+(?=(?:自由民主党|立憲民主党|公明党|日本共産党|日本維新の会|国民民主党|れいわ新選組|参政党|社会民主党|日本保守党))"
)
_OCR_DAI_I_KU_RE = re.compile(r"第[IＩ](?=区(?:総支部|支部))")
_RECEIPT_NO_ONLY_RE = re.compile(r"^(?:No\.?|NO\.?|№)\s*[-ー―:#・]?\s*\d+$", re.IGNORECASE)
_PURE_PURPOSE_MEMO_RE = re.compile(
    r"^(?:寄附交付金|交付金|会費|年会費|党費|広報費|組織活動費|政治活動費|"
    r"機関紙誌の発行事業費|その他の事業費|その他の経費|経常経費|費用|雑費|"
    r"調査研究費(?:として)?|自己資金の返還|借入金の?返済|振込|引落|口座振替|"
    r"レンタカー代|亘両リース料|車両リース料|政務活動費(?:と)?按分[\d/]+(?:\([^)]*\))?|"
    r"の?寄附に対しての返金|た、小分類した費目ごとに別)$"
)
_PURE_DATE_CHAIN_RE = re.compile(
    r"^(?:(?:(?:R|令)\s*[5678][\.\-/／\s]\s*\d{1,2}(?:[\.\-/／]\d{1,2})?|20[12]\d年\d{1,2}月\d{1,2}日|令和\d+年\d{1,2}月\d{1,2}日)[\s\u3000/]*)+$"
)
_EXPLICIT_NON_POL_BRANCH_RE = re.compile(
    r"(?:^(?:\(?[一公]?[社財]\)|（[一公]?[社財]）|\(?独法\)?|（独法）|一般社団法人|公益社団法人|一般財団法人|公益財団法人|NPO法人|特定非営利活動法人)"
    r"|(?:建設業協会|トラック協会|タクシー協会|バス協会|宅地建物取引業協会|宅建協会|LPガス協会|賃貸管理ビジネス協会|賃貸住宅経営者協会|司厨士協会|税理士会|商工会|商工会議所|青年会議所|商店街|観光協会|倫理法人会|倫理研究所|将棋連盟|測量設計業協会|法面保護協会|共済組合|会計事務所|新聞政経懇話会))"
)
_EXPLICIT_NON_POL_BRANCH_PROTECT_RE = re.compile(
    r"(?:国民政治協会|国民政治場会|同同政治協会|政治連盟|政策研究会|政治研究会|政経|後援会|政治団体|政治資金|"
    r"自由民主党|立憲民主党|公明党|日本共産党|国民民主党|日本維新の会|参政党|"
    r"れいわ新選組|社会民主党|日本保守党|チームみらい|中道改革連合|幸福実現党)"
)
_TRAIL_ADDR_ANCHOR_RE = re.compile(
    r"(?P<addr>(?:"
    r"北海道|東京都|大阪府|京都府|"
    r"(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県|"
    r"(?:札幌|仙台|さいたま|千葉|横浜|川崎|相模原|新潟|静岡|浜松|名古屋|京都|大阪|堺|神戸|岡山|広島|北九州|福岡|熊本|那覇|金沢|長崎|高松|松山|高知|鹿児島|宮崎|大分|佐賀|福山|宇都宮|前橋|水戸|甲府|長野|岐阜|津|大津|奈良|和歌山|鳥取|松江|山口|徳島|福井|富山|秋田|盛岡|青森|山形|福島)市"
    r")"
    r".{1,24}?(?:[0-9IＩ]{1,4}[\-－ー丁目番][0-9一二三四五六七八九十]|[0-9一二三四五六七八九十]+丁目|ビル[0-9]+[階FＦ]).*)$"
)
_TRAIL_ADDR_SHOP_SUFFIX_RE = re.compile(
    r"(?:店|支店|営業所|出張所|販売所|会館|ホール|ホテル|支部|連合会|委員会|協議会|後援会|連盟|協会)$"
)
_EXPLICIT_NON_POLITICAL_CORP_RE = re.compile(
    r"(?:日本民主[青靑]年同盟|身本民主青年同盟|株式会社|有限会社|合同会社|合資会社|合名会社|"
    r"^(?:\(?[一公]?[社財]\)|（[一公]?[社財]）|\(?独法\)?|（独法）|NPO法人|特定非営利活動法人)|"
    r"一般社団法人|公益社団法人|一般財団法人|公益財団法人|"
    r"医療法人(?!連盟)|学校法人|宗教法人|社会福祉法人|協同組合|"
    r"(?:農業協同組合|漁業協同組合|森林組合|生活協同組合|商店街振興組合)$|"
    r"(?:商工会議所|商工会|労働組合|労組|青年会議所|ライオンズクラブ|ロータリークラブ)$|"
    r"(?<![A-Za-z])PTA(?![A-Za-z])|(?:体育協会|スポーツ協会|宅建協会|建設業協会)(?:建築部会)?$|"
    r"自治会連合会|自治会|町内会|学部$|"
    r"(?:（株）|\(株\)|（有）|\(有\)|（同）|\(同\)|㈱|㈲)|"
    r"(?:医師会|歯科医師会|薬剤師会|看護協会|弁護士会|税理士会|司法書士会|行政書士会|神社|寺院|寺|実行委員会|営業委員会)$|"
    r"工業組合(?!.*(?:政治連盟|支部))$)"
)

# Shared context-anchored political-org & party OCR misread repairs (single SSoT for L1 clean_name & org_matching)
_JP_OCR_CHAR_CLS = r"\u3005\u3006\u3040-\u309f\u30a0-\u30ff\u31f0-\u31ff\u4e00-\u9fff"
_JP_OCR_SPACE_RE_1 = re.compile(rf"(?<=[{_JP_OCR_CHAR_CLS}0-9])[\s\u3000]+(?=[{_JP_OCR_CHAR_CLS}])")
_JP_OCR_SPACE_RE_2 = re.compile(r"(?<=第)[\s\u3000]+(?=\d)")
_OCR_PARTY_KAKU_RE = re.compile(
    r"(自由民主|立憲民主|国民民主|日本共産|社会民主|公明|参政|幸福実現|日本保守|自民|社民|未来創造|[\u4e00-\u9fff]{2,4}創造)[覚尚学営堂]"
)
_OCR_PARTY_DOT_RE = re.compile(r"(自由|立憲|国民|社会|日本)[\.・･,、\s\u3000]+(民主[党覚尚学営堂]|共産[党覚尚学営堂]|維新の会)")
_OCR_CDP_KANJI_TYPO_RE = re.compile(r"立[森国寄]民主党")
_OCR_SANSEI_SOU_RE = re.compile(r"^総政党(?=.{1,12}(?:支部|総支部|本部|連))")
_OCR_LDP_TA_RE = re.compile(r"^田民主党(?=.{1,12}(?:支部|連|本部))")
_OCR_KOUENKAI_DASH_ICHI_RE = re.compile(r"(?<=[\u4e00-\u9fff\u3040-\u309f]{2})[―ー－\-](?=後援会)")
_OCR_TERABE_SHIBU_RE = re.compile(
    r"(研究会|政党|連盟|選挙区|比例区|支部|区|市|町|村|オホーツク)寺部$"
)
_OCR_TAIL_ASCII_GARBAGE_RE = re.compile(
    r"(後援会|総支部連合会|支部連合会|選挙区支部|総支部|支部|政治連盟|連盟|委員会)"
    r"[\s\u3000]+(?:[A-Za-z0-9]{1,8}[\s\u3000]+){2,}[A-Za-z0-9]{1,8}$"
)
_OCR_REPEATED_FUSION_RE = re.compile(r"([\u3040-\u30ff\u4e00-\u9fffA-Za-z0-9]{6,24})\1{2,}")

# Public trigger regex for donor_normalizer (single SSoT)
POLITICAL_ORG_OCR_TRIGGER_RE = re.compile(
    r"[自目白日][由田山臼][民氏][主王生士]|立[憲森国寄][\.・･\s]*[民氏][主王生士]|"
    r"国民[\.・･\s]*[民氏][主王生士]|社会[\.・･\s]*[民氏][主王生士]|"
    r"公[明邦][党覚掌常兄兒堂]|参政[党覚掌常兄兒堂]|^総政党|^田民主党|日本博新の会|"
    r"国民政治協会|国民政治場会|同同政治協会|【署名】|\[署名\]|"
    r"総文[部郡]|支部巡合会|笛[一二三四五六七八九十0-9]+(?:支部|寸部|寸)|"
    r"[\u4e00-\u9fff\u3040-\u309f]{2}[―ー－\-]後援会|寺部$|"
    r"民主党党本部$|^E本保守党|^コ民主党|第部支一$|"
    r"(?:支部連合八|支部連任云|支部連ト|古邦|方部|古如|支都|千日人|禾目|八日壬)$|"
    r"^[EＥ]本共産党|^首由民主党|^自由主党|^自由民衆党|頁京都|ポーツク|大分国支部連合会|衆『義院|"
    r"自由民主[宅見]|^自由民[説境]|(?:支那|支郡|文部|支方及|務所|を部|市部)連合会$|日本酪農政治運盟$|"
    r"^[A-Z0-9][,.\s\u3000]+(?:自由|立憲|国民|公明|日本|参政|れいわ|社会)|"
    r"(?:→|V|J|#|一|[へヘ])$|"
    r"(?:自由|立憲|国民|社会|日本)[\.・･,、\s]+"
)
_OCR_ABBR_JIMIN_RE = re.compile(r"^自民党(?=.+(?:支部|総支部|選挙区|比例区|本部|連合会|[都道府県]))")
_OCR_ABBR_SHAMIN_RE = re.compile(r"^社民党(?=.+(?:支部|総支部|選挙区|比例区|本部|連合会|[都道府県]))")
_OCR_REGIONAL_ISHIN_GARBAGE_RE = re.compile(
    r"^((?:北海道|青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|東京|神奈川|"
    r"新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|京都|大阪|兵庫|奈良|和歌山|"
    r"鳥取|島根|岡山|広島|山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|"
    r"沖縄|おきなわ|おおいた)維新の会)"
    r"(?!$|議員団|国会議員団|総支部|支部|本部|青年|女性|学生|常任|選挙対策|選対|事務局|政策|後援会|連絡|会計)"
    r"[\s\u3000]*(?:[ロコ世口紙「○].+|.+血球.+|.+泌タル.+|.+非ナル.+|.+トルズ.+)$"
)
_OCR_SUITOU_SEKININSHA_RE = re.compile(r"(選挙事務所)[」』\s\u3000]*出納責任者[\u4e00-\u9fff\u3040-\u30ff]{2,8}$")
_OCR_TITLE_TAIL_RE = re.compile(
    r"(後援会総連合会|総支部連合会|支部連合会|総連合会|連合会|選挙区支部|総支部|支部|後援会|政治連盟|連盟|研究会|協議会|委員会)[\s\u3000:：]*(?:代表|会長|幹事長|支部長)[\s\u3000:：]*[\u4e00-\u9fff\u3040-\u30ff]{1,4}[\s\u3000]?[\u4e00-\u9fff\u3040-\u30ff]{1,4}$"
)
_OCR_KAIKEI_SEKININSHA_RE = re.compile(
    r"(後援会総連合会|総支部連合会|支部連合会|総連合会|連合会|選挙区支部|総支部|支部|後援会|政治連盟|連盟|研究会|協議会|委員会)[\s\u3000:：]*会計責任者[\s\u3000:：]*[\u4e00-\u9fff\u3040-\u30ff]{1,8}$"
)
_OCR_TRAIL_YEAR_FEE_RE = re.compile(
    r"(政治連盟|後援会|総支部|支部|連合会|協議会|研究会)[\s\u3000]*20[12]\d[\s\u3000]*年[令会][曹費]$"
)
_OCR_LDP_GARBLED_PREFIX_RE = re.compile(
    r"^(?:日[出田玉]|白田)[氏民][土王生士]兄(?=.+(?:県|府|都|道|参議院|衆議院|選[挙半学]区|[弟第]))"
)
_OCR_PREF_MOKUTO_HONBU_RE = re.compile(
    r"(北海道|東京都|大阪府|京都府|県|府|都|道|党)木都$"
)
_OCR_TEI_ORD_SHIBU_RE = re.compile(
    r"(?<=(?:選挙区|比例区|選[半学]区))弟([一二三四五六七八九十0-9]+)(?=支部|総支部|選挙区|$)"
)
_OCR_REN_TAIL_NOISE_RE = re.compile(
    r"((?:総)?支部連)[.・･\s\u3000]*(?:(?:AA|DE|LIS|DIT|ヘヘ|ロム|口[耳工玉]|IT|15|合会|合金|会会|同)[.・･\s\u3000]*)+$"
)
_OCR_REN_BARE_RE = re.compile(
    r"^((?:自由民主党|立憲民主党|国民民主党|公明党|日本維新の会|参政党|社会民主党)"
    r"(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県|[\u4e00-\u9fff]{1,4}市)(?:総)?支部連)$"
)
_OCR_RENGO_TAIL_RE = re.compile(
    r"^((?:自由民主党|立憲民主党|国民民主党|公明党|日本維新の会|参政党|社会民主党)"
    r"[^\s\u3000]+?(?:総)?支部連合)(?:[仝全公一人]|[\s\u3000]*[△A][\s\u3000]*[五云]|会[→!])$"
)
_OCR_ORD_YON_HIKI_RE = re.compile(r"(第[一二三四五六七八九十百0-9]{1,4})匹(?=支部|総支部|選挙区)")
_OCR_NIHON_KIKU_RE = re.compile(
    r"日木(?=(?:養豚|商工|商丁|医師|歯科|薬剤|看護|建設|不動産|薬業|行政書士|司法書士|税理士))"
)
_OCR_FORM_HEADER_LEAK_RE = re.compile(
    r"^.*?(?:支出を受けた者の氏名|寄附者の氏名)\s*[（(]団体にあっては[、,\s]*その名称[）)]\s*"
)
_OCR_SHOMEI_NOISE_RE = re.compile(
    r"[\s\u3000]*(?:【署名】|\[署名\])+[\s\u3000】\]]*"
)
# Context-anchored party-name OCR rules (NEVER replace bare 目田/白山 so place names like 大分県目田市[=日田市] stay intact!)
_OCR_LDP_FULL_RE = re.compile(
    r"(?:(?<![\u4e00-\u9fff])[自目白日3３ヨ][由田山臼][民氏元][主王生士][党覚掌常兄兒営堂光]"
    r"|^(?:由民主|目田氏|自田民|自由氏|自主民|白山民|自由元|巨庄民|自在民|自庄民|巨由民|自臼民|巨民|自民|山山共)[主王生士][党覚掌常兄兒営堂光])"
)
_OCR_YAMAGUCHI_CITY_TYPOS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<=山口県)岩[玉目]市"), "岩国市"),
    (re.compile(r"(?<=山口県)周[西區]市"), "周南市"),
    (re.compile(r"(?<=山口県)山陽ハ野田行"), "山陽小野田市"),
)
_OCR_LDP_MISSING_TO_RE = re.compile(
    r"(?<![\u4e00-\u9fff])[自目白日][由田山臼][民氏元][主王生士](?![党覚掌常兄兒営堂])(?=(?:北海道|東京都|大阪府|京都府|(?:[\u4e00-\u9fff](?![党覚掌常兄兒営堂])){1,2}[\u4e00-\u9fff][県府]|本部|総支部|支部|参議院|衆議院))"
)
_OCR_CDP_FULL_RE = re.compile(r"立憲[民氏][主王生士][党覚掌常兄兒営堂]")
_OCR_DPFP_FULL_RE = re.compile(r"国民[民氏][主王生士][党覚掌常兄兒営堂]")
_OCR_SDP_FULL_RE = re.compile(r"社会[民氏][主王生士][党覚掌常兄兒営堂]")
_OCR_KOMEI_FULL_RE = re.compile(r"公[明邦][党覚掌常兄兒堂]")
_OCR_SANSEI_FULL_RE = re.compile(r"参政[党覚掌常兄兒堂]")
_OCR_JCP_FULL_RE = re.compile(r"日本共[産產][党覚掌常兄兒堂]")
_OCR_ISHIN_PREFIX_RE = re.compile(r"(?<![\u4e00-\u9fffA-Za-z])[三ヨ口目曰EＥ]\s*本維新の会")
_OCR_SOUSHIBU_TYPO_RE = re.compile(r"総文[部郡]")
_OCR_SHIBU_AFTER_ORD_RE = re.compile(r"(?<=第[一二三四五六七八九十百0-9])(?:寸部|古部|支郡|支鄂)")
_OCR_FUE_ORD_SHIBU_RE = re.compile(r"笛([一二三四五六七八九十0-9]+)(?:支部|寸部|寸)")
_OCR_SENKYOKU_TYPO_RE = re.compile(r"(選挙|比例)[又団✕×xX]")
_OCR_SENKYOKU_SHIBU_SWAP_RE = re.compile(r"(?<=[一二三四五六七八九十百0-9])選挙部支区")
_OCR_LDP_INVERTED_2LINE_RE = re.compile(r"^区支部(?:自由民)?主党(.+選挙)$")
_OCR_LDP_INVERTED_PREF_RE = re.compile(
    r"^(?:区|又|白山)支部.*?(北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県)(第[一二三四五六七八九十百0-9]+選挙)$"
)
_OCR_LDP_KI_BRANCH_RE = re.compile(
    r"^季[X✕×]?支部(北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県)(第[一二三四五六七八九十百0-9]+)選(?:挙)?$"
)
_OCR_LDP_MISSING_JI_RE = re.compile(
    r"^[3３ヨ]?由民主党(?=.+(?:北海道|東京都|大阪府|京都府|県|支部|選挙区|比例区|本部))"
)
_OCR_ORD_YON_HI_RE = re.compile(r"第匹(?=支部|総支部|選挙区)")
_OCR_ORD_ICHI_KO_RE = re.compile(r"第工(?=選挙|支部)")
_OCR_COMPLETE_BRANCH_UNSPACED_GARBAGE_RE = re.compile(
    r"^((?:自由民主党|立憲民主党|公明党|日本維新の会|国民民主党|日本共産党|参政党|れいわ新選組|社会民主党|日本保守党)"
    r"[^\s\u3000]+?(?:総支部連合会|支部連合会|選挙区支部|比例区第[一二三四五六七八九十百0-9]+(?:総支部|支部)))"
    r"(?!$|[\(（]|青年|女性|学生|常任|選挙対策|選対|事務局|本部|政策|後援会|連絡|会計|支部|の会|公(?:\s|$))([\u30a1-\u30f6\u30fc\u4e00-\u9fff]{4,})$"
)
_OCR_PROPORTIONAL_HYPHEN_RE = re.compile(
    r"((?:立憲民主党|自由民主党|公明党|日本維新の会|国民民主党)参議院比例(?:区)?第)(\d)-(\d)(総支部|支部)"
)
_OCR_SHIBU_TAIL_TYPO_RE = re.compile(r"支望$")
_OCR_SHIBU_RENGO_KO_RE = re.compile(r"(?:総)?支部連(?:合)?[公令合金]$")
_OCR_TRAILING_ROW_NUM_RE = re.compile(
    r"(総支部連合会|支部連合会|選挙区支部|総支部|支部|本部|委員会|後援会|政治連盟|国会議員団)(?:[\s\u3000]+(?:\d{1,3})|[\(（]\d{1,3}[\)）]|\d{1,2})$"
)
_OCR_COMPLETE_PARTY_BRANCH_TAIL_RE = re.compile(
    r"^((?:自由民主党|立憲民主党|公明党|日本維新の会|国民民主党|日本共産党|参政党|れいわ新選組|社会民主党|日本保守党)"
    r"[^\s\u3000]+?(?:総支部連合会|支部連合会|選挙区支部|比例区第[一二三四五六七八九十百0-9]+(?:総支部|支部)|第[一二三四五六七八九十百0-9]+(?:総支部|支部)|[都道府県]総支部|国会議員団))"
    r"[\s\u3000]+(?!青年|女性|学生|常任|選挙対策|選対|事務局|本部|政策)(.+)$"
)
_OCR_SHIBU_TAIL_GARBAGE_RE = re.compile(
    r"(選挙区支部|総支部|国会議員団)(?:口上砿.*|口上総.*|口上船.*|製造館町.*|以上線式.*|ロナル.*|コナル.*|コナ姫.*|口纸新.*|口上泌.*|「上級.*|\{+\s*)$"
)
_OCR_ORD_BUNBU_TAIL_RE = re.compile(r"(?<=(?:選挙区|比例区))(第[一二三四五六七八九十百0-9]+)文部$")
_OCR_FU_TYPO_RE = re.compile(r"(京都|大阪)付")
_POLITICAL_PARTY_PREFIXES: Tuple[str, ...] = (
    "自由民主党", "立憲民主党", "公明党", "日本維新の会", "国民民主党",
    "日本共産党", "参政党", "れいわ新選組", "いのちの党", "社会民主党",
    "日本保守党", "チームみらい", "みんなでつくる党", "国民政治協会",
)
_POLITICAL_ORG_HINT_KEYWORDS: Tuple[str, ...] = (
    "選挙区", "参議院選", "参議院比", "衆議院選", "衆議院比",
    "支部連", "総支部連", "後援会", "政治連盟", "政策研究会",
    "政党支部", "総支部", "支部連合会", "支部", "維新の会",
)


def strip_attached_ditto_noise(name: Optional[str]) -> str:
    """Strip attached leading/trailing ditto artifacts while preserving short real names."""
    s = unicodedata.normalize("NFKC", name or "").strip()
    if not s:
        return ""
    s = re.sub(r"^(?:上同|同上)\s*[}\]」)）]\s*(?=\S)", "", s).strip()
    m_rep = re.match(r"^(.{2,}?)(?:上同|同上){2,}.*$", s)
    if m_rep:
        cand = m_rep.group(1).strip()
        if len(re.sub(r"[\s\u3000]+", "", cand)) >= 2:
            s = cand
    m_one = re.match(r"^(.{3,}?)(?:上同|同上)$", s)
    if m_one:
        cand = m_one.group(1).strip()
        if len(re.sub(r"[\s\u3000]+", "", cand)) >= 3 and not is_ditto_token(cand):
            s = cand
    return s


def is_ditto_token(name: Optional[str]) -> bool:
    """Return True when `name` is a standalone or OCR-garbled ditto marker (e.g. '〃', '同上1', '(同上)')."""
    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", name or ""))
    if not comp:
        return False
    if comp in DITTO_ONLY_TOKENS:
        return True
    if comp in ("(同上)", "(上同)", "(同左)"):
        return True
    if re.fullmatch(r"[〃\"””“″′'’‘〝〞,、・!\?\.]+", comp):
        return True
    if "同上" in comp or "上同" in comp or "同左" in comp:
        rem = re.sub(r"[同上左向通り同一口江〃\"””“″′'’‘〝〞()（）\[\]\d,、・!\?\.]+", "", comp)
        if not rem:
            return True
    if ("〃" in comp or '"' in comp or "”" in comp or "“" in comp) and not re.search(r"[\u4e00-\u9fff\u3040-\u30ff]{2}", comp):
        rem = re.sub(r"[〃\"””“″′'’‘〝〞,、・!\?\.\(\)\dA-Za-z]", "", comp)
        if not rem:
            return True
    return False


def is_subtotal_leak_name(name: Optional[str]) -> bool:
    """Return True when a name cell contains leaked subtotal/footer text (e.g. 'このいな', '小言十', 'その他の寄附')."""
    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", name or ""))
    if not comp:
        return False
    stripped_ditto = re.sub(r"^(?:〃|同上|上同|同左)+", "", comp)
    return bool(
        comp in (
            "小言十", "合合計", "計合計", "このいな", "このの計", "小計", "合計", "総計", "計",
            "(計)", "この小計", "この頁の小計", "本頁上記の小計", "本頁上記小計", "上記の小計", "内訳", "(内訳)", "政党交付金",
            "(本年の収入額)", "本年の収入額", "支出総額", "(前年からの繰越額)", "翌年への繰越額",
        )
        or re.fullmatch(r"(?:\(計\)|（計）|小計|合計|総計){1,3}", stripped_ditto)
        or comp.startswith(("この頁の", "この頁小", "の頁の小", "この項の小", "本頁上記", "上記の小", "政党支部交付金", "小の貝の小", "この貝の小", "その他の奇"))
        or re.fullmatch(r"そ(?:の)?他.*(?:寄|害)附.*", comp)
        or (_GARBLED_SONOTA_KIFU_RE.fullmatch(comp) and ("寄" in comp or "附" in comp or "害" in comp))
        or re.fullmatch(r"この\([A-Za-z0-9]+\)", comp)
        or re.fullmatch(r"1?[丁行]番[号方].*", comp)
        or re.fullmatch(r"\(\d+\)\(\d+\)", comp)
    )


def is_non_entity_reference_name(name: Optional[str]) -> bool:
    """Return True when a name cell holds a sheet reference, row index, or OCR gibberish rather than an entity."""
    raw_norm = unicodedata.normalize("NFKC", name or "").strip()
    comp = re.sub(r"[\s\u3000]+", "", raw_norm)
    if not comp:
        return True
    if comp in ("別紙明細書", "別紙明細", "別紙", "明細別紙") or comp.startswith("別紙"):
        return True
    if _BOILERPLATE_INSTRUCTION_RE.search(comp):
        return True
    if comp.lower() in _NON_ENTITY_EXACT_GARBAGE or comp in _NON_ENTITY_EXACT_GARBAGE:
        return True
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", raw_norm):
        if _OCR_CONT_FOOTER_RE.search(raw_norm) or _OCR_TAL_ACH_FOOTER_RE.match(raw_norm):
            return True
        if re.fullmatch(r"(?:to\s+o\s+in\.\d+|to\.\d+|mo\.\s*\d+\s*\.\d+|l\.\s*(?:\(\s*\)\s*)+\(\d+\)|j\.?\s*[\d\.\s]+)", raw_norm, re.IGNORECASE):
            return True
    if _PURE_STREET_ADDR_RE.match(comp) and not _NON_ADDR_ORG_MARKER_RE.search(comp):
        return True
    if len(comp) <= 2 and not re.search(r"[\u4e00-\u9fff]{2}", comp):
        return True
    if _PURE_NUM_DATE_YEN_RE.match(raw_norm) or _SEQUENTIAL_ROW_NUMS_RE.match(raw_norm):
        return True
    if _RECEIPT_NO_ONLY_RE.match(raw_norm) or _PURE_PURPOSE_MEMO_RE.match(comp) or _PURE_DATE_CHAIN_RE.match(raw_norm):
        return True
    if _ASCII_CODE_NOISE_RE.match(raw_norm):
        return True
    if _SHORT_LOWER_GIBBERISH_RE.match(raw_norm) or _DIGIT_ASCII_GIBBERISH_RE.match(comp):
        return True
    if _ASCII_STUTTER_GIBBERISH_RE.match(comp):
        vowels = sum(1 for ch in comp if ch in "AEIOU")
        if vowels / len(comp) < 0.25:
            return True
    if re.fullmatch(r"そ?の[\.\-ー_]?[1-9]\d?|そのう", comp) or (
        comp.startswith(("その15", "その16")) and len(comp) <= 16
    ):
        return True
    return bool(_SUBTOTAL_OR_SHEET_NOISE_RE.match(comp))


def is_merged_multirow_corrupt_name(name: Optional[str]) -> bool:
    """Return True when a name cell holds collapsed multi-row OCR concatenation (e.g. 60+ chars spanning multiple orgs/dates)."""
    raw_norm = unicodedata.normalize("NFKC", name or "").strip()
    if not raw_norm:
        return False
    if _MULTIROW_CORRUPT_STUTTER_RE.search(raw_norm):
        return True
    comp = re.sub(r"[\s\u3000]+", "", raw_norm)
    if len(comp) < 60:
        return False
    if len(_MULTIROW_ORG_MARKER_RE.findall(comp)) >= 2:
        return True
    if len(re.findall(r"(?:R\d\.\d{1,2}\.\d{1,2}|20\d{2}[/\-]\d{1,2}[/\-]\d{1,2})", comp)) >= 2:
        return True
    if len(re.findall(r"\d{1,3}(?:,\d{3})+", comp)) >= 3:
        return True
    tokens = [t for t in re.split(r"[\s\u3000]+", raw_norm) if t]
    if len(tokens) >= 6:
        return True
    return False


def is_local_assembly_group_name(name: Optional[str]) -> bool:
    """Return True for local assembly caucuses/groups/leagues (Q1 approved non-filing separation).

    Explicitly excludes national `国会議員団` and bare major-party HQ names.
    """
    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", name or ""))
    if not comp:
        return False
    if _NATIONAL_DIET_CAUCUS_RE.search(comp):
        return False
    if comp in _POLITICAL_PARTY_PREFIXES:
        return False
    return bool(_LOCAL_ASSEMBLY_GROUP_RE.search(comp))


def split_trailing_address_from_name(name: Optional[str]) -> Tuple[str, str]:
    """Split a trailing Japanese street address concatenated onto a person/organization name.

    Returns `(clean_name, extracted_address)`, or `(original, "")` when unsafe or no trailing address is found.
    """
    orig = unicodedata.normalize("NFKC", str(name or "")).strip()
    if not orig or len(orig) < 8:
        return orig, ""
    if re.match(r"^(?:〒|北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県)", orig):
        return orig, ""
    m = _TRAIL_ADDR_ANCHOR_RE.search(orig)
    if not m or m.start() < 3:
        return orig, ""
    prefix = orig[: m.start()].strip().rstrip(" /・･,、")
    addr = m.group("addr").strip()
    if len(prefix) < 3 or re.fullmatch(r"[\d\s\-ー―.,、。/()（）]+", prefix):
        return orig, ""
    if prefix in _POLITICAL_PARTY_PREFIXES:
        return orig, ""
    # Protect shop/branch names ending with 店/支部/etc. when no concrete street number follows
    if _TRAIL_ADDR_SHOP_SUFFIX_RE.search(addr) and not re.search(r"\d+[\-－ー]\d+|\d+番", addr):
        return orig, ""
    # Avoid splitting names like `自由民主党東京都...` (party prefix + region branch)
    if any(prefix.startswith(p) for p in _POLITICAL_PARTY_PREFIXES) and re.search(r"(?:支部|連合会|委員会|選挙区|比例区)", addr):
        return orig, ""
    # Avoid splitting pure branch names ending with `ビル3階` absent a street digit (already required by regex)
    return prefix, addr


def is_explicit_non_political_corp_name(name: Optional[str]) -> bool:
    """Return True for clearly non-political corporations, foundations, cooperatives, or trade associations.

    Explicitly preserves political organizations such as 政治連盟, 後援会, 支部, parties, and 一般財団法人国民政治協会.
    """
    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", name or ""))
    if not comp:
        return False
    # Neighborhood associations (e.g. 立川市自治会連合会高松町支部) are non-political even with trailing 支部
    if re.search(r"(?:自治会連合会|自治会|町内会)", comp) and not re.search(
        r"(?:自由民主党|立憲民主党|公明党|日本共産党|国民民主党|日本維新の会|参政党|れいわ新選組|社会民主党|日本保守党|チームみらい|中道改革連合|幸福実現党)",
        comp,
    ):
        return True
    # Non-political youth league (民青同盟) carries 委員会 suffix and 新聞/日報政経懇話会 carries 政経
    if re.search(r"(?:日本民主[青靑]年同盟|身本民主青年同盟|(?:新聞|日報)政経懇話会)", comp):
        return True
    # 200 DPI verified commercial/civil vendors (0 hits in core_organizations; keep 政治連盟/政治活動委員会/政策研究会 protected)
    if re.search(
        r"(?:情報社会研究所|政治広報システム研究所|JAROS/21世紀フォーラム|^(?:雑草の会|視覚障害者友情の会)$)",
        comp,
    ) and not re.search(r"(?:政治連盟|政治活動委員会|政策研究会|労働組合政治連盟)", comp):
        return True
    # Drop 234 Wave 10: explicit non-political public bodies / social welfare / cooperatives / trade groups
    _has_party_or_pol_league = bool(re.search(
        r"(?:自由民主党|立憲民主党|公明党|日本共産党|国民民主党|日本維新の会|参政党|れいわ新選組|社会民主党|日本保守党|チームみらい|中道改革連合|幸福実現党|政治連盟)",
        comp,
    ))
    if not _has_party_or_pol_league:
        if re.search(r"(?:^(?:\(?福\)?|（福）)|社会福祉協議会$|教育委員会$|(?:参議院|衆議院)事務局|共同選果部会$)", comp):
            return True
        if re.search(r"協同組合[^\s]{0,12}支部$", comp):
            return True
        if comp.endswith("経済同友会") and "政経" not in comp and "政治" not in comp:
            return True
    # Explicit non-political legal prefixes / industry associations even when carrying trailing 支部/地方本部
    if _EXPLICIT_NON_POL_BRANCH_RE.search(comp) and not _EXPLICIT_NON_POL_BRANCH_PROTECT_RE.search(comp):
        return True
    if _POLITICAL_PROTECT_RE.search(comp):
        return False
    return bool(_EXPLICIT_NON_POLITICAL_CORP_RE.search(comp))


def strip_japanese_ocr_spaces(text: Optional[str]) -> str:
    """日本語文字間や「第 1」等に混入した OCR 分断空白のみを除去する（英単語間の空白は保持）。"""
    s = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not s:
        return ""
    s = re.sub(r"[\u200b\u200c\u200d\ufeff]+", "", s)
    s = _JP_OCR_SPACE_RE_1.sub("", s)
    s = _JP_OCR_SPACE_RE_1.sub("", s)
    s = _JP_OCR_SPACE_RE_2.sub("", s)
    return re.sub(r"[\s\u3000]+", " ", s).strip()


def repair_political_org_ocr_misreads(text: Optional[str], *, collapse_spaces: bool = False) -> str:
    """文脈付きで政党名・政治団体名・支部名の代表的な OCR 誤読を補正する（大分県目田市等の実在地名は保護）。"""
    s = strip_japanese_ocr_spaces(text) if collapse_spaces else str(text or "").strip()
    if not s:
        return ""
    s = _OCR_FORM_HEADER_LEAK_RE.sub("", s).strip()
    s = _OCR_GRANT_HEADER_PREFIX_RE.sub("", s).strip()
    s = _OCR_SHOMEI_NOISE_RE.sub("", s).strip()
    s = _LEAD_DATE_CHAIN_RE.sub("", s).strip()
    s = _OCR_LEAD_SHORT_ASCII_PARTY_RE.sub("", s).strip()
    s = _OCR_LEAD_CHECK_V_PARTY_RE.sub("", s).strip()
    s = _OCR_PAGE_RANGE_TAIL_RE.sub("", s).strip()
    s = strip_ocr_edge_symbols(s)
    if not s:
        return ""
    s = re.sub(r"^[A-Z]{8,}[\s\u3000]+(?=[\u4e00-\u9fff\u3040-\u30ff])", "", s).strip()
    s = _OCR_TRAIL_CHECKBOX_KOU_RE.sub(r"\1", s)
    s = re.sub(r"(後援会|支部連合会|総支部連合会|総支部|支部|連盟|連合会|委員会|の会)[!！]+$", r"\1", s)
    s = re.sub(
        r"([カキクケコサシスセソタチツテトハヒフヘホ])[`｀]",
        lambda m: {
            "カ": "ガ", "キ": "ギ", "ク": "グ", "ケ": "ゲ", "コ": "ゴ",
            "サ": "ザ", "シ": "ジ", "ス": "ズ", "セ": "ゼ", "ソ": "ゾ",
            "タ": "ダ", "チ": "ヂ", "ツ": "ヅ", "テ": "デ", "ト": "ド",
            "ハ": "バ", "ヒ": "ビ", "フ": "ブ", "ヘ": "ベ", "ホ": "ボ",
        }[m.group(1)],
        s,
    )
    s = s.replace("自臼民主党", "自由民主党")
    s = s.replace("自日民主党", "自由民主党")
    s = s.replace("自日党", "自民党")
    s = s.replace("南国民主党", "自由民主党")
    s = s.replace("日本総新の会", "日本維新の会")
    s = s.replace("日小維新の会", "日本維新の会")
    s = s.replace("大分野、支部連合会", "大分県支部連合会")
    s = s.replace("大分野支部連合会", "大分県支部連合会")
    s = s.replace("自由民三党", "自由民主党")
    s = s.replace("自民民主党", "自由民主党")
    s = s.replace("自主民主党", "自由民主党")
    s = s.replace("自田民主党", "自由民主党")
    s = s.replace("自由民士党", "自由民主党")
    s = s.replace("立憲民主覚", "立憲民主党")
    s = s.replace("氏王社会主義", "民主社会主義")
    s = s.replace("本維新の会議院", "本維新の会衆議院")
    s = re.sub(r"(参政党)束京(?=第\d+支部)", r"\1東京", s)
    s = re.sub(r"(参議院|衆議院)比\s*例[又文](?=第)", r"\1比例区", s)
    s = s.replace("自由民主党に梨県", "自由民主党山梨県")
    s = s.replace("宮城道委員会", "宮城県委員会")
    s = s.replace("地区額会", "地区委員会").replace("地区員会", "地区委員会")
    s = re.sub(r"(地区|県|府|都|道|中央|選挙対策|対策|実行|政治|活動|政策)委会員", r"\1委員会", s)
    s = re.sub(r"委員会員$", "委員会", s)
    s = _OCR_DAI_I_KU_RE.sub("第一", s)
    s = re.sub(r"(?<=総)支[都郎]", "支部", s)
    s = re.sub(r"(第[一二三四五六七八九十百0-9]+|選挙区|比例区|県|府|都|道|市|区|町|村|総)支[都郎](?=連合会|連|長|$|[\s\u3000（(])", r"\1支部", s)
    s = re.sub(r"支[都郎](?=連合会)", "支部", s)
    s = s.replace("統括本括", "統括本部")
    s = s.replace("セミ十一", "セミナー")
    s = re.sub(r"行政[響書][士土]", "行政書士", s)
    s = s.replace("社会民主主議", "社会民主主義")
    s = re.sub(r"^(?:自由民主党|自民党)会計課$", "自由民主党本部", s)
    s = re.sub(r"(?<=[衆参]議院)理学区", "選挙区", s)
    s = re.sub(r"支[\-－ー]\s*部", "支部", s)
    s = _OCR_PARTY_DOT_RE.sub(
        lambda m: m.group(1) + re.sub(r"[覚尚学営堂]$", "党", m.group(2)),
        s,
    )
    s = _OCR_CDP_KANJI_TYPO_RE.sub("立憲民主党", s)
    s = _OCR_SANSEI_SOU_RE.sub("参政党", s)
    s = _OCR_LDP_TA_RE.sub("自由民主党", s)
    if s in ("挙政党", "労政党"):
        s = "参政党"
    s = s.replace("目田民主", "自由民主")
    s = s.replace("目田氏王", "自由民主")
    s = s.replace("公明覚", "公明党")
    s = s.replace("蓮剤師", "薬剤師")
    s = s.replace("税理土", "税理士").replace("税理十", "税理士")
    s = s.replace("県部連合会", "県支部連合会")
    s = s.replace("府部連合会", "府支部連合会")
    s = s.replace("都部連合会", "都支部連合会")
    s = s.replace("道部連合会", "道支部連合会")
    s = _OCR_LDP_FULL_RE.sub("自由民主党", s)
    s = _OCR_LDP_GARBLED_PREFIX_RE.sub("自由民主党", s)
    s = _OCR_LDP_MISSING_TO_RE.sub("自由民主党", s)
    s = _OCR_CDP_FULL_RE.sub("立憲民主党", s)
    s = _OCR_DPFP_FULL_RE.sub("国民民主党", s)
    s = _OCR_SDP_FULL_RE.sub("社会民主党", s)
    s = _OCR_KOMEI_FULL_RE.sub("公明党", s)
    s = _OCR_SANSEI_FULL_RE.sub("参政党", s)
    s = _OCR_JCP_FULL_RE.sub("日本共産党", s)
    s = re.sub(r"^[自旧左F口戸]本共産党", "日本共産党", s)
    s = re.sub(r"^本共産党(?=[\u4e00-\u9fff])", "日本共産党", s)
    s = re.sub(r"^日本共産[受税費員](?=[\u4e00-\u9fff])", "日本共産党", s)
    s = s.replace("山山民主党", "自由民主党")
    s = s.replace("官城県委員会", "宮城県委員会")
    s = re.sub(r"県員会$", "県委員会", s)
    s = re.sub(r"地区委員$", "地区委員会", s)
    s = s.replace("爾部地区委員会", "南部地区委員会")
    s = s.replace("日本維新の会衆議院兵I1県", "日本維新の会衆議院兵庫県")
    s = re.sub(r"(衆議院|参議院)支[四円]$", r"\1支部", s)
    s = re.sub(r"連命会$", "連合会", s)
    s = re.sub(r"及部2連合会$", "支部連合会", s)
    s = re.sub(r"総市部$", "総支部", s)
    s = re.sub(r"支部支部$", "支部", s)
    s = _OCR_ISHIN_PREFIX_RE.sub("日本維新の会", s)
    s = s.replace("日本博新の会", "日本維新の会")
    s = s.replace("選举", "選挙").replace("支邹", "支部").replace("宫城", "宮城").replace("宫崎", "宮崎")
    s = s.replace("覚注創造覚", "未来創造党")
    s = _OCR_PARTY_KAKU_RE.sub(r"\1党", s)
    s = _OCR_NIHON_KIKU_RE.sub("日本", s)
    s = s.replace("總支部", "総支部")
    s = s.replace("總連合", "総連合")
    s = s.replace("連合金", "連合会")
    s = s.replace("支部巡合会", "支部連合会")
    s = s.replace("政覚", "政党")
    s = s.replace("共產党", "共産党")
    s = _OCR_SOUSHIBU_TYPO_RE.sub("総支部", s)
    s = _OCR_SHIBU_AFTER_ORD_RE.sub("支部", s)
    s = _OCR_FUE_ORD_SHIBU_RE.sub(r"第\1支部", s)
    s = _OCR_SENKYOKU_TYPO_RE.sub(r"\1区", s)
    s = re.sub(r"選[半学]区", "選挙区", s)
    s = _OCR_TEI_ORD_SHIBU_RE.sub(r"第\1", s)
    s = _OCR_PREF_MOKUTO_HONBU_RE.sub(r"\1本部", s)
    s = _OCR_SENKYOKU_SHIBU_SWAP_RE.sub("選挙区支部", s)
    s = _OCR_LDP_MISSING_JI_RE.sub("自由民主党", s)
    s = _OCR_ORD_YON_HI_RE.sub("第四", s)
    s = _OCR_ORD_YON_HIKI_RE.sub(r"\1四", s)
    s = _OCR_ORD_ICHI_KO_RE.sub("第一", s)
    s = _OCR_ABBR_JIMIN_RE.sub("自由民主党", s)
    s = _OCR_ABBR_SHAMIN_RE.sub("社会民主党", s)
    s = re.sub(r"第[ー－‐―─━](?=[選挙区総支部十百\d])", "第一", s)
    s = re.sub(r"(第[一二三四五六七八九十百]+)[ー－‐―─━](?=[選挙区総支部])", r"\1一", s)
    s = s.replace("熊木県", "熊本県").replace("烏取県", "鳥取県")
    for _pat, _rep in _OCR_YAMAGUCHI_CITY_TYPOS:
        s = _pat.sub(_rep, s)
    s = _OCR_LDP_INVERTED_2LINE_RE.sub(r"自由民主党\1区支部", s)
    s = _OCR_LDP_INVERTED_PREF_RE.sub(r"自由民主党\1\2区支部", s)
    s = _OCR_LDP_KI_BRANCH_RE.sub(r"自由民主党\1\2選挙区支部", s)
    s = _OCR_COMPLETE_BRANCH_UNSPACED_GARBAGE_RE.sub(r"\1", s)
    s = _OCR_PROPORTIONAL_HYPHEN_RE.sub(r"\1\2\3\4", s)
    s = _OCR_ORD_BUNBU_TAIL_RE.sub(r"\1支部", s)
    s = _OCR_SHIBU_TAIL_TYPO_RE.sub("支部", s)
    s = _OCR_SHIBU_RENGO_KO_RE.sub(lambda m: "総支部連合会" if m.group(0).startswith("総") else "支部連合会", s)
    s = _OCR_REN_TAIL_NOISE_RE.sub(lambda m: "総支部連合会" if m.group(1).startswith("総") else "支部連合会", s)
    s = _OCR_RENGO_TAIL_RE.sub(r"\1会", s)
    s = _OCR_REN_BARE_RE.sub(r"\1合会", s)
    s = _OCR_SHIBU_TAIL_GARBAGE_RE.sub(r"\1", s)
    s = _OCR_REGIONAL_ISHIN_GARBAGE_RE.sub(r"\1", s)
    s = _OCR_SUITOU_SEKININSHA_RE.sub(r"\1", s)
    s = _OCR_KAIKEI_SEKININSHA_RE.sub(r"\1", s)
    s = _OCR_TRAIL_YEAR_FEE_RE.sub(r"\1", s)
    s = _OCR_TITLE_TAIL_RE.sub(r"\1", s)
    s = _OCR_TRAILING_ROW_NUM_RE.sub(r"\1", s)
    s = _OCR_FU_TYPO_RE.sub(r"\1府", s)
    s = _OCR_KOUENKAI_DASH_ICHI_RE.sub("一", s)
    s = _OCR_TERABE_SHIBU_RE.sub(r"\1支部", s)
    # Drop 233 Wave 9 Shift-Left context-gated OCR repairs (real place names protected)
    s = re.sub(r"^E本保守党", "日本保守党", s)
    s = re.sub(r"^コ民主党", "自由民主党", s)
    s = re.sub(r"(?<=民主党)党本部$", "本部", s)
    s = re.sub(
        r"(選挙区|比例区|総合振興局|振興局|[市区町村郡])第([一二三四五六七八九十百0-9]+)(?:古邦|方部|寺部|古如(?:[\s\u3000]*[A-Za-z])?|支都)$",
        r"\1第\2支部",
        s,
    )
    s = re.sub(
        r"(選挙区|比例区)(?:古邦|方部|寺部|古如(?:[\s\u3000]*[A-Za-z])?|支都)$",
        r"\1支部",
        s,
    )
    s = re.sub(r"(選挙区|比例区|総合振興局|振興局|[市区町村郡])第部支一$", r"\1第一支部", s)
    s = re.sub(r"(選挙区|比例区|[都道府県])(?:支部連合八|支部連任云|支部連ト)$", r"\1支部連合会", s)
    s = re.sub(r"(地区)(?:千日人|禾目|八日壬)$", r"\1委員会", s)
    s = re.sub(r"(総支部連合会|支部連合会|総支部|支部|地区委員会|県委員会|都委員会|府委員会|道委員会)[へヘ]$", r"\1", s)
    # Drop 234 Wave 10 Shift-Left context-gated OCR repairs
    s = re.sub(r"^[EＥ]本共産党", "日本共産党", s)
    s = re.sub(r"^首由民主党", "自由民主党", s)
    s = re.sub(r"^自由主党(?=.+(?:支部|総支部|連合会|選挙区|比例区|本部))", "自由民主党", s)
    s = re.sub(r"(自由民主党|日本共産党|立憲民主党|国民民主党|公明党|参政党)頁京都", r"\1東京都", s)
    s = s.replace("北海道ポーツク総合振興局", "北海道オホーツク総合振興局")
    s = s.replace("大分国支部連合会", "大分県支部連合会")
    s = s.replace("衆『義院", "衆議院")
    s = re.sub(
        r"((?:自由民主党|立憲民主党|国民民主党|公明党|参政党).+?[都道府県])(?:支那|支郡|文部|支方及|務所|を部|市部)連合会$",
        r"\1支部連合会",
        s,
    )
    s = re.sub(
        r"自由民主[宅見][:：]?(?=(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県|支部|総支部|本部))",
        "自由民主党",
        s,
    )
    s = re.sub(
        r"^自由民[説境](?=(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県|支部|総支部|本部))",
        "自由民主党",
        s,
    )
    s = re.sub(r"^自由民衆党(?=(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県))", "自由民主党", s)
    s = re.sub(r"(日本酪農政治)運盟$", r"\1連盟", s)
    s = re.sub(
        r"(政治連盟|政治団体|連盟|支部連合会|総支部連合会|後援会連合会|後援会|総支部|支部|県支|都支|府支|道支)[\s\u3000]+[→VJ#]+$",
        r"\1",
        s,
    )
    s = re.sub(r"(後援会連合会)一$", r"\1", s)
    s = _OCR_TAIL_ASCII_GARBAGE_RE.sub(r"\1", s)
    if len(s) > 35:
        _rep_m = _OCR_REPEATED_FUSION_RE.search(s)
        if _rep_m:
            s = _rep_m.group(1).strip()
    if s == "小明堂":
        s = "公明党"
    return s


def _strip_complete_party_branch_trailing_garbage(text: str) -> str:
    """Drop trailing strikethrough garbage after a complete party branch name (preserving official sub-units)."""
    m = _OCR_COMPLETE_PARTY_BRANCH_TAIL_RE.match(text)
    if not m:
        return text
    return m.group(1).strip()


def _has_matching_close(rest: str, op: str, cl: str) -> bool:
    bal = 0
    for ch in reversed(rest):
        if ch == cl:
            bal += 1
        elif ch == op:
            bal = max(0, bal - 1)
    return bal > 0


def _has_matching_open(prefix: str, op: str, cl: str) -> bool:
    bal = 0
    for ch in prefix:
        if ch == op:
            bal += 1
        elif ch == cl:
            bal = max(0, bal - 1)
    return bal > 0


def strip_trailing_checkmark_no(text: Optional[str]) -> str:
    """Strip OCR-misread trailing checkmark 'ノ'/'ﾉ' without damaging genuine katakana names ending in ノ."""
    s = "" if text is None else str(text).strip()
    if len(s) <= 1:
        return s
    for _ in range(4):
        prev = s
        s = _TRAIL_SPACED_CHECKMARK_RE.sub("", s).strip()
        s = _TRAIL_CHECKMARK_NON_KATA_NO_RE.sub("", s).strip()
        s = _TRAIL_KATA_MULTI_NO_RE.sub("ノ", s).strip()
        s = _TRAIL_KATA_ORG_SUFFIX_NO_RE.sub(r"\1", s).strip()
        if s == prev:
            break
    return s


def strip_ocr_edge_symbols(text: Optional[str]) -> str:
    """Strip leading/trailing OCR border/bracket/symbol noise while preserving balanced pairs and English abbreviations."""
    s = "" if text is None else str(text).strip()
    if not s:
        return ""
    for _ in range(8):
        prev = s
        s = _LEAD_STRAY_SYMBOL_RE.sub("", s).strip()
        s = _TRAIL_STRAY_SYMBOL_RE.sub("", s).strip()
        s = strip_trailing_checkmark_no(s)
        s = _TRAIL_DOT_NON_ASCII_RE.sub("", s).strip()
        s = _ORG_TRAIL_LINE_NOISE_RE.sub(r"\1", s).strip()
        for op, cl in _BALANCED_BRACKET_PAIRS:
            if s.startswith(op) and not _has_matching_close(s[len(op) :], op, cl):
                s = s[len(op) :].strip()
            if s.endswith(cl) and not _has_matching_open(s[: -len(cl)], op, cl):
                s = s[: -len(cl)].strip()
        if s == prev:
            break
    return s


def _fix_kanji_adjacent_kana(text: str, kana_map: Dict[str, str]) -> str:
    """Repair isolated 1-char visual OCR confusion adjacent to kanji without corrupting katakana words."""
    chars = list(text)
    n = len(chars)
    out = list(chars)

    def _is_kanji(ch: str) -> bool:
        return "\u4e00" <= ch <= "\u9fff"

    def _is_kana(ch: str) -> bool:
        return ("\u30a1" <= ch <= "\u30f6") or ch == "\u30fc"

    for i, ch in enumerate(chars):
        left = chars[i - 1] if i > 0 else ""
        right = chars[i + 1] if i + 1 < n else ""

        # Katakana char mistaken inside kanji (e.g. ロ->口, カ->力, ニ->二, エ->工)
        if ch in kana_map and ch != "夕":
            adj_kanji = _is_kanji(left) or _is_kanji(right)
            adj_kana = _is_kana(left) or _is_kana(right)
            if adj_kanji and not adj_kana:
                out[i] = kana_map[ch]
        # Kanji '夕' mistaken inside katakana word (e.g. セン夕ー -> センター)
        elif ch == "夕" and "夕" in kana_map:
            adj_kana = _is_kana(left) or _is_kana(right)
            adj_kanji = _is_kanji(left) or _is_kanji(right)
            if adj_kana and not adj_kanji:
                out[i] = kana_map["夕"]

    return "".join(out)


def collapse_japanese_internal_spaces(text: Optional[str]) -> str:
    """Collapse whitespace between Japanese characters (including personal surname/given name) while preserving ASCII word spaces."""
    s = "" if text is None else str(text)
    if not s:
        return ""
    s = re.sub(r"[\s\u3000]+", " ", s).strip()
    for _ in range(8):
        nxt = _JP_INTERNAL_SPACE_RE.sub(r"\1\2", s)
        if nxt == s:
            break
        s = nxt
    return s.strip()


def strip_wave1_name_noise(text: Optional[str]) -> str:
    """Remove deterministic prefix/suffix OCR noise before space collapse and stutter deduplication."""
    s = "" if text is None else str(text).strip()
    if not s:
        return ""
    for _ in range(4):
        prev = s
        s = _LEADING_DITTO_PREFIX_RE.sub("", s).strip()
        s = _TRAIL_STANDALONE_ICHI_RE.sub("", s).strip()
        s = _LEAD_PARTY_INDEX_RE.sub("", s).strip()
        s = _TRAIL_FILE_SUFFIX_RE.sub("", s).strip()
        s = _TRAIL_KOFUKIN_RE.sub(r"\1", s).strip()
        s = _TRAIL_SHIBUCHO_RE.sub(r"\1", s).strip()
        s = _TRAIL_ATTACHED_AMOUNT_RE.sub("", s).strip()
        if s == prev:
            break
    return s


def collapse_stuttered_name(text: Optional[str]) -> str:
    """Collapse exact doubled names (X X / XX) and 3+ repeated OCR stutter prefixes containing JP text."""
    s = "" if text is None else str(text).strip()
    if not s:
        return ""
    # Exact spaced repeat: e.g. "株式会社ジートラスト 株式会社ジートラスト"
    parts = s.split(" ")
    if len(parts) >= 2 and len(parts) % 2 == 0:
        half = len(parts) // 2
        if parts[:half] == parts[half:] and len("".join(parts[:half])) >= 3:
            s = " ".join(parts[:half]).strip()

    # Exact concatenated repeat: e.g. "小西さくら小西さくら" (ignore single-char filler like "ああああ...")
    compact = re.sub(r"[\s\u3000]+", "", s)
    if (
        len(compact) >= 6
        and len(compact) % 2 == 0
        and len(set(compact)) >= 2
        and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", compact)
    ):
        mid = len(compact) // 2
        if compact[:mid] == compact[mid:]:
            s = compact[:mid]
            compact = s

    # 3+ repeated OCR stutter prefix (e.g. "国民民主党本部国民民主党本部 198国民民主党本部 198...")
    if len(compact) >= 12 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]{2}", compact):
        for k in range(min(24, len(compact) // 3), 3, -1):
            pref = compact[:k]
            if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]{2}", pref):
                continue
            # Ensure prefix is not itself trivially repetitive (e.g. "AAAA")
            if len(set(pref)) <= 1:
                continue
            if compact.count(pref) >= 3:
                return pref
    return s


def normalize_wave1_display_name(raw_text: Optional[str]) -> str:
    """Apply full Wave 1 deterministic normalization safely to an existing display/canonical name."""
    s = strip_ocr_edge_symbols(raw_text)
    s = strip_wave1_name_noise(s)
    s = collapse_japanese_internal_spaces(s)
    s = collapse_stuttered_name(s)
    s = strip_ocr_edge_symbols(s)
    return s


def clean_name(raw_text: Optional[str]) -> CleansedField:
    """Cleanse person or organization name, normalize corp forms, compute entity_key, and flag anomalies."""
    raw = "" if raw_text is None else str(raw_text)
    preprocessed = preprocess_common(raw)
    flags: List[str] = []

    if not preprocessed:
        return CleansedField(
            raw_text=raw,
            cleaned_text="",
            entity_key="",
            confidence_flags=["NAME_EMPTY"],
            extra={"is_organization": False, "is_political_org_hint": False},
        )

    misreads = load_dictionary("ocr_misreads.json")
    variants = load_dictionary("variant_kanji.json").get("variants", {})

    s = _PRE_CORP_EDGE_NOISE_RE.sub("", preprocessed).strip()

    # 1. Normalize malformed corporate designators before keyword check
    for item in misreads.get("corp_patterns", []):
        s = re.sub(item["pattern"], item["replacement"], s)

    # 2. Repair kanji-adjacent single-katakana visual misreads
    kana_map: Dict[str, str] = misreads.get("kanji_adjacent_kana", {})
    if kana_map:
        s = _fix_kanji_adjacent_kana(s, kana_map)

    # 3. Strip honorifics, attached ditto noise, OCR edge symbols, Wave 1 noise, trailing strike garbage, JP internal spaces, stutters, and party OCR misreads
    s = _HONORIFIC_TAIL_RE.sub("", s).strip()
    s = strip_attached_ditto_noise(s)
    s = strip_ocr_edge_symbols(s)
    s = strip_wave1_name_noise(s)
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        s = _OCR_ISHIN_PREFIX_RE.sub("日本維新の会", s)
        s = s.replace("日本博新の会", "日本維新の会")
        s = _strip_complete_party_branch_trailing_garbage(s)
    s = collapse_japanese_internal_spaces(s)
    s = collapse_stuttered_name(s)
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        s = repair_political_org_ocr_misreads(s, collapse_spaces=False)
    s = strip_ocr_edge_symbols(s)
    cleaned_text = s

    # 4. Detect corporate/organization entity
    compact = re.sub(r"[\s　]+", "", cleaned_text)
    corp_keywords: Tuple[str, ...] = tuple(misreads.get("corp_keywords", ()))
    is_political_org_hint = (
        compact.startswith(_POLITICAL_PARTY_PREFIXES)
        or any(kw in compact for kw in _POLITICAL_ORG_HINT_KEYWORDS)
    )
    is_org = (
        is_political_org_hint
        or any(kw in compact for kw in corp_keywords)
        or bool(_CORP_BRAND_PREFIX_RE.search(cleaned_text))
        or bool(_CORP_MIXED_SHOP_RE.search(cleaned_text))
    )

    # 5. Build unified entity_key (space-free + variant kanji unified)
    entity_key = compact.translate(str.maketrans(variants)) if variants else compact

    # 6. Anomaly flags
    if not entity_key:
        flags.append("NAME_EMPTY")
    else:
        if len(entity_key) == 1:
            flags.append("NAME_TOO_SHORT")
        max_len = 40 if is_org else 20
        if len(entity_key) >= max_len:
            flags.append("NAME_TOO_LONG")
        if not is_org and re.search(r"\d", cleaned_text):
            flags.append("NAME_CONTAINS_DIGIT")
        if _NAME_INVALID_SYMBOL_RE.search(cleaned_text) or (
            not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", cleaned_text)
            and len(_ASCII_WORDS_RE.findall(cleaned_text)) >= 3
        ):
            flags.append("NAME_INVALID_SYMBOL")

    return CleansedField(
        raw_text=raw,
        cleaned_text=cleaned_text,
        entity_key=entity_key,
        confidence_flags=flags,
        extra={"is_organization": is_org, "is_political_org_hint": is_political_org_hint},
    )
