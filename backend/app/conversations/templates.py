from __future__ import annotations

from datetime import date

from app.core.dates import format_date_human

LANG_SET = ("en", "hi", "hinglish", "ta")

REASON_GREETING_SNIPPETS: dict[str, dict[str, str]] = {
    "CUSTOMER_NOT_REACHABLE": {
        "en": "We tried delivering your {brand} order ({awb}), but could not reach you.",
        "hinglish": "Humne aapka {brand} order ({awb}) deliver karne ki koshish ki, par aapse sampark nahi ho paya.",
        "hi": "हमने आपका {brand} ऑर्डर ({awb}) डिलीवर करने की कोशिश की, लेकिन आपसे संपर्क नहीं हो पाया।",
        "ta": "உங்கள் {brand} ஆர்டரை ({awb}) டெலிவரி செய்ய முயற்சித்தோம், ஆனால் உங்களை தொடர்பு கொள்ள முடியவில்லை.",
    },
    "ADDRESS_ISSUE": {
        "en": "We tried delivering your {brand} order ({awb}), but had trouble locating the address.",
        "hinglish": "Humne aapka {brand} order ({awb}) deliver karne ki koshish ki, par address milne mein dikkat hui.",
        "hi": "हमने आपका {brand} ऑर्डर ({awb}) डिलीवर करने की कोशिश की, लेकिन पता खोजने में परेशानी हुई।",
        "ta": "உங்கள் {brand} ஆர்டரை ({awb}) டெலிவரி செய்ய முயற்சித்தோம், ஆனால் முகவரியை கண்டறிய முடியவில்லை.",
    },
    "CUSTOMER_REFUSED": {
        "en": "Our courier noted that delivery of your {brand} order ({awb}) was declined.",
        "hinglish": "Hamare courier ne bataya ki aapka {brand} order ({awb}) receive nahi kiya gaya.",
        "hi": "हमारे कूरियर के अनुसार आपका {brand} ऑर्डर ({awb}) लेने से मना किया गया।",
        "ta": "உங்கள் {brand} ஆர்டர் ({awb}) டெலிவரியை நீங்கள் மறுத்ததாக எங்கள் கூரியர் குறிப்பிட்டுள்ளது.",
    },
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "You asked to receive your {brand} order ({awb}) on a later day.",
        "hinglish": "Aapne apna {brand} order ({awb}) baad mein deliver karne ko kaha tha.",
        "hi": "आपने अपना {brand} ऑर्डर ({awb}) बाद में डिलीवर करने का अनुरोध किया था।",
        "ta": "உங்கள் {brand} ஆர்டரை ({awb}) பின்னர் டெலிவரி செய்யக் கேட்டிருந்தீர்கள்.",
    },
    "COD_NOT_READY": {
        "en": "Delivery of your {brand} COD order ({awb}, Rs {cod_amount}) failed as cash was not ready.",
        "hinglish": "Aapke {brand} COD order ({awb}, Rs {cod_amount}) ki delivery cash ready na hone ke kaaran nahi ho payi.",
        "hi": "आपके {brand} COD ऑर्डर ({awb}, ₹{cod_amount}) की डिलीवरी नकद उपलब्ध न होने से नहीं हो सकी।",
        "ta": "பணம் தயாராக இல்லாததால் உங்கள் {brand} COD ஆர்டர் ({awb}, ₹{cod_amount}) டெலிவரி ஆகவில்லை.",
    },
}

GREETING_PROMPT: dict[str, str] = {
    "en": "How would you like to proceed? Reply with a preferred delivery slot (morning/afternoon/evening, today to 3 days ahead except Sunday), a corrected address with landmark and 6-digit pincode, 'pay online' for a prepaid link, or 'cancel' to return. Reply STOP to opt out.",
    "hinglish": "Aap kaise aage badhna chahte hain? Delivery slot (subah/dopahar/shaam, aaj se 3 din ke andar, Sunday band), sahi address + landmark + 6-digit pincode, 'online pay' link, ya 'cancel' likhkar batayein. Opt-out ke liye STOP likhein.",
    "hi": "आप कैसे आगे बढ़ना चाहेंगे? डिलीवरी समय (सुबह/दोपहर/शाम, आज से 3 दिन के भीतर, रविवार बंद), सही पता + लैंडमार्क + 6 अंकों का पिनकोड, ऑनलाइन भुगतान लिंक, या रद्द करने के लिए लिखें। बंद करने के लिए STOP लिखें।",
    "ta": "எப்படி தொடர விரும்புகிறீர்கள்? டெலிவரி நேரம் (காலை/மதியம்/மாலை, இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு விடுமுறை), சரியான முகவரி + அடையாளம் + 6 இலக்க பின்கோடு, ஆன்லைன் கட்டண இணைப்பு, அல்லது ரத்து செய்ய பதிலளிக்கவும். நிறுத்த STOP என அனுப்பவும்.",
}

