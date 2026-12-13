"""What the karigar reads (and, later, hears). Every number comes from a ledger row and is written in digits.

The Hindi is plain everyday Hindi and the Kannada plain everyday Kannada, neither checked with anyone in the trade yet.
"""
from datetime import date

from .ledger import g, pct, rupees

_T = {
    "en": dict(
        issue="{jeweller} gave you gold for order #{job}, {title}.",
        receipt="{jeweller} received finished work for order #{job}, {title}.",
        scrap="{jeweller} received scrap or unused gold for order #{job}, {title}.",
        weight="Weight {gross} g · touch {touch} ({method}) · fine gold {fine} g",
        stones="Stones {stone} g",
        pieces="{pieces} pieces",
        terms="Terms: wastage {wastage}% of {basis} fine gold · labour {labour} · due {due}",
        ask="Is this correct?",
        basis=dict(issued="issued", finished="finished"),
        labour=dict(per_gram="₹{rate} per gram", per_piece="₹{rate} per piece", fixed="₹{rate} for the job"),
        method=dict(declared="declared, not tested", touchstone="touchstone", karat_meter="karat meter",
                    xrf="XRF machine", hallmark="hallmarking centre", refiner="refiner's report"),
        settle_head="Account for order #{job}, {title}:",
        settle_gold="Fine gold given {issued} g · back as finished work {finished} g · back as scrap {scrap} g",
        settle_loss="Agreed wastage {allowance} g · actual loss {loss} g",
        earned="You lost {mg} g less than the agreed wastage. {jeweller} owes you this gold.",
        shortfall="The loss is {mg} g more than the agreed wastage. You owe this gold.",
        even="The loss matches the agreed wastage. No gold is owed.",
        labour_line="Labour ₹{labour}",
        bhav="The gold owed is turned into cash at ₹{bhav} per gram.",
        carry="The gold owed stays in your account as gold.",
        pay_you="{jeweller} pays you ₹{net}.",
        you_pay="You pay {jeweller} ₹{net}.",
        no_cash="No cash is due.",
        settle_ask="Do you accept this account?",
        paid_you="{jeweller} says ₹{amount} was paid to you by {mode}{ref} for order #{job}. Did you receive it?",
        you_paid="{jeweller} says ₹{amount} was received from you by {mode}{ref} for order #{job}. Is this correct?",
        mode=dict(upi="UPI", cash="cash"),
        ref=" (reference {ref})",
        gold_from_you="{jeweller} says {gold} g fine gold was received from you for order #{job}, against the gold owed. "
                      "Is this correct?",
        gold_to_you="{jeweller} says {gold} g fine gold was given to you for order #{job}, against the gold owed. "
                    "Did you receive it?",
        confirm="Correct",
        dispute="Wrong",
        voided="Cancelled by the jeweller: {reason}",
        hold="{jeweller}: you hold {gold} g fine gold",
        owed_gold="{jeweller} owes you {gold} g fine gold",
        due_you="₹{due} is due to you",
        you_owe="you owe ₹{due}",
        recorded=dict(confirm="Noted: correct. Thank you.",
                      dispute="Noted: you say this is wrong. {jeweller} will see it."),
        ask_reason="Noted: you say this is wrong. What is wrong? Send a voice note or a message, and {jeweller} will see it.",
        reason_saved="Thank you. {jeweller} will see your message.",
        not_open="There is nothing to answer here now. It may have been cancelled or already answered.",
        due_when={0: "today", 1: "tomorrow"},
        reminder_due="Reminder: order #{job}, {title} is due {when}, {date}. You have {gold} g fine gold for it.",
        reminder_overdue="Order #{job}, {title} was due on {date}, {days} ago. You still have {gold} g fine gold for it. "
                         "Please send {jeweller} an update.",
        days=("{n} day", "{n} days"),
        waiting="Waiting for your answer:",
        order_status="Order #{job}, {title} ({jeweller}): {status}. Due {date}.",
        order_gold=" You have {gold} g fine gold for it.",
        status=dict(open="work in progress", settlement_sent="account sent, waiting for your answer",
                    settlement_disputed="you did not accept the account", to_pay="account accepted, payment due",
                    payment_sent="payment recorded, waiting for your answer",
                    payment_disputed="you said the payment is wrong", done="complete"),
        order_not_found="No order #{order} was found for you.",
        nothing_pending="Nothing is waiting for your answer.",
        tap_hint="To answer a message, tap Correct or Wrong under it.",
        help="You can ask: How much gold do I have? What is waiting for me? Where is order 12? "
             "To answer a message, tap Correct or Wrong under it.",
        no_voice="Sorry, voice notes are not working right now. Please type your question, or tap a button.",
        not_heard="Sorry, I could not hear that clearly. Please send it again, or type it.",
        no_account="You have no account here yet.",
        notice="SonaSetu keeps this record for you and your jeweller. Reply STOP to stop these messages.",
        stopped="You will not get any more messages from SonaSetu. Send START to get them again.",
        started="You will get SonaSetu messages again.",
        due_changed="{jeweller} changed the due date for order #{job}, {title}, to {date}. Reason: {reason}",
    ),
    "hi": dict(
        issue="{jeweller} ने ऑर्डर #{job}, {title} के लिए आपको सोना दिया।",
        receipt="{jeweller} को ऑर्डर #{job}, {title} का तैयार माल मिला।",
        scrap="{jeweller} को ऑर्डर #{job}, {title} का स्क्रैप या बचा हुआ सोना मिला।",
        weight="वज़न {gross} ग्राम · टंच {touch} ({method}) · शुद्ध सोना {fine} ग्राम",
        stones="पत्थर {stone} ग्राम",
        pieces="{pieces} नग",
        terms="शर्तें: वेस्टेज {wastage}% ({basis} शुद्ध सोने पर) · मजदूरी {labour} · देने की तारीख {due}",
        ask="क्या यह सही है?",
        basis=dict(issued="दिए गए", finished="तैयार माल के"),
        labour=dict(per_gram="₹{rate} प्रति ग्राम", per_piece="₹{rate} प्रति नग", fixed="पूरे काम के ₹{rate}"),
        method=dict(declared="बताया गया, जाँचा नहीं", touchstone="कसौटी", karat_meter="कैरेट मीटर",
                    xrf="XRF मशीन", hallmark="हॉलमार्क सेंटर", refiner="रिफाइनरी रिपोर्ट"),
        settle_head="ऑर्डर #{job}, {title} का हिसाब:",
        settle_gold="दिया गया शुद्ध सोना {issued} ग्राम · तैयार माल में वापस {finished} ग्राम · स्क्रैप में वापस {scrap} ग्राम",
        settle_loss="तय वेस्टेज {allowance} ग्राम · असल कमी {loss} ग्राम",
        earned="कमी तय वेस्टेज से {mg} ग्राम कम रही। यह सोना {jeweller} पर आपका बकाया है।",
        shortfall="कमी तय वेस्टेज से {mg} ग्राम ज़्यादा है। यह सोना आप पर बकाया है।",
        even="कमी तय वेस्टेज के बराबर है। कोई सोना बकाया नहीं।",
        labour_line="मजदूरी ₹{labour}",
        bhav="बकाया सोना ₹{bhav} प्रति ग्राम के भाव से नकद में बदला गया।",
        carry="बकाया सोना आपके खाते में सोने के रूप में ही रहेगा।",
        pay_you="{jeweller} आपको ₹{net} देंगे।",
        you_pay="आप {jeweller} को ₹{net} देंगे।",
        no_cash="कोई नकद लेन-देन नहीं।",
        settle_ask="क्या यह हिसाब मंज़ूर है?",
        paid_you="{jeweller} के अनुसार ऑर्डर #{job} के ₹{amount} आपको {mode} से दे दिए गए हैं{ref}। क्या आपको मिल गए?",
        you_paid="{jeweller} के अनुसार ऑर्डर #{job} के ₹{amount} आपसे {mode} से मिल गए हैं{ref}। क्या यह सही है?",
        mode=dict(upi="UPI", cash="नकद"),
        ref=" (रेफ़रेंस {ref})",
        gold_from_you="{jeweller} के अनुसार ऑर्डर #{job} के बकाया सोने में से आपसे {gold} ग्राम शुद्ध सोना मिल गया है। "
                      "क्या यह सही है?",
        gold_to_you="{jeweller} के अनुसार ऑर्डर #{job} के बकाया सोने में से आपको {gold} ग्राम शुद्ध सोना दे दिया गया है। "
                    "क्या आपको मिल गया?",
        confirm="सही है",
        dispute="गलत है",
        voided="रद्द किया गया: {reason}",
        hold="{jeweller}: आपके पास {gold} ग्राम शुद्ध सोना है",
        owed_gold="{jeweller} पर आपका {gold} ग्राम शुद्ध सोना बकाया है",
        due_you="आपको ₹{due} मिलने हैं",
        you_owe="आपको ₹{due} देने हैं",
        recorded=dict(confirm="दर्ज किया: सही है। धन्यवाद।",
                      dispute="दर्ज किया: आपके अनुसार यह गलत है। {jeweller} इसे देखेंगे।"),
        ask_reason="दर्ज किया: आपके अनुसार यह गलत है। क्या गलत है? वॉइस नोट या मैसेज भेजें, {jeweller} इसे देखेंगे।",
        reason_saved="धन्यवाद। {jeweller} आपका मैसेज देखेंगे।",
        not_open="इसका जवाब अब नहीं दिया जा सकता। शायद यह रद्द हो गया है या इसका जवाब पहले दिया जा चुका है।",
        due_when={0: "आज", 1: "कल"},
        reminder_due="याद दिलाना: ऑर्डर #{job}, {title} {when} ({date}) देना है। इसके लिए आपके पास {gold} ग्राम शुद्ध सोना है।",
        reminder_overdue="ऑर्डर #{job}, {title} {date} को देना था, {days} पहले। इसके लिए आपके पास अब भी {gold} ग्राम "
                         "शुद्ध सोना है। कृपया {jeweller} को बताएं कि काम कहाँ तक पहुँचा।",
        days=("{n} दिन", "{n} दिन"),
        waiting="आपके जवाब का इंतज़ार है:",
        order_status="ऑर्डर #{job}, {title} ({jeweller}): {status}। देने की तारीख {date}।",
        order_gold=" इसके लिए आपके पास {gold} ग्राम शुद्ध सोना है।",
        status=dict(open="काम चल रहा है", settlement_sent="हिसाब भेजा गया, आपके जवाब का इंतज़ार",
                    settlement_disputed="आपने हिसाब मंज़ूर नहीं किया", to_pay="हिसाब मंज़ूर, भुगतान बाकी",
                    payment_sent="भुगतान दर्ज, आपके जवाब का इंतज़ार", payment_disputed="आपने भुगतान को गलत बताया",
                    done="पूरा हुआ"),
        order_not_found="आपके नाम पर ऑर्डर #{order} नहीं मिला।",
        nothing_pending="कुछ भी आपके जवाब के लिए बाकी नहीं है।",
        tap_hint="किसी मैसेज का जवाब देने के लिए उसके नीचे 'सही है' या 'गलत है' दबाएँ।",
        help="आप पूछ सकते हैं: मेरे पास कितना सोना है? मेरा क्या बाकी है? ऑर्डर 12 का क्या हुआ? "
             "किसी मैसेज का जवाब देने के लिए उसके नीचे 'सही है' या 'गलत है' दबाएँ।",
        no_voice="माफ़ कीजिए, अभी वॉइस नोट काम नहीं कर रहे। कृपया सवाल लिखकर भेजें या बटन दबाएँ।",
        not_heard="माफ़ कीजिए, आवाज़ साफ़ नहीं सुनाई दी। दोबारा भेजें या लिखकर भेजें।",
        no_account="अभी यहाँ आपका कोई खाता नहीं है।",
        notice="SonaSetu यह हिसाब आपके और आपके जौहरी के लिए रखता है। ये मैसेज बंद करने के लिए STOP लिखें।",
        stopped="अब आपको SonaSetu से कोई मैसेज नहीं आएगा। फिर से पाने के लिए START लिखें।",
        started="आपको SonaSetu के मैसेज फिर से मिलेंगे।",
        due_changed="{jeweller} ने ऑर्डर #{job}, {title} की देने की तारीख बदलकर {date} कर दी है। कारण: {reason}",
    ),
    # Names and titles sit where Kannada needs no case ending on them ("ಆರ್ಡರ್ #12, title: ..."), so any name reads right.
    "kn": dict(
        issue="ಆರ್ಡರ್ #{job}, {title}: {jeweller} ನಿಮಗೆ ಚಿನ್ನ ಕೊಟ್ಟಿದ್ದಾರೆ.",
        receipt="ಆರ್ಡರ್ #{job}, {title}: ತಯಾರಾದ ಕೆಲಸ {jeweller} ಅವರಿಗೆ ಸಿಕ್ಕಿದೆ.",
        scrap="ಆರ್ಡರ್ #{job}, {title}: ಸ್ಕ್ರ್ಯಾಪ್ ಅಥವಾ ಉಳಿದ ಚಿನ್ನ {jeweller} ಅವರಿಗೆ ಸಿಕ್ಕಿದೆ.",
        weight="ತೂಕ {gross} ಗ್ರಾಂ · ಟಚ್ {touch} ({method}) · ಶುದ್ಧ ಚಿನ್ನ {fine} ಗ್ರಾಂ",
        stones="ಕಲ್ಲಿನ ತೂಕ {stone} ಗ್ರಾಂ",
        pieces="{pieces} ಪೀಸ್",
        terms="ಷರತ್ತುಗಳು: ವೇಸ್ಟೇಜ್ {wastage}% ({basis} ಶುದ್ಧ ಚಿನ್ನದ ಮೇಲೆ) · ಕೂಲಿ {labour} · ಕೊಡಬೇಕಾದ ದಿನಾಂಕ {due}",
        ask="ಇದು ಸರಿಯೇ?",
        basis=dict(issued="ಕೊಟ್ಟ", finished="ತಯಾರಾದ ಕೆಲಸದ"),
        labour=dict(per_gram="ಗ್ರಾಂಗೆ ₹{rate}", per_piece="ಪೀಸ್‌ಗೆ ₹{rate}", fixed="ಇಡೀ ಕೆಲಸಕ್ಕೆ ₹{rate}"),
        method=dict(declared="ಹೇಳಿದ್ದು, ಪರೀಕ್ಷಿಸಿಲ್ಲ", touchstone="ಒರೆಗಲ್ಲು", karat_meter="ಕ್ಯಾರೆಟ್ ಮೀಟರ್",
                    xrf="XRF ಯಂತ್ರ", hallmark="ಹಾಲ್‌ಮಾರ್ಕ್ ಕೇಂದ್ರ", refiner="ರಿಫೈನರಿ ವರದಿ"),
        settle_head="ಲೆಕ್ಕ: ಆರ್ಡರ್ #{job}, {title}",
        settle_gold="ಕೊಟ್ಟ ಶುದ್ಧ ಚಿನ್ನ {issued} ಗ್ರಾಂ · ತಯಾರಾದ ಕೆಲಸದಲ್ಲಿ ವಾಪಸ್ {finished} ಗ್ರಾಂ · ಸ್ಕ್ರ್ಯಾಪ್‌ನಲ್ಲಿ ವಾಪಸ್ {scrap} ಗ್ರಾಂ",
        settle_loss="ಒಪ್ಪಿದ ವೇಸ್ಟೇಜ್ {allowance} ಗ್ರಾಂ · ನಿಜವಾದ ಕೊರತೆ {loss} ಗ್ರಾಂ",
        earned="ಕೊರತೆ ಒಪ್ಪಿದ ವೇಸ್ಟೇಜ್‌ಗಿಂತ {mg} ಗ್ರಾಂ ಕಡಿಮೆ ಇದೆ. ಈ ಚಿನ್ನ {jeweller} ಅವರಿಂದ ನಿಮಗೆ ಬರಬೇಕು.",
        shortfall="ಕೊರತೆ ಒಪ್ಪಿದ ವೇಸ್ಟೇಜ್‌ಗಿಂತ {mg} ಗ್ರಾಂ ಹೆಚ್ಚು ಇದೆ. ಈ ಚಿನ್ನವನ್ನು ನೀವು ಕೊಡಬೇಕು.",
        even="ಕೊರತೆ ಒಪ್ಪಿದ ವೇಸ್ಟೇಜ್‌ಗೆ ಸಮವಾಗಿದೆ. ಯಾವ ಚಿನ್ನವೂ ಬಾಕಿ ಇಲ್ಲ.",
        labour_line="ಕೂಲಿ ₹{labour}",
        bhav="ಬಾಕಿ ಚಿನ್ನವನ್ನು ಗ್ರಾಂಗೆ ₹{bhav} ದರದಲ್ಲಿ ಹಣಕ್ಕೆ ಬದಲಾಯಿಸಲಾಗಿದೆ.",
        carry="ಬಾಕಿ ಚಿನ್ನ ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಚಿನ್ನವಾಗಿಯೇ ಉಳಿಯುತ್ತದೆ.",
        pay_you="{jeweller} ನಿಮಗೆ ₹{net} ಕೊಡುತ್ತಾರೆ.",
        you_pay="ನೀವು {jeweller} ಅವರಿಗೆ ₹{net} ಕೊಡಬೇಕು.",
        no_cash="ಯಾವ ಹಣವೂ ಬಾಕಿ ಇಲ್ಲ.",
        settle_ask="ಈ ಲೆಕ್ಕ ನಿಮಗೆ ಒಪ್ಪಿಗೆಯೇ?",
        paid_you="ಆರ್ಡರ್ #{job}: {jeweller} ಹೇಳುವಂತೆ ₹{amount} ನಿಮಗೆ {mode} ಮೂಲಕ ಕೊಡಲಾಗಿದೆ{ref}. ನಿಮಗೆ ಸಿಕ್ಕಿದೆಯೇ?",
        you_paid="ಆರ್ಡರ್ #{job}: {jeweller} ಹೇಳುವಂತೆ ನಿಮ್ಮಿಂದ ₹{amount} {mode} ಮೂಲಕ ಸಿಕ್ಕಿದೆ{ref}. ಇದು ಸರಿಯೇ?",
        mode=dict(upi="UPI", cash="ನಗದು"),
        ref=" (ರೆಫರೆನ್ಸ್ {ref})",
        gold_from_you="ಆರ್ಡರ್ #{job}: {jeweller} ಹೇಳುವಂತೆ ಬಾಕಿ ಚಿನ್ನದಲ್ಲಿ {gold} ಗ್ರಾಂ ಶುದ್ಧ ಚಿನ್ನ ನಿಮ್ಮಿಂದ ಸಿಕ್ಕಿದೆ. "
                      "ಇದು ಸರಿಯೇ?",
        gold_to_you="ಆರ್ಡರ್ #{job}: {jeweller} ಹೇಳುವಂತೆ ಬಾಕಿ ಚಿನ್ನದಲ್ಲಿ {gold} ಗ್ರಾಂ ಶುದ್ಧ ಚಿನ್ನ ನಿಮಗೆ ಕೊಡಲಾಗಿದೆ. "
                    "ನಿಮಗೆ ಸಿಕ್ಕಿದೆಯೇ?",
        confirm="ಸರಿ ಇದೆ",
        dispute="ತಪ್ಪಿದೆ",
        voided="ರದ್ದು ಮಾಡಲಾಗಿದೆ: {reason}",
        hold="{jeweller}: ನಿಮ್ಮ ಬಳಿ {gold} ಗ್ರಾಂ ಶುದ್ಧ ಚಿನ್ನ ಇದೆ",
        owed_gold="{jeweller}: ಅವರಿಂದ ನಿಮಗೆ {gold} ಗ್ರಾಂ ಶುದ್ಧ ಚಿನ್ನ ಬರಬೇಕು",
        due_you="ನಿಮಗೆ ₹{due} ಬರಬೇಕು",
        you_owe="ನೀವು ₹{due} ಕೊಡಬೇಕು",
        recorded=dict(confirm="ದಾಖಲಿಸಲಾಗಿದೆ: ಸರಿ ಇದೆ. ಧನ್ಯವಾದಗಳು.",
                      dispute="ದಾಖಲಿಸಲಾಗಿದೆ: ನಿಮ್ಮ ಪ್ರಕಾರ ಇದು ತಪ್ಪಿದೆ. {jeweller} ಇದನ್ನು ನೋಡುತ್ತಾರೆ."),
        ask_reason="ದಾಖಲಿಸಲಾಗಿದೆ: ನಿಮ್ಮ ಪ್ರಕಾರ ಇದು ತಪ್ಪಿದೆ. ಏನು ತಪ್ಪಿದೆ? ವಾಯ್ಸ್ ನೋಟ್ ಅಥವಾ ಮೆಸೇಜ್ ಕಳುಹಿಸಿ, "
                   "{jeweller} ಅದನ್ನು ನೋಡುತ್ತಾರೆ.",
        reason_saved="ಧನ್ಯವಾದಗಳು. {jeweller} ನಿಮ್ಮ ಮೆಸೇಜ್ ನೋಡುತ್ತಾರೆ.",
        not_open="ಇದಕ್ಕೆ ಈಗ ಉತ್ತರ ಕೊಡಲು ಆಗುವುದಿಲ್ಲ. ಇದು ರದ್ದಾಗಿರಬಹುದು ಅಥವಾ ಈಗಾಗಲೇ ಉತ್ತರ ಕೊಟ್ಟಿರಬಹುದು.",
        due_when={0: "ಇಂದು", 1: "ನಾಳೆ"},
        reminder_due="ನೆನಪಿಸುತ್ತಿದ್ದೇವೆ: ಆರ್ಡರ್ #{job}, {title} {when} ({date}) ಕೊಡಬೇಕು. ಇದಕ್ಕಾಗಿ ನಿಮ್ಮ ಬಳಿ {gold} ಗ್ರಾಂ "
                     "ಶುದ್ಧ ಚಿನ್ನ ಇದೆ.",
        reminder_overdue="ಆರ್ಡರ್ #{job}, {title} {date} ರಂದು ಕೊಡಬೇಕಿತ್ತು, {days} ಹಿಂದೆ. ಇದಕ್ಕಾಗಿ ನಿಮ್ಮ ಬಳಿ ಇನ್ನೂ {gold} ಗ್ರಾಂ "
                         "ಶುದ್ಧ ಚಿನ್ನ ಇದೆ. ದಯವಿಟ್ಟು ಕೆಲಸ ಎಲ್ಲಿಗೆ ಬಂತು ಎಂದು {jeweller} ಅವರಿಗೆ ತಿಳಿಸಿ.",
        days=("{n} ದಿನದ", "{n} ದಿನಗಳ"),
        waiting="ನಿಮ್ಮ ಉತ್ತರಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದೆ:",
        order_status="ಆರ್ಡರ್ #{job}, {title} ({jeweller}): {status}. ಕೊಡಬೇಕಾದ ದಿನಾಂಕ {date}.",
        order_gold=" ಇದಕ್ಕಾಗಿ ನಿಮ್ಮ ಬಳಿ {gold} ಗ್ರಾಂ ಶುದ್ಧ ಚಿನ್ನ ಇದೆ.",
        status=dict(open="ಕೆಲಸ ನಡೆಯುತ್ತಿದೆ", settlement_sent="ಲೆಕ್ಕ ಕಳುಹಿಸಲಾಗಿದೆ, ನಿಮ್ಮ ಉತ್ತರಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದೆ",
                    settlement_disputed="ನೀವು ಲೆಕ್ಕವನ್ನು ಒಪ್ಪಿಲ್ಲ", to_pay="ಲೆಕ್ಕ ಒಪ್ಪಿದೆ, ಪಾವತಿ ಬಾಕಿ ಇದೆ",
                    payment_sent="ಪಾವತಿ ದಾಖಲಾಗಿದೆ, ನಿಮ್ಮ ಉತ್ತರಕ್ಕಾಗಿ ಕಾಯುತ್ತಿದೆ",
                    payment_disputed="ಪಾವತಿ ತಪ್ಪಿದೆ ಎಂದು ನೀವು ಹೇಳಿದ್ದೀರಿ", done="ಪೂರ್ಣಗೊಂಡಿದೆ"),
        order_not_found="ನಿಮ್ಮ ಹೆಸರಿನಲ್ಲಿ ಆರ್ಡರ್ #{order} ಸಿಗಲಿಲ್ಲ.",
        nothing_pending="ನಿಮ್ಮ ಉತ್ತರಕ್ಕಾಗಿ ಏನೂ ಬಾಕಿ ಇಲ್ಲ.",
        tap_hint="ಯಾವುದೇ ಮೆಸೇಜ್‌ಗೆ ಉತ್ತರಿಸಲು ಅದರ ಕೆಳಗಿನ 'ಸರಿ ಇದೆ' ಅಥವಾ 'ತಪ್ಪಿದೆ' ಒತ್ತಿ.",
        help="ನೀವು ಕೇಳಬಹುದು: ನನ್ನ ಬಳಿ ಎಷ್ಟು ಚಿನ್ನ ಇದೆ? ನನಗೆ ಏನು ಬಾಕಿ ಇದೆ? ಆರ್ಡರ್ 12 ಏನಾಯಿತು? "
             "ಯಾವುದೇ ಮೆಸೇಜ್‌ಗೆ ಉತ್ತರಿಸಲು ಅದರ ಕೆಳಗಿನ 'ಸರಿ ಇದೆ' ಅಥವಾ 'ತಪ್ಪಿದೆ' ಒತ್ತಿ.",
        no_voice="ಕ್ಷಮಿಸಿ, ಈಗ ವಾಯ್ಸ್ ನೋಟ್ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ. ದಯವಿಟ್ಟು ಪ್ರಶ್ನೆಯನ್ನು ಬರೆದು ಕಳುಹಿಸಿ ಅಥವಾ ಬಟನ್ ಒತ್ತಿ.",
        not_heard="ಕ್ಷಮಿಸಿ, ಧ್ವನಿ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ಮತ್ತೆ ಕಳುಹಿಸಿ ಅಥವಾ ಬರೆದು ಕಳುಹಿಸಿ.",
        no_account="ಇಲ್ಲಿ ಇನ್ನೂ ನಿಮ್ಮ ಖಾತೆ ಇಲ್ಲ.",
        notice="SonaSetu ಈ ಲೆಕ್ಕವನ್ನು ನಿಮಗೂ ನಿಮ್ಮ ಜ್ಯುವೆಲ್ಲರ್‌ಗೂ ಇಡುತ್ತದೆ. ಈ ಮೆಸೇಜ್‌ಗಳನ್ನು ನಿಲ್ಲಿಸಲು STOP ಎಂದು ಬರೆಯಿರಿ.",
        stopped="ಇನ್ನು ಮುಂದೆ SonaSetu ನಿಂದ ಯಾವುದೇ ಮೆಸೇಜ್ ಬರುವುದಿಲ್ಲ. ಮತ್ತೆ ಪಡೆಯಲು START ಎಂದು ಬರೆಯಿರಿ.",
        started="ನಿಮಗೆ SonaSetu ಮೆಸೇಜ್‌ಗಳು ಮತ್ತೆ ಬರುತ್ತವೆ.",
        due_changed="ಆರ್ಡರ್ #{job}, {title}: {jeweller} ಕೊಡಬೇಕಾದ ದಿನಾಂಕವನ್ನು {date} ಗೆ ಬದಲಿಸಿದ್ದಾರೆ. ಕಾರಣ: {reason}",
    ),
}


