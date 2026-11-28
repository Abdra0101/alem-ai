"""Советы покупателю на русском и казахском (шаблоны).

Вопросы берутся из проверенного банка шаблонов, а не генерируются LLM:
так казахский текст остаётся грамотным, а ответ детерминированным.
Всегда 3–5 конкретных вопросов (раздел 9 ТЗ).
"""
from __future__ import annotations

from typing import Optional

QUESTIONS = {
    "address": (
        "Каков точный адрес корпуса (микрорайон, номер дома или участка)?",
        "Корпустың нақты мекенжайы қандай (шағын аудан, үй немесе учаске нөмірі)?",
    ),
    "complex_name": (
        "Как называется ЖК и какой номер корпуса или очереди?",
        "ТК қалай аталады және корпустың немесе кезектің нөмірі қандай?",
    ),
    "block": (
        "Какой номер корпуса, блока или очереди вы продаёте?",
        "Қай корпус, блок немесе кезек сатылады?",
    ),
    "contract": (
        "Какой договор предлагают подписать: договор долевого участия или другой?",
        "Қандай шартқа қол қоюды ұсынады: үлестік қатысу шарты ма, әлде басқа ма?",
    ),
    "permit": (
        "Каким документом подтверждено право принимать деньги дольщиков (разрешение акимата или гарантия Единого оператора)? Назовите номер и дату.",
        "Үлескерлердің ақшасын қабылдау құқығын қандай құжат растайды (әкімдік рұқсаты немесе Бірыңғай оператордың кепілдігі)? Нөмірі мен күнін атаңыз.",
    ),
    "payment": (
        "Кому и на какой счёт перечисляется платёж и возвращается ли он при отказе?",
        "Төлем кімге және қай шотқа аударылады, бас тартқанда қайтарыла ма?",
    ),
    "payment_amount": (
        "Какая сумма платежа и за что именно её берут?",
        "Төлем сомасы қанша және ол нақты не үшін алынады?",
    ),
    "developer": (
        "Кто застройщик этого корпуса (наименование и БИН) и кем вы ему приходитесь?",
        "Осы корпустың құрылыс салушысы кім (атауы және БСН) және сіз оған кімсіз?",
    ),
    "price": (
        "Какова полная цена квартиры и площадь, и почему цена заметно ниже рынка?",
        "Пәтердің толық бағасы мен ауданы қандай, баға неге нарықтан айтарлықтай төмен?",
    ),
    "stage": (
        "На какой стадии строительство и когда плановый ввод дома?",
        "Құрылыс қай кезеңде және үйді пайдалануға беру жоспары қашан?",
    ),
    "commissioning": (
        "Есть ли акт ввода дома в эксплуатацию и на кого оформлено право собственности на квартиру?",
        "Үйді пайдалануға беру актісі бар ма және пәтерге меншік құқығы кімге ресімделген?",
    ),
}

FLAG_REASON = {
    "no_permit": ("по реестру нет ни разрешения, ни гарантии", "тізілім бойынша рұқсат та, кепілдік те жоқ"),
    "unknown_object": ("объект не найден в реестре", "нысан тізілімнен табылмады"),
    "preliminary_contract": ("предлагается предварительный договор", "алдын ала шарт ұсынылады"),
    "early_booking": ("просят платёж за бронь", "брондау үшін төлем сұралады"),
    "direct_installment": ("рассрочка напрямую застройщику до ввода", "пайдалануға бергенге дейін құрылыс салушыға тікелей бөліп төлеу"),
    "share_scheme": ("паевая или инвестиционная схема", "пайлық немесе инвестициялық схема"),
    "developer_mismatch": ("в объявлении указан другой застройщик", "хабарландыруда басқа құрылыс салушы көрсетілген"),
    "price_anomaly": ("цена за м² ниже 75% медианы района", "1 м² бағасы аудан медианасының 75%-нан төмен"),
    "problem": ("объект в списке проблемных", "нысан проблемалы тізімде"),
}

MISSING = {
    "complex_name": ("название ЖК", "ТК атауы"),
    "block": ("номер корпуса или очереди", "корпус немесе кезек нөмірі"),
    "address": ("точный адрес (микрорайон, дом или участок)", "нақты мекенжай (шағын аудан, үй немесе учаске)"),
    "registry_block": ("такой корпус в реестре не найден", "мұндай корпус тізілімде табылмады"),
    "registry_record": ("запись реестра на дату объявления", "хабарландыру күнгі тізілім жазбасы"),
    "construction_status": ("стадия строительства", "құрылыс кезеңі"),
    "basis": ("основание привлечения денег (разрешение или гарантия)", "ақша тарту негізі (рұқсат немесе кепілдік)"),
}

BASIS_NAME = {"permit": ("разрешение", "рұқсат"), "guarantee": ("гарантия Единого оператора", "Бірыңғай оператордың кепілдігі")}


def _pick(keys: list[str], fallback: list[str]) -> list[str]:
    out: list[str] = []
    for k in keys + fallback:
        if k in QUESTIONS and k not in out:
            out.append(k)
    return out[:5]


