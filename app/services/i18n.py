"""
Multi-language message templates for outgoing SMS/WhatsApp replies.

Supported languages, chosen to match the pitch deck's pilot state (Tamil
Nadu) plus national reach:
  en -> English (default/fallback)
  ta -> Tamil
  hi -> Hindi

A consumer sets their language once during registration:
    REG <AREA_TYPE> <AREA_CODE> [LANGUAGE_CODE]
    e.g. REG URBAN CBE-URB-02 TA

If no language code is given, or an unrecognized one is given, it
defaults to English rather than rejecting the registration — a wrong
language code shouldn't block someone from reporting an outage.

Adding a new language later means adding one new dict entry to
TRANSLATIONS below — nothing else in the codebase needs to change.
"""

SUPPORTED_LANGUAGES = ["en", "ta", "hi"]
DEFAULT_LANGUAGE = "en"

TRANSLATIONS = {
    "registered": {
        "en": "VoltClaim: registered! Text OUT when your power goes out, and BACK once it's restored.",
        "ta": "VoltClaim: பதிவு செய்யப்பட்டது! மின்சாரம் துண்டிக்கப்பட்டால் OUT என்றும், மீண்டும் வந்தவுடன் BACK என்றும் அனுப்பவும்.",
        "hi": "VoltClaim: पंजीकरण हो गया! बिजली जाने पर OUT लिखें, और वापस आने पर BACK लिखें।",
    },
    "invalid_area_type": {
        "en": "VoltClaim: '{area}' isn't a valid area type. Use one of: CORPORATION, URBAN, MUNICIPALITY, RURAL. Example: REG URBAN CBE-URB-02",
        "ta": "VoltClaim: '{area}' சரியான பகுதி வகை இல்லை. CORPORATION, URBAN, MUNICIPALITY, RURAL என்பதில் ஒன்றைப் பயன்படுத்தவும். எடுத்துக்காட்டு: REG URBAN CBE-URB-02",
        "hi": "VoltClaim: '{area}' मान्य क्षेत्र प्रकार नहीं है। इनमें से एक इस्तेमाल करें: CORPORATION, URBAN, MUNICIPALITY, RURAL। उदाहरण: REG URBAN CBE-URB-02",
    },
    "please_register_first": {
        "en": "VoltClaim: please register first — text REG <AREA> <CODE>, e.g. REG URBAN CBE-URB-02.",
        "ta": "VoltClaim: முதலில் பதிவு செய்யவும் — REG <பகுதி> <குறியீடு> என அனுப்பவும், எடுத்துக்காட்டு: REG URBAN CBE-URB-02.",
        "hi": "VoltClaim: कृपया पहले पंजीकरण करें — REG <क्षेत्र> <कोड> लिखें, उदाहरण: REG URBAN CBE-URB-02।",
    },
    "already_open": {
        "en": "VoltClaim: you already have an open outage report. Text BACK once power returns.",
        "ta": "VoltClaim: உங்களிடம் ஏற்கனவே ஒரு திறந்த மின்தடை புகார் உள்ளது. மின்சாரம் வந்தவுடன் BACK என அனுப்பவும்.",
        "hi": "VoltClaim: आपकी पहले से एक खुली बिजली कटौती रिपोर्ट है। बिजली आने पर BACK लिखें।",
    },
    "outage_logged": {
        "en": "VoltClaim: outage logged{confirmed_note}. Text BACK once power is restored.",
        "ta": "VoltClaim: மின்தடை பதிவு செய்யப்பட்டது{confirmed_note}. மின்சாரம் மீண்டும் வந்தவுடன் BACK என அனுப்பவும்.",
        "hi": "VoltClaim: कटौती दर्ज हो गई{confirmed_note}। बिजली वापस आने पर BACK लिखें।",
    },
    "outage_logged_confirmed_note": {
        "en": " (confirmed by grid data)",
        "ta": " (மின் தரவால் உறுதி செய்யப்பட்டது)",
        "hi": " (ग्रिड डेटा से पुष्टि की गई)",
    },
    "no_open_report": {
        "en": "VoltClaim: no open outage report found for this number. Text OUT to report one.",
        "ta": "VoltClaim: இந்த எண்ணுக்கு திறந்த மின்தடை புகார் இல்லை. புகார் அளிக்க OUT என அனுப்பவும்.",
        "hi": "VoltClaim: इस नंबर के लिए कोई खुली रिपोर्ट नहीं मिली। रिपोर्ट करने हेतु OUT लिखें।",
    },
    "closed_needs_review": {
        "en": "VoltClaim: outage closed, {hours:.1f} hrs. Fault type wasn't confirmed, so we're reviewing your claim manually.",
        "ta": "VoltClaim: மின்தடை முடிந்தது, {hours:.1f} மணி நேரம். கோளாறு வகை உறுதிசெய்யப்படவில்லை, கைமுறையாக ஆய்வு செய்கிறோம்.",
        "hi": "VoltClaim: कटौती समाप्त, {hours:.1f} घंटे। दोष का प्रकार स्पष्ट नहीं है, हम मैन्युअल समीक्षा कर रहे हैं।",
    },
    "closed_with_compensation": {
        "en": "VoltClaim: power restored after {hours:.1f} hrs. You are owed Rs.{amount}.",
        "ta": "VoltClaim: {hours:.1f} மணி நேரம் கழித்து மின்சாரம் மீட்கப்பட்டது. உங்களுக்கு Rs.{amount} வழங்கப்பட வேண்டும்.",
        "hi": "VoltClaim: {hours:.1f} घंटे बाद बिजली बहाल हुई। आपको Rs.{amount} मिलना है।",
    },
    "closed_and_filed": {
        "en": "VoltClaim: power restored after {hours:.1f} hrs. Claim auto-filed! Ref {ref}. You are owed Rs.{amount}.",
        "ta": "VoltClaim: {hours:.1f} மணி நேரம் கழித்து மின்சாரம் மீட்கப்பட்டது. புகார் தானாகவே பதிவு செய்யப்பட்டது! Ref {ref}. Rs.{amount} வழங்கப்பட வேண்டும்.",
        "hi": "VoltClaim: {hours:.1f} घंटे बाद बिजली बहाल हुई। दावा अपने आप दर्ज हो गया! संदर्भ {ref}। आपको Rs.{amount} मिलना है।",
    },
    "closed_pending_review": {
        "en": "VoltClaim: power restored after {hours:.1f} hrs. You may be owed Rs.{amount} — verifying before filing, we'll confirm soon.",
        "ta": "VoltClaim: {hours:.1f} மணி நேரம் கழித்து மின்சாரம் மீட்கப்பட்டது. Rs.{amount} வழங்கப்படலாம் — பதிவு செய்யும் முன் சரிபார்க்கிறோம், விரைவில் தெரிவிப்போம்.",
        "hi": "VoltClaim: {hours:.1f} घंटे बाद बिजली बहाल हुई। आपको Rs.{amount} मिल सकता है — दाखिल करने से पहले पुष्टि कर रहे हैं, जल्द बताएंगे।",
    },
    "closed_no_compensation": {
        "en": "VoltClaim: power restored after {hours:.1f} hrs. Your DISCOM met the promised restoration time, so no compensation is owed this time.",
        "ta": "VoltClaim: {hours:.1f} மணி நேரம் கழித்து மின்சாரம் மீட்கப்பட்டது. உங்கள் மின் நிறுவனம் உறுதியளித்த நேரத்திற்குள் சரிசெய்தது, எனவே இந்த முறை இழப்பீடு இல்லை.",
        "hi": "VoltClaim: {hours:.1f} घंटे बाद बिजली बहाल हुई। आपके डिस्कॉम ने तय समय में बहाल किया, इसलिए इस बार कोई मुआवज़ा नहीं है।",
    },
    "help": {
        "en": "VoltClaim: text REG <AREA> <CODE> to register, OUT to report an outage, or BACK once power returns.",
        "ta": "VoltClaim: பதிவு செய்ய REG <பகுதி> <குறியீடு>, மின்தடை புகார் அளிக்க OUT, மின்சாரம் வந்தவுடன் BACK என அனுப்பவும்.",
        "hi": "VoltClaim: पंजीकरण हेतु REG <क्षेत्र> <कोड>, कटौती हेतु OUT, बिजली वापस आने पर BACK लिखें।",
    },
    "cooldown_active": {
        "en": "VoltClaim: please wait about {minutes:.0f} more minute(s) before reporting a new outage — this protects against accidental duplicate or repeated reports.",
        "ta": "VoltClaim: புதிய மின்தடை புகார் அளிக்க முன் தயவுசெய்து இன்னும் {minutes:.0f} நிமிடங்கள் காத்திருக்கவும்.",
        "hi": "VoltClaim: नई कटौती दर्ज करने से पहले कृपया लगभग {minutes:.0f} मिनट और प्रतीक्षा करें।",
    },
    "closed_maintenance_excluded": {
        "en": "VoltClaim: power restored after {hours:.1f} hrs. This falls within an announced maintenance window, so it isn't eligible for compensation under the regulations.",
        "ta": "VoltClaim: {hours:.1f} மணி நேரம் கழித்து மின்சாரம் மீட்கப்பட்டது. இது அறிவிக்கப்பட்ட பராமரிப்பு காலத்தில் வருவதால், விதிமுறைகளின் கீழ் இழப்பீடு இல்லை.",
        "hi": "VoltClaim: {hours:.1f} घंटे बाद बिजली बहाल हुई। यह घोषित रखरखाव अवधि में आता है, इसलिए नियमों के तहत मुआवज़े के योग्य नहीं है।",
    },
    "duplicate_connection": {
        "en": "VoltClaim: an outage report is already open for this household's connection (reported by another number). No need to report again — text BACK once power is restored.",
        "ta": "VoltClaim: இந்த இணைப்புக்கு ஏற்கனவே ஒரு மின்தடை புகார் திறந்துள்ளது (வேறொரு எண்ணால் அளிக்கப்பட்டது). மீண்டும் புகார் தேவையில்லை — மின்சாரம் வந்தவுடன் BACK என அனுப்பவும்.",
        "hi": "VoltClaim: इस घर के कनेक्शन के लिए पहले से एक रिपोर्ट खुली है (किसी अन्य नंबर से)। दोबारा रिपोर्ट करने की जरूरत नहीं — बिजली आने पर BACK लिखें।",
    },
    "connection_linked": {
        "en": "VoltClaim: connection linked! Other phones linked to the same connection won't create duplicate reports, and won't count as independent confirmation of each other.",
        "ta": "VoltClaim: இணைப்பு இணைக்கப்பட்டது! இதே இணைப்புடன் இணைக்கப்பட்ட மற்ற தொலைபேசிகள் நகல் புகார்களை உருவாக்காது.",
        "hi": "VoltClaim: कनेक्शन जुड़ गया! इसी कनेक्शन से जुड़े अन्य फोन डुप्लिकेट रिपोर्ट नहीं बनाएंगे।",
    },
    "connection_link_usage": {
        "en": "VoltClaim: to link this phone to your household's connection, text CONN <your connection/account number>, e.g. CONN 1234567890.",
        "ta": "VoltClaim: இந்த தொலைபேசியை உங்கள் இணைப்புடன் இணைக்க, CONN <இணைப்பு எண்> என அனுப்பவும்.",
        "hi": "VoltClaim: इस फोन को अपने कनेक्शन से जोड़ने के लिए, CONN <कनेक्शन नंबर> लिखें।",
    },
    "opted_out": {
        "en": "VoltClaim: you've been unsubscribed. You won't receive further messages, and OUT/BACK reports from this number will be ignored. Text START to resume anytime.",
        "ta": "VoltClaim: நீங்கள் விலகிவிட்டீர்கள். மேலும் செய்திகள் வராது. மீண்டும் தொடங்க START என அனுப்பவும்.",
        "hi": "VoltClaim: आपने सदस्यता समाप्त कर दी है। दोबारा शुरू करने के लिए START लिखें।",
    },
    "opted_out_blocked": {
        "en": "VoltClaim: this number is unsubscribed. Text START to resume before reporting an outage.",
        "ta": "VoltClaim: இந்த எண் விலகியுள்ளது. புகார் அளிக்க முன் START என அனுப்பவும்.",
        "hi": "VoltClaim: यह नंबर सदस्यता से बाहर है। रिपोर्ट करने से पहले START लिखें।",
    },
    "opted_back_in": {
        "en": "VoltClaim: welcome back! Your number is active again. Text REG to (re-)register your area if needed.",
        "ta": "VoltClaim: மீண்டும் வரவேற்கிறோம்! உங்கள் எண் மீண்டும் செயலில் உள்ளது.",
        "hi": "VoltClaim: वापसी पर स्वागत है! आपका नंबर फिर से सक्रिय है।",
    },
    "area_outage_notice": {
        "en": "VoltClaim: an outage has been confirmed in your area ({area_code}). If your power is also out, you don't need to do anything extra — this is just a heads-up in case you're away from home.",
        "ta": "VoltClaim: உங்கள் பகுதியில் ({area_code}) மின்தடை உறுதிசெய்யப்பட்டுள்ளது. நீங்கள் வீட்டில் இல்லாவிட்டால் இது ஒரு அறிவிப்பு மட்டுமே.",
        "hi": "VoltClaim: आपके क्षेत्र ({area_code}) में कटौती की पुष्टि हुई है। यह सिर्फ एक सूचना है, अगर आप घर पर नहीं हैं।",
    },
    "status_report": {
        "en": "VoltClaim status: {status_line}",
        "ta": "VoltClaim நிலை: {status_line}",
        "hi": "VoltClaim स्थिति: {status_line}",
    },
    "status_no_reports": {
        "en": "VoltClaim: no reports found for this number yet. Text OUT to report an outage.",
        "ta": "VoltClaim: இந்த எண்ணுக்கு புகார்கள் இல்லை. OUT என அனுப்பி புகார் அளிக்கவும்.",
        "hi": "VoltClaim: इस नंबर के लिए कोई रिपोर्ट नहीं मिली। OUT लिखें।",
    },
    "cancelled": {
        "en": "VoltClaim: your open outage report has been cancelled. Text OUT if this was a mistake and power is actually still out.",
        "ta": "VoltClaim: உங்கள் திறந்த மின்தடை புகார் ரத்து செய்யப்பட்டது.",
        "hi": "VoltClaim: आपकी खुली कटौती रिपोर्ट रद्द कर दी गई है।",
    },
    "cancel_none_open": {
        "en": "VoltClaim: no open report to cancel.",
        "ta": "VoltClaim: ரத்து செய்ய திறந்த புகார் இல்லை.",
        "hi": "VoltClaim: रद्द करने के लिए कोई खुली रिपोर्ट नहीं है।",
    },
    "retroactive_capped_note": {
        "en": " (backdated to our {hours:.0f}-hour maximum, not the full time requested)",
        "ta": " ({hours:.0f} மணி நேரம் வரை மட்டுமே பின்தேதியிடப்பட்டது)",
        "hi": " ({hours:.0f} घंटे तक ही पीछे की तारीख दी गई)",
    },
}


def t(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs) -> str:
    """
    Looks up a message template by key and language, falling back to
    English if the language or key isn't found, and formats in any
    provided values (e.g. t("outage_logged", "ta", confirmed_note="")).
    """
    lang = lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
    templates = TRANSLATIONS.get(key, {})
    template = templates.get(lang) or templates.get(DEFAULT_LANGUAGE, "")
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        # A missing format variable shouldn't crash a webhook response —
        # fall back to the unformatted template rather than 500ing.
        return template