def dmy(iso_date: str) -> str:
    return date.fromisoformat(iso_date).strftime("%d-%m-%Y")


def entry(lang: str, e) -> str:
    """e: an entry row with its job's title and terms and the jeweller's name."""
    t = _T[lang]
    weight = t["weight"].format(gross=g(e["gross_mg"]), touch=pct(e["touch_bp"]),
                                method=t["method"][e["touch_method"]], fine=g(e["fine_mg"]))
    if e["pieces"]:
        weight = t["pieces"].format(pieces=e["pieces"]) + " · " + weight
    lines = [t[e["kind"]].format(jeweller=e["jeweller"], job=e["job_id"], title=e["title"]), weight]
    if e["stone_mg"]:
        lines.append(t["stones"].format(stone=g(e["stone_mg"])))
    if e["kind"] == "issue":
        lines.append(t["terms"].format(
            wastage=pct(e["wastage_bp"]), basis=t["basis"][e["basis"]],
            labour=t["labour"][e["labour_basis"]].format(rate=rupees(e["labour_paise"])), due=dmy(e["due_date"])))
    if e["note"]:
        lines.append(e["note"])
    return "\n".join(lines + [t["ask"]])


def settlement(lang: str, s) -> str:
    """s: a settlement row with its job's title and the jeweller's name."""
    t = _T[lang]
    loss = s["issued_mg"] - s["finished_mg"] - s["scrap_mg"]
    owed = s["earned_mg"] or s["shortfall_mg"]
    lines = [
        t["settle_head"].format(job=s["job_id"], title=s["title"]),
        t["settle_gold"].format(issued=g(s["issued_mg"]), finished=g(s["finished_mg"]), scrap=g(s["scrap_mg"])),
        t["settle_loss"].format(allowance=g(s["allowance_mg"]), loss=g(loss)),
        t["earned" if s["earned_mg"] else "shortfall" if s["shortfall_mg"] else "even"].format(
            mg=g(owed), jeweller=s["jeweller"]),
    ]
    if owed:
        lines.append(t["bhav"].format(bhav=rupees(s["bhav_paise_per_g"])) if s["bhav_paise_per_g"] else t["carry"])
    lines.append(t["labour_line"].format(labour=rupees(s["labour_paise"])))
    net = s["net_paise"]
    lines.append(t["pay_you" if net > 0 else "you_pay" if net < 0 else "no_cash"].format(
        jeweller=s["jeweller"], net=rupees(abs(net))))
    return "\n".join(lines + [t["settle_ask"]])