def build_advice(risk: str, flags: set[str], match_status: str, construction_status: str,
                 basis_status: str, missing: list[str], date_str: str,
                 has_full_price: bool = True) -> tuple[str, str]:
    reasons = [FLAG_REASON[f] for f in sorted(flags) if f in FLAG_REASON and f != "completed"]
    if construction_status == "problem":
        reasons.append(FLAG_REASON["problem"])

    q: list[str] = []
    if risk == "red":
        ru = (f"По записи реестра на {date_str} у корпуса нет ни разрешения на привлечение денег дольщиков, "
              f"ни гарантии, а продавец предлагает платить до ввода дома. Не вносите деньги, пока не получите документы.")
        kk = (f"{date_str} күнгі тізілім жазбасы бойынша корпустың үлескерлер ақшасын тартуға рұқсаты да, кепілдігі де жоқ, "
              f"ал сатушы үй пайдалануға берілгенге дейін төлеуді ұсынады. Құжаттарды алмайынша ақша салмаңыз.")
        q = _pick(["address", "contract", "permit", "payment"], [])
    elif risk == "yellow":
        r_ru = "; ".join(r[0] for r in reasons) or "есть признаки для проверки"
        r_kk = "; ".join(r[1] for r in reasons) or "тексеруді қажет ететін белгілер бар"
        ru = f"Требуется проверка: {r_ru}. Уточните детали до любой оплаты."
        kk = f"Тексеру қажет: {r_kk}. Кез келген төлемге дейін мән-жайын нақтылаңыз."
        if "developer_mismatch" in flags:
            q.append("developer")
        if "price_anomaly" in flags:
            q.append("price")
        if construction_status == "completed":
            q.append("commissioning")
        if construction_status == "problem":
            q.append("stage")
        if flags & {"preliminary_contract", "early_booking", "direct_installment", "share_scheme"}:
            q += ["contract", "payment"]
        q = _pick(q, ["permit", "contract", "address"])
    elif risk == "insufficient_data":
        miss = [m for m in missing if m in MISSING]
        if match_status == "matched":
            if construction_status == "unknown":
                miss.append("construction_status")
            if basis_status == "unknown":
                miss.append("basis")
        if match_status == "not_found":
            ru = (f"Объект с указанными реквизитами не найден в реестре на {date_str}. "
                  f"Запросите у продавца точные реквизиты корпуса.")
            kk = (f"Көрсетілген деректері бар нысан {date_str} күнгі тізілімнен табылмады. "
                  f"Сатушыдан корпустың нақты деректерін сұраңыз.")
        else:
            m_ru = ", ".join(dict.fromkeys(MISSING[m][0] for m in miss)) or "сведения о корпусе"
            m_kk = ", ".join(dict.fromkeys(MISSING[m][1] for m in miss)) or "корпус туралы мәліметтер"
            ru = f"Недостаточно данных для проверки. Не хватает: {m_ru}. Уточните у продавца."
            kk = f"Тексеру үшін деректер жеткіліксіз. Жетіспейді: {m_kk}. Сатушыдан нақтылаңыз."
        if reasons:
            ru += " В тексте также: " + "; ".join(r[0] for r in reasons) + "."
            kk += " Мәтінде сондай-ақ: " + "; ".join(r[1] for r in reasons) + "."
        for m in miss:
            if m in ("complex_name",):
                q.append("complex_name")
            elif m in ("address", "registry_block"):
                q.append("address")
            elif m == "block":
                q.append("block")
            elif m == "construction_status":
                q.append("stage")
            elif m == "basis":
                q.append("permit")
        if flags & {"early_booking", "direct_installment"}:
            q.append("payment_amount")
        q = _pick(q, ["permit", "contract", "payment"])
    elif risk == "green":
        b_ru, b_kk = BASIS_NAME.get(basis_status, ("основание", "негіз"))
        ru = (f"По записи реестра на {date_str} корпус строится, основание подтверждено ({b_ru}). "
              f"Это не заменяет проверку конкретной сделки.")
        kk = (f"{date_str} күнгі тізілім жазбасы бойынша корпус салынып жатыр, негіз расталған ({b_kk}). "
              f"Бұл нақты мәмілені тексеруді алмастырмайды.")
        q = _pick(["contract", "permit", "payment"], [])
    else:  # not_applicable
        ru = "Дом введён в эксплуатацию. Проверка долевого строительства неприменима."
        kk = "Үй пайдалануға берілген. Үлестік құрылысты тексеру қолданылмайды."
        q = _pick(["commissioning", "developer", "payment"], [])

    ru += " " + " ".join(QUESTIONS[k][0] for k in q)
    kk += " " + " ".join(QUESTIONS[k][1] for k in q)
    return ru, kk


def advice_questions(advice: str) -> int:
    return advice.count("?")


def missing_summary(missing: list[str], lang: str = "ru") -> Optional[str]:
    i = 0 if lang == "ru" else 1
    items = [MISSING[m][i] for m in missing if m in MISSING]
    return ", ".join(items) if items else None