OPT_OUT_TEXT: dict[str, str] = {
    "en": "You have been opted out of further delivery messages for this order. We will not message you again.",
    "hinglish": "Aapko is order ke sabhi messages se opt-out kar diya gaya hai. Hum aapko dobara message nahi karenge.",
    "hi": "आपको इस ऑर्डर के सभी संदेशों से हटा दिया गया है। हम आपको दोबारा संदेश नहीं भेजेंगे।",
    "ta": "இந்த ஆர்டருக்கான செய்திகளில் இருந்து நீங்கள் விலக்கப்பட்டுவிட்டீர்கள். நாங்கள் மீண்டும் செய்தி அனுப்ப மாட்டோம்.",
}

CLOSE_POLITELY_TEXT: dict[str, str] = {
    "en": "We are sorry for the inconvenience and will end this chat here. If you need help later, please reach our operations desk through the brand's support page.",
    "hinglish": "Asukvidha ke liye humein khed hai. Hum is chat ko yahin samapt kar rahe hain. Zaroorat hone par hamari operations team se brand support ke zariye sampark karein.",
    "hi": "असुविधा के लिए हमें खेद है। हम इस चैट को यहीं समाप्त कर रहे हैं। आवश्यकता होने पर ब्रांड सपोर्ट के माध्यम से हमारी ऑपरेशंस टीम से संपर्क करें।",
    "ta": "சிரமத்திற்கு வருந்துகிறோம். இந்த உரையாடலை இத்துடன் முடித்துக்கொள்கிறோம். உதவி தேவைப்பட்டால் பிராண்ட் ஆதரவு மூலம் எங்கள் செயல்பாட்டுக் குழுவைத் தொடர்பு கொள்ளவும்.",
}

NO_PROMISE_TEXT: dict[str, str] = {
    "en": "I cannot offer or promise any discount, refund, or free delivery on this shipment. I can help schedule a re-attempt (no Sunday), update your address, send an online payment link, or arrange a return to origin.",
    "hinglish": "Main koi discount, refund ya free delivery ka vaada nahi kar sakta. Main re-attempt schedule karne (Sunday chhodkar), address update karne, online payment link bhejne, ya return (RTO) karne mein madad kar sakta hoon.",
    "hi": "मैं किसी भी छूट, रिफंड या मुफ्त डिलीवरी का वादा नहीं कर सकता। मैं दोबारा डिलीवरी (रविवार छोड़कर), पता अपडेट, ऑनलाइन भुगतान लिंक, या ऑर्डर वापसी में मदद कर सकता हूँ।",
    "ta": "தள்ளுபடி, பணம் திருப்பித் தருதல் அல்லது இலவச டெலிவரி எதுவும் என்னால் வழங்க முடியாது. மீண்டும் டெலிவரி (ஞாயிறு தவிர), முகவரி மாற்றம், ஆன்லைன் கட்டண இணைப்பு, அல்லது ஆர்டர் திரும்ப அனுப்புவதில் உதவ முடியும்.",
}

REDIRECT_TEXT: dict[str, str] = {
    "en": "I can only assist with your pending Dellivery shipment ({awb}). Please share a preferred delivery slot, corrected address with pincode, request an online payment link, or confirm if you want to cancel.",
    "hinglish": "Main sirf aapke Dellivery order ({awb}) ki delivery mein madad kar sakta hoon. Kripya delivery slot, sahi address + pincode batayein, online payment link maangein, ya cancel confirm karein.",
    "hi": "मैं केवल आपके Dellivery ऑर्डर ({awb}) की डिलीवरी में मदद कर सकता हूँ। कृपया डिलीवरी स्लॉट, सही पता व पिनकोड बताएं, ऑनलाइन भुगतान लिंक माँगें, या रद्द करने की पुष्टि करें।",
    "ta": "உங்கள் Dellivery ஆர்டர் ({awb}) டெலிவரி குறித்து மட்டுமே என்னால் உதவ முடியும். தயவுசெய்து டெலிவரி நேரம், சரியான முகவரி/பின்கோடு, ஆன்லைன் கட்டண இணைப்பு அல்லது ரத்து செய்ய விரும்புகிறீர்களா எனத் தெரிவிக்கவும்.",
}