def payment(lang: str, p) -> str:
    """p: a payment row with its settlement's net_paise, shortfall_mg, earned_mg and job_id, and the jeweller's name."""
    t = _T[lang]
    if p["mode"] == "gold":
        return t["gold_from_you" if p["shortfall_mg"] > p["earned_mg"] else "gold_to_you"].format(
            jeweller=p["jeweller"], gold=g(p["amount"]), job=p["job_id"])
    return t["paid_you" if p["net_paise"] > 0 else "you_paid"].format(
        jeweller=p["jeweller"], amount=rupees(p["amount"]), mode=t["mode"][p["mode"]],
        ref=t["ref"].format(ref=p["ref"]) if p["ref"] else "", job=p["job_id"])


def balance(lang: str, jeweller: str, gold_mg: int, due_paise: int) -> str:
    t = _T[lang]
    text = t["hold" if gold_mg >= 0 else "owed_gold"].format(jeweller=jeweller, gold=g(abs(gold_mg)))
    if due_paise:
        text += " · " + t["due_you" if due_paise > 0 else "you_owe"].format(due=rupees(abs(due_paise)))
    return text


def reply(lang: str, action: str, note: str | None) -> str:
    return _T[lang][action] + (f": {note}" if note else "")


def voided(lang: str, reason: str) -> str:
    return _T[lang]["voided"].format(reason=reason)


def buttons(lang: str) -> dict:
    return {"confirm": _T[lang]["confirm"], "dispute": _T[lang]["dispute"]}


def recorded(lang: str, action: str, jeweller: str) -> str:
    return _T[lang]["recorded"][action].format(jeweller=jeweller)


def ask_reason(lang: str, jeweller: str) -> str:
    return _T[lang]["ask_reason"].format(jeweller=jeweller)


def reason_saved(lang: str, jeweller: str) -> str:
    return _T[lang]["reason_saved"].format(jeweller=jeweller)


def text(lang: str, key: str) -> str:
    """A fixed sentence: not_open, nothing_pending, tap_hint, help, no_voice, not_heard, no_account, waiting, notice,
    stopped, started."""
    return _T[lang][key]


def reminder(lang: str, j, days_to_due: int, gold_mg: int) -> str:
    """j: a job row with its jeweller's name. Due today or tomorrow, or overdue."""
    t = _T[lang]
    common = dict(job=j["id"], title=j["title"], date=dmy(j["due_date"]), gold=g(gold_mg), jeweller=j["jeweller"])
    if days_to_due >= 0:
        return t["reminder_due"].format(when=t["due_when"][days_to_due], **common)
    n = -days_to_due
    return t["reminder_overdue"].format(days=t["days"][n != 1].format(n=n), **common)


def escalation(karigar: str, j, gold_mg: int) -> str:
    """To the jeweller, in English like the rest of the jeweller's side."""
    return (f"SonaSetu: {karigar} has not replied since order #{j['id']}, {j['title']} fell due on {dmy(j['due_date'])}. "
            f"{g(gold_mg)} g fine gold is still with him.")


def order_status(lang: str, j: dict) -> str:
    """j: job_id, title, jeweller, status, due_date, out_mg."""
    t = _T[lang]
    line = t["order_status"].format(job=j["job_id"], title=j["title"], jeweller=j["jeweller"],
                                    status=t["status"][j["status"]], date=dmy(j["due_date"]))
    return line + (t["order_gold"].format(gold=g(j["out_mg"])) if j["status"] == "open" and j["out_mg"] > 0 else "")


def due_changed(lang: str, j, new_date: str, reason: str) -> str:
    return _T[lang]["due_changed"].format(jeweller=j["jeweller"], job=j["id"], title=j["title"], date=dmy(new_date),
                                          reason=reason)


def order_not_found(lang: str, order: int) -> str:
    return _T[lang]["order_not_found"].format(order=order)