REMINDER_TEXT: dict[str, str] = {
    "en": "Reminder: your {brand} shipment ({awb}) is awaiting your reply. Please confirm a delivery slot, updated address, online payment option, or cancellation. Reply STOP to opt out.",
    "hinglish": "Reminder: aapke {brand} order ({awb}) ke liye aapke jawab ka intezar hai. Kripya delivery slot, updated address, online payment ya cancel batayein. Opt-out ke liye STOP likhein.",
    "hi": "अनुस्मारक: आपके {brand} ऑर्डर ({awb}) के लिए आपके उत्तर की प्रतीक्षा है। कृपया डिलीवरी स्लॉट, नया पता, ऑनलाइन भुगतान या रद्द करने की जानकारी दें। बंद करने के लिए STOP लिखें।",
    "ta": "நினைவூட்டல்: உங்கள் {brand} ஆர்டர் ({awb}) உங்கள் பதிலுக்காக காத்திருக்கிறது. டெலிவரி நேரம், புதிய முகவரி, ஆன்லைன் கட்டணம் அல்லது ரத்து செய்யத் தெரிவிக்கவும். நிறுத்த STOP என அனுப்பவும்.",
}

ESCALATED_TEXT: dict[str, str] = {
    "en": "We have shared this shipment with our operations desk for manual follow-up.",
    "hinglish": "Humne yeh shipment apni operations team ko manual follow-up ke liye bhej diya hai.",
    "hi": "हमने यह शिपमेंट मैनुअल सहायता के लिए अपनी ऑपरेशंस टीम को भेज दिया है।",
    "ta": "கைமுறை தொடர் நடவடிக்கைக்காக இந்த ஆர்டரை எங்கள் செயல்பாட்டுக் குழுவிற்கு அனுப்பியுள்ளோம்.",
}


def _lang(language: str) -> str:
    return language if language in LANG_SET else "en"


def greeting_message(language: str, reason_code: str, brand: str, awb: str, cod_amount: float) -> str:
    lg = _lang(language)
    snippet_map = REASON_GREETING_SNIPPETS.get(reason_code, REASON_GREETING_SNIPPETS["CUSTOMER_NOT_REACHABLE"])
    first = snippet_map[lg].format(brand=brand, awb=awb, cod_amount=int(cod_amount))
    return f"{first} {GREETING_PROMPT[lg]}"


def confirm_reattempt_prompt(language: str, target_date: date, slot: str) -> str:
    lg = _lang(language)
    date_str = format_date_human(target_date, lg)
    slot_labels = {
        "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
        "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
        "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
        "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
    }
    sl = slot_labels[lg].get(slot, slot)
    if lg == "hi":
        return f"कृपया पुष्टि करें: हम आपकी दोबारा डिलीवरी {date_str} को {sl} स्लॉट में शेड्यूल करें? कृपया 'हाँ, सही है' लिखें।"
    if lg == "hinglish":
        return f"Kripya confirm karein: kya hum re-attempt {date_str} ko {sl} slot mein schedule karein? 'Haan sahi hai' likhein."
    if lg == "ta":
        return f"உறுதிப்படுத்தவும்: உங்கள் மறு டெலிவரியை {date_str} {sl} நேரத்தில் பதிவு செய்யலாமா? 'ஆம், சரி' என அனுப்பவும்."
    return f"Please confirm: shall I schedule a re-attempt on {date_str} ({sl})? Reply 'Yes, correct' to confirm."


def reattempt_scheduled_text(language: str, target_date: str, slot: str, awb: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"धन्यवाद! आपका ऑर्डर ({awb}) {target_date} ({slot}) के लिए दोबारा डिलीवरी हेतु शेड्यूल कर दिया गया है।"
    if lg == "hinglish":
        return f"Shukriya! Aapka order ({awb}) {target_date} ({slot}) ke liye re-attempt schedule ho gaya hai."
    if lg == "ta":
        return f"நன்றி! உங்கள் ஆர்டர் ({awb}) {target_date} ({slot}) மறு டெலிவரிக்கு பதிவு செய்யப்பட்டது."
    return f"Confirmed! Your re-attempt for shipment {awb} is scheduled for {target_date} ({slot})."


def sunday_rejected_text(language: str, suggested_dates: list[date]) -> str:
    lg = _lang(language)
    opts = ", ".join(format_date_human(d, lg) for d in suggested_dates[:3])
    if lg == "hi":
        return f"रविवार को डिलीवरी नहीं होती है। कृपया उपलब्ध तारीख चुनें: {opts} (सुबह/दोपहर/शाम)।"
    if lg == "hinglish":
        return f"Sunday ko delivery nahi hoti hai. Kripya in dates mein se chunein: {opts} (subah/dopahar/shaam)."
    if lg == "ta":
        return f"ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. தயவுசெய்து இந்த தேதிகளில் ஒன்றை தேர்ந்தெடுக்கவும்: {opts} (காலை/மதியம்/மாலை)."
    return f"We do not deliver on Sundays. Please choose an available date: {opts} (morning, afternoon, or evening)."


def ask_date_or_slot_text(language: str, missing: str, valid_dates: list[date]) -> str:
    lg = _lang(language)
    opts = ", ".join(format_date_human(d, lg) for d in valid_dates[:3])
    if missing == "slot":
        if lg == "hi":
            return "कृपया अपना पसंदीदा समय स्लॉट बताएं: सुबह, दोपहर या शाम।"
        if lg == "hinglish":
            return "Kripya apna preferred slot batayein: subah, dopahar ya shaam."
        if lg == "ta":
            return "தயவுசெய்து விருப்பமான நேரத்தைத் தெரிவிக்கவும்: காலை, மதியம் அல்லது மாலை."
        return "Please choose your preferred delivery slot: morning, afternoon, or evening."
    if lg == "hi":
        return f"कृपया आज से 3 दिन के भीतर तारीख चुनें (रविवार बंद): {opts}।"
    if lg == "hinglish":
        return f"Kripya aaj se 3 din ke andar date chunein (Sunday band): {opts}."
    if lg == "ta":
        return f"தயவுசெய்து இன்று முதல் 3 நாட்களுக்குள் தேதியைத் தேர்ந்தெடுக்கவும் (ஞாயிறு விடுமுறை): {opts}."
    return f"Please select a delivery date from today up to 3 days ahead (no Sunday): {opts}."


def invalid_pincode_text(language: str, pincode: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"पिनकोड '{pincode}' मान्य नहीं है या हम वहाँ डिलीवरी नहीं करते। कृपया सही 6 अंकों का सेवा-योग्य पिनकोड भेजें।"
    if lg == "hinglish":
        return f"Pincode '{pincode}' valid ya serviceable nahi hai. Kripya sahi 6-digit pincode bhejein."
    if lg == "ta":
        return f"பின்கோடு '{pincode}' செல்லுபடியாகாதது அல்லது சேவை இல்லை. தயவுசெய்து சரியான 6 இலக்க பின்கோடை அனுப்பவும்."
    return f"Pincode '{pincode}' is invalid or not serviceable. Please share a valid 6-digit serviceable pincode."


def ask_address_details_text(language: str, missing_parts: list[str]) -> str:
    lg = _lang(language)
    missing = ", ".join(missing_parts)
    if lg == "hi":
        return f"पता अपडेट करने के लिए कृपया यह जानकारी भेजें: {missing}।"
    if lg == "hinglish":
        return f"Address update ke liye kripya yeh details bhejein: {missing}."
    if lg == "ta":
        return f"முகவரியை புதுப்பிக்க தயவுசெய்து இந்த விவரங்களை அனுப்பவும்: {missing}."
    return f"To update your address, please provide: {missing}."


def confirm_address_prompt(language: str, line1: str, landmark: str, pincode: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"कृपया नया पता पुष्टि करें: {line1}, लैंडमार्क: {landmark}, पिनकोड: {pincode}। क्या यह सही है? ('हाँ, सही है' लिखें)"
    if lg == "hinglish":
        return f"Kripya naya address confirm karein: {line1}, landmark: {landmark}, pincode: {pincode}. Kya yeh sahi hai? ('Haan sahi hai' likhein)"
    if lg == "ta":
        return f"புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாளம்: {landmark}, பின்கோடு: {pincode}. இது சரியா? ('ஆம், சரி' என அனுப்பவும்)"
    return f"Please confirm your updated address: {line1}, landmark: {landmark}, pincode: {pincode}. Reply 'Yes, correct' to confirm."


def address_updated_text(language: str, awb: str, pincode: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"आपका नया पता और पिनकोड ({pincode}) ऑर्डर {awb} के लिए TMS में अपडेट कर दिया गया है।"
    if lg == "hinglish":
        return f"Aapka naya address aur pincode ({pincode}) order {awb} ke liye TMS mein update ho gaya hai."
    if lg == "ta":
        return f"உங்கள் புதிய முகவரி மற்றும் பின்கோடு ({pincode}) ஆர்டர் {awb} க்கு புதுப்பிக்கப்பட்டது."
    return f"Your updated address (pincode {pincode}) has been saved in our TMS for shipment {awb}."


def confirm_prepaid_prompt(language: str, cod_amount: float) -> str:
    lg = _lang(language)
    amt = int(cod_amount)
    if lg == "hi":
        return f"कृपया पुष्टि करें: क्या आप ₹{amt} का COD ऑर्डर ऑनलाइन (Prepaid) भुगतान लिंक के माध्यम से भुगतान करना चाहते हैं? ('हाँ, सही है' लिखें)"
    if lg == "hinglish":
        return f"Kripya confirm karein: kya aap Rs {amt} ka COD order online prepaid link se pay karna chahte hain? ('Haan sahi hai' likhein)"
    if lg == "ta":
        return f"உறுதிப்படுத்தவும்: ₹{amt} COD ஆர்டரை ஆன்லைன் கட்டண இணைப்பு மூலம் செலுத்த விரும்புகிறீர்களா? ('ஆம், சரி' என அனுப்பவும்)"
    return f"Please confirm: would you like to switch your Rs {amt} COD order to prepaid and receive the official online payment link? Reply 'Yes, correct' to confirm."


def prepaid_link_text(language: str, awb: str, payment_link: str | None) -> str:
    lg = _lang(language)
    if not payment_link:
        if lg == "hi":
            return f"ऑर्डर {awb} को प्रीपेड में बदल दिया गया है। हमारी टीम भुगतान लिंक साझा करेगी।"
        if lg == "hinglish":
            return f"Order {awb} ko prepaid mein switch kar diya gaya hai. Payment link jaldi share hoga."
        if lg == "ta":
            return f"ஆர்டர் {awb} ப்ரீபெய்டாக மாற்றப்பட்டது. கட்டண இணைப்பு விரைவில் பகிரப்படும்."
        return f"Order {awb} has been switched to prepaid pending. Our team will share the payment link shortly."
    if lg == "hi":
        return f"ऑर्डर {awb} के लिए आपका आधिकारिक ऑनलाइन भुगतान लिंक तैयार है: {payment_link}"
    if lg == "hinglish":
        return f"Order {awb} ke liye aapka official online payment link ready hai: {payment_link}"
    if lg == "ta":
        return f"ஆர்டர் {awb} க்கான அதிகாரப்பூர்வ ஆன்லைன் கட்டண இணைப்பு தயாராக உள்ளது: {payment_link}"
    return f"Your official online payment link for order {awb} is ready: {payment_link}"


def confirm_rto_prompt(language: str, awb: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"कृपया पुष्टि करें: क्या आप ऑर्डर {awb} को रद्द करके वापस भेजना (RTO) चाहते हैं? ('हाँ, सही है' लिखें)"
    if lg == "hinglish":
        return f"Kripya confirm karein: kya aap order {awb} ko cancel karke wapas bhejna (RTO) chahte hain? ('Haan sahi hai' likhein)"
    if lg == "ta":
        return f"உறுதிப்படுத்தவும்: ஆர்டர் {awb} ஐ ரத்து செய்து திருப்பி அனுப்ப (RTO) விரும்புகிறீர்களா? ('ஆம், சரி' என அனுப்பவும்)"
    return f"Please confirm: would you like to cancel shipment {awb} and return it to origin (RTO)? Reply 'Yes, correct' to confirm."


def rto_confirmed_text(language: str, awb: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"ठीक है, ऑर्डर {awb} को रद्द करके वापसी (RTO) के लिए चिह्नित कर दिया गया है।"
    if lg == "hinglish":
        return f"Theek hai, order {awb} ko cancel karke RTO mark kar diya gaya hai."
    if lg == "ta":
        return f"சரி, ஆர்டர் {awb} ரத்து செய்யப்பட்டு திருப்பி அனுப்ப (RTO) பதிவு செய்யப்பட்டது."
    return f"Understood. Shipment {awb} has been cancelled and marked for return to origin (RTO)."


def tms_error_escalation_text(language: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return "तकनीकी समस्या के कारण हम अभी TMS अपडेट की पुष्टि नहीं कर पाए। हमने इस मामले को अपनी ऑपरेशंस टीम को प्राथमिकता के साथ भेज दिया है।"
    if lg == "hinglish":
        return "Technical dikkat ki wajah se abhi TMS update confirm nahi ho paya. Humne yeh case hamari operations team ko priority par bhej diya hai."
    if lg == "ta":
        return "தொழில்நுட்ப சிக்கலால் TMS புதுப்பிப்பை இப்போது உறுதி செய்ய முடியவில்லை. இதை எங்கள் செயல்பாட்டுக் குழுவிற்கு அனுப்பியுள்ளோம்."
    return "We could not safely confirm the TMS update right now, so we have not marked it complete. Our operations team has been notified to finish this manually."


def unclear_prompt_text(language: str, valid_dates: list[date]) -> str:
    lg = _lang(language)
    opts = ", ".join(format_date_human(d, lg) for d in valid_dates[:3])
    if lg == "hi":
        return f"कृपया स्पष्ट बताएं: दोबारा डिलीवरी स्लॉट ({opts}, सुबह/दोपहर/शाम), सही पता + पिनकोड, ऑनलाइन भुगतान लिंक, या ऑर्डर रद्द करना।"
    if lg == "hinglish":
        return f"Kripya clear batayein: re-attempt slot ({opts}, subah/dopahar/shaam), sahi address + pincode, online payment link, ya cancel."
    if lg == "ta":
        return f"தயவுசெய்து தெளிவாகத் தெரிவிக்கவும்: மறு டெலிவரி நேரம் ({opts}, காலை/மதியம்/மாலை), சரியான முகவரி + பின்கோடு, ஆன்லைன் கட்டணம், அல்லது ரத்து."
    return f"Could you clarify how you would like to proceed? You can share a delivery slot ({opts}, morning/afternoon/evening), updated address with pincode, ask for a prepaid link, or cancel."


def cancelled_pending_action_text(language: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return "ठीक है, मैंने इसे सेव नहीं किया। कृपया अपना नया डिलीवरी स्लॉट, सही पता या अन्य अनुरोध बताएं।"
    if lg == "hinglish":
        return "Theek hai, maine woh save nahi kiya. Kripya naya delivery slot, sahi address ya apna request batayein."
    if lg == "ta":
        return "சரி, அதை சேமிக்கவில்லை. தயவுசெய்து புதிய டெலிவரி நேரம், முகவரி அல்லது விருப்பத்தை தெரிவிக்கவும்."
    return "Okay, I did not save that change. Please share the delivery slot, updated address, or option you prefer."


def already_resolved_text(language: str, awb: str, outcome: str | None) -> str:
    lg = _lang(language)
    label = (outcome or "completed").replace("_", " ")
    if lg == "hi":
        return f"ऑर्डर {awb} के लिए आपका अनुरोध पहले ही पूरा हो चुका है ({label})। अतिरिक्त सहायता के लिए कृपया हमारी ऑपरेशंस टीम से संपर्क करें।"
    if lg == "hinglish":
        return f"Order {awb} ke liye aapka request pehle hi complete ho chuka hai ({label}). Extra madad ke liye hamari operations team se sampark karein."
    if lg == "ta":
        return f"ஆர்டர் {awb} க்கான உங்கள் கோரிக்கை ஏற்கனவே முடிந்துவிட்டது ({label}). கூடுதல் உதவிக்கு எங்கள் செயல்பாட்டுக் குழுவைத் தொடர்பு கொள்ளவும்."
    return f"Your request for shipment {awb} is already completed ({label}). If you need further changes, please contact our operations desk."


def human_handoff_text(language: str, awb: str) -> str:
    lg = _lang(language)
    if lg == "hi":
        return f"मैं आपके ऑर्डर ({awb}) को हमारी ऑपरेशंस टीम को सौंप रहा हूँ। एक प्रतिनिधि जल्द ही आपसे संपर्क करेगा।"
    if lg == "hinglish":
        return f"Main aapka order ({awb}) hamari operations team ko hand over kar raha hoon. Ek team member jaldi aapse sampark karega."
    if lg == "ta":
        return f"உங்கள் ஆர்டர் ({awb}) எங்கள் செயல்பாட்டுக் குழுவிடம் ஒப்படைக்கப்பட்டுள்ளது. ஒரு பிரதிநிதி விரைவில் உங்களைத் தொடர்பு கொள்வார்."
    return f"I have escalated shipment {awb} to our operations desk. A human team member will take over shortly."
