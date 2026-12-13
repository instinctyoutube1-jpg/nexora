"""تصريف الأفعال الإيطالي (5.6) — محرّك محلي، من غير أي موديل.

السبب: التصريف حاجة ليها إجابة واحدة صح، والموديل ممكن يخترع. عشان كده
القواعد هنا مكتوبة بالكود (نهايات كل صيغة) وفيه جدول للأفعال الشاذة اللي
بتغطي الأفعال الشائعة، والمساعد (avere/essere) والشكية (congiuntivo)
بيتحسبوا دايمًا وبيتعرضوا في الرد.

اللي بيطلع: كل الصيغ الثمانية اللي المستخدم طلبها:
presente, passato prossimo, imperfetto, futuro semplice, condizionale,
congiuntivo presente, congiuntivo imperfetto, imperativo.

الصيغ الشاذة مش متكتوبة بإيد في خانة «شاذ»: المحرّك بيحسب الشكل المنتظم
وبيقارن، فأي صيغة مختلفة بتتعلم «⚠️ شاذ» تلقائي — مفيش تعليم يدوي يغلط.
"""
from __future__ import annotations

PERSONS = ("io", "tu", "lui/lei", "noi", "voi", "loro")

TENSES = (
    "presente",
    "passato_prossimo",
    "imperfetto",
    "futuro",
    "condizionale",
    "congiuntivo_presente",
    "congiuntivo_imperfetto",
    "imperativo",
)

TENSE_LABELS = {
    "presente": "المضارع — presente",
    "passato_prossimo": "الماضي القريب — passato prossimo",
    "imperfetto": "الماضي الناقص — imperfetto",
    "futuro": "المستقبل — futuro semplice",
    "condizionale": "الشرطي — condizionale presente",
    "congiuntivo_presente": "الشكية الحاضرة — congiuntivo presente",
    "congiuntivo_imperfetto": "الشكية الماضية — congiuntivo imperfetto",
    "imperativo": "الأمر — imperativo",
}

# نهايات كل صيغة على حسب نوع التصريف.
PRES_ENDINGS = {
    "are": ("o", "i", "a", "iamo", "ate", "ano"),
    "ere": ("o", "i", "e", "iamo", "ete", "ono"),
    "ire": ("o", "i", "e", "iamo", "ite", "ono"),
    "isc": ("isco", "isci", "isce", "iamo", "ite", "iscono"),
}
IMPF_ENDINGS = ("o", "i", "a", "amo", "ate", "ano")
IMPF_THEME = {"are": "av", "ere": "ev", "ire": "iv", "isc": "iv"}
# لما الجذع بيتكتب كامل (face-, dice-, beve-) النهايات بتبقى من غير حرف العلة.
IMPF_FULL_ENDINGS = ("vo", "vi", "va", "vamo", "vate", "vano")
FUT_ENDINGS = ("ò", "ai", "à", "emo", "ete", "anno")
COND_ENDINGS = ("ei", "esti", "ebbe", "emmo", "este", "ebbero")
CONG_PRES_ENDINGS = {
    "are": ("i", "i", "i", "iamo", "iate", "ino"),
    "ere": ("a", "a", "a", "iamo", "iate", "ano"),
    "ire": ("a", "a", "a", "iamo", "iate", "ano"),
    "isc": ("isca", "isca", "isca", "iamo", "iate", "iscano"),
}
CONG_IMPF_ENDINGS = {
    "are": ("assi", "assi", "asse", "assimo", "aste", "assero"),
    "ere": ("essi", "essi", "esse", "essimo", "este", "essero"),
    "ire": ("issi", "issi", "isse", "issimo", "iste", "issero"),
    "isc": ("issi", "issi", "isse", "issimo", "iste", "issero"),
}
PARTICIPLE = {"are": "ato", "ere": "uto", "ire": "ito", "isc": "ito"}

# أفعال -ire اللي بتاخد -isc- (capire، finire...). الباقي على القاعدة العادية.
ISC_VERBS = {
    "capire", "finire", "preferire", "pulire", "spedire", "colpire", "guarire",
    "costruire", "unire", "suggerire", "obbedire", "agire", "definire", "fiorire",
    "gestire", "inserire", "impedire", "sostituire", "riunire", "contribuire",
    "distribuire", "approfittare", "chiarire", "ferire", "gradire", "proibire",
    "restituire", "riferire", "scegliere", "riempire", "avvertire", "digerire",
}

# أفعال الماضي القريب بتاعها بـ essere (حركة/تغيّر حالة). الباقي avere.
AUX_ESSERE = {
    "essere", "stare", "andare", "venire", "arrivare", "partire", "uscire",
    "entrare", "tornare", "ritornare", "rimanere", "restare", "nascere", "morire",
    "cadere", "salire", "scendere", "diventare", "piacere", "succedere", "accadere",
    "sembrare", "parere", "apparire", "sparire", "scomparire", "fuggire", "scappare",
    "rientrare", "dimagrire", "ingrassare", "peggiorare", "migliorare", "crescere",
}

# جدول الأفعال الشاذة: بنكتب بس اللي بيختلف عن القاعدة.
VERBS = {
    "essere": {
        "aux": "essere",
        "part": "stato",
        "pres": ("sono", "sei", "è", "siamo", "siete", "sono"),
        "impf": ("ero", "eri", "era", "eravamo", "eravate", "erano"),
        "fut_stem": "sar",
        "cong_pres": ("sia", "sia", "sia", "siamo", "siate", "siano"),
        "cong_impf": ("fossi", "fossi", "fosse", "fossimo", "foste", "fossero"),
        "imperativo": {"tu": "sii", "lei": "sia", "noi": "siamo", "voi": "siate", "loro": "siano"},
    },
    "avere": {
        "part": "avuto",
        "pres": ("ho", "hai", "ha", "abbiamo", "avete", "hanno"),
        "fut_stem": "avr",
        "cong_pres": ("abbia", "abbia", "abbia", "abbiamo", "abbiate", "abbiano"),
        "cong_impf": ("avessi", "avessi", "avesse", "avessimo", "aveste", "avessero"),
        "imperativo": {"tu": "abbi", "lei": "abbia", "noi": "abbiamo", "voi": "abbiate", "loro": "abbiano"},
    },
    "fare": {
        "part": "fatto",
        "pres": ("faccio", "fai", "fa", "facciamo", "fate", "fanno"),
        "impf_stem": "face",
        "fut_stem": "far",
        "cong_pres": ("faccia", "faccia", "faccia", "facciamo", "facciate", "facciano"),
        "cong_impf": ("facessi", "facessi", "facesse", "facessimo", "faceste", "facessero"),
        "imperativo": {"tu": "fai", "lei": "faccia", "noi": "facciamo", "voi": "fate", "loro": "facciano"},
    },
    "andare": {
        "aux": "essere",
        "part": "andato",
        "pres": ("vado", "vai", "va", "andiamo", "andate", "vanno"),
        "fut_stem": "andr",
        "cong_pres": ("vada", "vada", "vada", "andiamo", "andiate", "vadano"),
        "imperativo": {"tu": "vai", "lei": "vada", "noi": "andiamo", "voi": "andate", "loro": "vadano"},
    },
    "dare": {
        "part": "dato",
        "pres": ("do", "dai", "dà", "diamo", "date", "danno"),
        "fut_stem": "dar",
        "cong_pres": ("dia", "dia", "dia", "diamo", "diate", "diano"),
        "cong_impf": ("dessi", "dessi", "desse", "dessimo", "deste", "dessero"),
        "imperativo": {"tu": "dai", "lei": "dia", "noi": "diamo", "voi": "date", "loro": "diano"},
    },
    "stare": {
        "aux": "essere",
        "part": "stato",
        "pres": ("sto", "stai", "sta", "stiamo", "state", "stanno"),
        "fut_stem": "star",
        "cong_pres": ("stia", "stia", "stia", "stiamo", "stiate", "stiano"),
        "cong_impf": ("stessi", "stessi", "stesse", "stessimo", "steste", "stessero"),
        "imperativo": {"tu": "stai", "lei": "stia", "noi": "stiamo", "voi": "state", "loro": "stiano"},
    },
    "dire": {
        "part": "detto",
        "pres": ("dico", "dici", "dice", "diciamo", "dite", "dicono"),
        "impf_stem": "dice",
        "fut_stem": "dir",
        "cong_pres": ("dica", "dica", "dica", "diciamo", "diciate", "dicano"),
        "cong_impf": ("dicessi", "dicessi", "dicesse", "dicessimo", "diceste", "dicessero"),
        "imperativo": {"tu": "dì", "lei": "dica", "noi": "diciamo", "voi": "dite", "loro": "dicano"},
    },
    "bere": {
        "part": "bevuto",
        "pres": ("bevo", "bevi", "beve", "beviamo", "bevete", "bevono"),
        "impf_stem": "beve",
        "fut_stem": "berr",
        "cong_pres": ("beva", "beva", "beva", "beviamo", "beviate", "bevano"),
        "cong_impf": ("bevessi", "bevessi", "bevesse", "bevessimo", "beveste", "bevessero"),
        "imperativo": {"tu": "bevi", "lei": "beva", "noi": "beviamo", "voi": "bevete", "loro": "bevano"},
    },
    "uscire": {
        "aux": "essere",
        "part": "uscito",
        "pres": ("esco", "esci", "esce", "usciamo", "uscite", "escono"),
        "cong_pres": ("esca", "esca", "esca", "usciamo", "usciate", "escano"),
        "imperativo": {"tu": "esci", "lei": "esca", "noi": "usciamo", "voi": "uscite", "loro": "escano"},
    },
    "venire": {
        "aux": "essere",
        "part": "venuto",
        "pres": ("vengo", "vieni", "viene", "veniamo", "venite", "vengono"),
        "fut_stem": "verr",
        "cong_pres": ("venga", "venga", "venga", "veniamo", "veniate", "vengano"),
        "imperativo": {"tu": "vieni", "lei": "venga", "noi": "veniamo", "voi": "venite", "loro": "vengano"},
    },
    "potere": {
        "no_imperativo": True,
        "part": "potuto",
        "pres": ("posso", "puoi", "può", "possiamo", "potete", "possono"),
        "fut_stem": "potr",
        "cong_pres": ("possa", "possa", "possa", "possiamo", "possiate", "possano"),
        "note": "من الأفعال الناقصة: مالهاش أمر حقيقي (مفيش «possi»).",
    },
    "volere": {
        "no_imperativo": True,
        "part": "voluto",
        "pres": ("voglio", "vuoi", "vuole", "vogliamo", "volete", "vogliono"),
        "fut_stem": "vorr",
        "cong_pres": ("voglia", "voglia", "voglia", "vogliamo", "vogliate", "vogliano"),
        "note": "من الأفعال الناقصة: مالهاش أمر حقيقي.",
    },
    "dovere": {
        "no_imperativo": True,
        "part": "dovuto",
        "pres": ("devo", "devi", "deve", "dobbiamo", "dovete", "devono"),
        "fut_stem": "dovr",
        "cong_pres": ("debba", "debba", "debba", "dobbiamo", "dobbiate", "debbano"),
        "note": "من الأفعال الناقصة: مالهاش أمر حقيقي.",
    },
    "sapere": {
        "part": "saputo",
        "pres": ("so", "sai", "sa", "sappiamo", "sapete", "sanno"),
        "fut_stem": "sapr",
        "cong_pres": ("sappia", "sappia", "sappia", "sappiamo", "sappiate", "sappiano"),
        "imperativo": {"tu": "sappi", "lei": "sappia", "noi": "sappiamo", "voi": "sappiate", "loro": "sappiano"},
    },
    "vedere": {"part": "visto", "fut_stem": "vedr"},
    "vivere": {"part": "vissuto", "fut_stem": "vivr"},
    "rimanere": {
        "aux": "essere",
        "part": "rimasto",
        "pres": ("rimango", "rimani", "rimane", "rimaniamo", "rimanete", "rimangono"),
        "fut_stem": "rimarr",
        "cong_pres": ("rimanga", "rimanga", "rimanga", "rimaniamo", "rimaniate", "rimangano"),
    },
    "tenere": {
        "part": "tenuto",
        "pres": ("tengo", "tieni", "tiene", "teniamo", "tenete", "tengono"),
        "fut_stem": "terr",
        "cong_pres": ("tenga", "tenga", "tenga", "teniamo", "teniate", "tengano"),
    },
    "nascere": {
        "aux": "essere",
        "part": "nato",
        "pres": ("nasco", "nasci", "nasce", "nasciamo", "nascete", "nascono"),
        "cong_pres": ("nasca", "nasca", "nasca", "nasciamo", "nasciate", "nascano"),
    },
    "morire": {
        "aux": "essere",
        "part": "morto",
        "pres": ("muoio", "muori", "muore", "moriamo", "morite", "muoiono"),
        "cong_pres": ("muoia", "muoia", "muoia", "moriamo", "moriate", "muoiano"),
    },
    "salire": {
        "aux": "essere",
        "part": "salito",
        "pres": ("salgo", "sali", "sale", "saliamo", "salite", "salgono"),
        "cong_pres": ("salga", "salga", "salga", "saliamo", "saliate", "salgano"),
    },
    "scendere": {"aux": "essere", "part": "sceso"},
    "correre": {"part": "corso"},
    "prendere": {"part": "preso"},
    "mettere": {"part": "messo"},
    "scrivere": {"part": "scritto"},
    "leggere": {
        "part": "letto",
        "pres": ("leggo", "leggi", "legge", "leggiamo", "leggete", "leggono"),
        "cong_pres": ("legga", "legga", "legga", "leggiamo", "leggiate", "leggano"),
    },
    "aprire": {"part": "aperto"},
    "offrire": {"part": "offerto"},
    "chiedere": {"part": "chiesto"},
    "rispondere": {"part": "risposto"},
    "chiudere": {"part": "chiuso"},
    "decidere": {"part": "deciso"},
    "conoscere": {
        "part": "conosciuto",
        "pres": ("conosco", "conosci", "conosce", "conosciamo", "conoscete", "conoscono"),
        "cong_pres": ("conosca", "conosca", "conosca", "conosciamo", "conosciate", "conoscano"),
    },
    "piacere": {
        "aux": "essere",
        "part": "piaciuto",
        "pres": ("piaccio", "piaci", "piace", "piacciamo", "piacete", "piacciono"),
        "cong_pres": ("piaccia", "piaccia", "piaccia", "piacciamo", "piacciate", "piacciano"),
        "note": "الاستخدام الغالب: «mi piace» (بيعجبني) — الفاعل هو الحاجة اللي بتعجب.",
    },
    "tradurre": {
        "part": "tradotto",
        "pres": ("traduco", "traduci", "traduce", "traduciamo", "traducete", "traducono"),
        "impf_stem": "traduce",
        "fut_stem": "tradurr",
        "cong_pres": ("traduca", "traduca", "traduca", "traduciamo", "traduciate", "traducano"),
        "cong_impf": ("traducessi", "traducessi", "traducesse", "traducessimo",
                      "traduceste", "traducessero"),
        "imperativo": {"tu": "traduci", "lei": "traduca", "noi": "traduciamo",
                       "voi": "traducete", "loro": "traducano"},
    },
    "proporre": {
        "part": "proposto",
        "pres": ("propongo", "proponi", "propone", "proponiamo", "proponete", "propongono"),
        "impf_stem": "propone",
        "fut_stem": "proporr",
        "cong_pres": ("proponga", "proponga", "proponga", "proponiamo", "proponiate", "propongano"),
        "cong_impf": ("proponessi", "proponessi", "proponesse", "proponessimo",
                      "proponeste", "proponessero"),
    },
    "spegnere": {
        "part": "spento",
        "pres": ("spengo", "spegni", "spegne", "spegniamo", "spegnete", "spengono"),
        "cong_pres": ("spenga", "spenga", "spenga", "spegniamo", "spegniate", "spengano"),
    },
    "vincere": {
        "part": "vinto",
        "pres": ("vinco", "vinci", "vince", "vinciamo", "vincete", "vincono"),
        "cong_pres": ("vinca", "vinca", "vinca", "vinciamo", "vinciate", "vincano"),
    },
    "spendere": {"part": "speso"},
    "perdere": {"part": "perso"},
    "rompere": {"part": "rotto"},
    "succedere": {"aux": "essere", "part": "successo"},
    "sedere": {
        "part": "seduto",
        "pres": ("siedo", "siedi", "siede", "sediamo", "sedete", "siedono"),
        "cong_pres": ("sieda", "sieda", "sieda", "sediamo", "sediate", "siedano"),
    },
    "scegliere": {
        "part": "scelto",
        "pres": ("scelgo", "scegli", "sceglie", "scegliamo", "scegliete", "scelgono"),
        "cong_pres": ("scelga", "scelga", "scelga", "scegliamo", "scegliate", "scelgano"),
    },
    "togliere": {
        "part": "tolto",
        "pres": ("tolgo", "togli", "toglie", "togliamo", "togliete", "tolgono"),
        "cong_pres": ("tolga", "tolga", "tolga", "togliamo", "togliate", "tolgano"),
    },
    "cuocere": {
        "part": "cotto",
        "pres": ("cuocio", "cuoci", "cuoce", "cuociamo", "cuocete", "cuociono"),
        "cong_pres": ("cuocia", "cuocia", "cuocia", "cuociamo", "cuociate", "cuociano"),
    },
    "apparire": {
        "aux": "essere",
        "part": "apparso",
        "pres": ("appaio", "appari", "appare", "appariamo", "apparite", "appaiono"),
        "cong_pres": ("appaia", "appaia", "appaia", "appariamo", "appariate", "appaiano"),
    },
    "cogliere": {
        "part": "colto",
        "pres": ("colgo", "cogli", "coglie", "cogliamo", "cogliete", "colgono"),
        "cong_pres": ("colga", "colga", "colga", "cogliamo", "cogliate", "colgano"),
    },
}


class NotAVerb(ValueError):
    """المدخل مش فعل في المصدر."""


def normalize(verb) -> str:
    """تنضيف المدخل: حروف صغيرة، من غير مسافات أو علامات ترقيم."""
    text = str(verb or "").strip().lower()
    for junk in ("?", "!", ".", "،", ",", "«", "»", '"', "'"):
        text = text.replace(junk, "")
    return text.strip()


def conjugation_of(verb):
    """نوع التصريف: are / ere / ire / isc، أو None لو مش فعل في المصدر."""
    if not verb.endswith(("are", "ere", "ire", "arre", "orre", "urre")):
        return None
    # أفعال زي «ire» لوحدها أو حاجة قصيرة أوي مش أفعال حقيقية.
    if len(verb) < 4:
        return None
    if verb.endswith("ire") and verb in ISC_VERBS:
        return "isc"
    if verb.endswith(("arre", "orre", "urre")):
        # زي tradurre و proporre: عيلة التصريف التاني، وكلها شاذة وبنتكتب بالكامل.
        return "ere"
    return verb[-3:]


def _join(stem, ending, conj):
    """تجميع الجذع مع النهاية مع قواعد الكتابة (-care/-gare/-ciare/-giare)."""
    if conj == "are":
        if stem.endswith(("c", "g")) and ending[:1] in ("i", "e"):
            stem += "h"
        if stem.endswith("i") and ending[:1] == "i":
            stem = stem[:-1]
    return stem + ending


def _regular(verb, conj):
    """كل الصيغ بالقواعد بس (من غير جدول الشاذة) — للمقارنة وللأفعال المنتظمة."""
    stem = verb[:-3] if conj != "isc" else verb[:-3]
    if conj == "isc":
        stem = verb[:-3]
    out = {}
    out["presente"] = [_join(stem, end, conj) for end in PRES_ENDINGS[conj]]
    theme = IMPF_THEME[conj]
    base = stem if conj in ("are", "ere", "ire") else verb[:-3]
    out["imperfetto"] = [_join(base + theme, end, conj) for end in IMPF_ENDINGS]
    if conj == "are":
        if stem.endswith(("ci", "gi")):
            # mangiare -> mangerò (الـ i بتتشال قبل -er)
            fut_stem = stem[:-1] + "er"
        elif stem.endswith(("c", "g")):
            fut_stem = stem + "her"
        else:
            fut_stem = stem + "er"
    elif conj == "ere":
        fut_stem = stem + "er"
    else:
        fut_stem = stem + "ir"
    out["futuro"] = [fut_stem + end for end in FUT_ENDINGS]
    out["condizionale"] = [fut_stem + end for end in COND_ENDINGS]
    out["congiuntivo_presente"] = [
        _join(stem, end, conj) for end in CONG_PRES_ENDINGS[conj]
    ]
    out["congiuntivo_imperfetto"] = [
        _join(stem, end, conj) for end in CONG_IMPF_ENDINGS[conj]
    ]
    out["participio"] = _join(stem, PARTICIPLE[conj], conj)
    pres = out["presente"]
    cong = out["congiuntivo_presente"]
    out["imperativo"] = {
        # أمر المخاطب في -are هو تالت شخص مفرد (parla)، وفي التاني والتالت
        # زي تاني شخص (prendi، dormi، capisci).
        "tu": pres[2] if conj == "are" else pres[1],
        "lei": cong[2],
        "noi": pres[3],
        "voi": pres[4],
        "loro": cong[5],
    }
    return out


def _with_aux(aux, participle):
    """الماضي القريب: المساعد + اسم المفعول (مع تطابق النعت لو المساعد essere)."""
    if aux == "essere":
        stem = participle[:-1] if participle.endswith("o") else participle
        forms = []
        for base, tail in zip(
            ("sono", "sei", "è", "siamo", "siete", "sono"),
            (f"{stem}o/{stem}a", f"{stem}o/{stem}a", f"{stem}o/{stem}a",
             f"{stem}i", f"{stem}e", f"{stem}o/{stem}a"),
        ):
            forms.append(f"{base} {tail}")
        return forms
    return [f"{base} {participle}" for base in ("ho", "hai", "ha", "abbiamo", "avete", "hanno")]


def analyze(verb) -> dict:
    """كل حاجة عن الفعل: الصيغ، المساعد، والصيغ الشاذة.

    بيرفع NotAVerb لو المدخل مش فعل في المصدر.
    """
    clean = normalize(verb)
    conj = conjugation_of(clean)
    if conj is None:
        raise NotAVerb(clean)
    entry = VERBS.get(clean, {})
    regular = _regular(clean, conj)
    stem = clean[:-3]

    forms = {}
    forms["presente"] = list(entry.get("pres") or regular["presente"])
    if entry.get("impf"):
        forms["imperfetto"] = list(entry["impf"])
    elif entry.get("impf_stem"):
        forms["imperfetto"] = [entry["impf_stem"] + end for end in IMPF_FULL_ENDINGS]
    else:
        forms["imperfetto"] = list(regular["imperfetto"])
    fut_stem = entry.get("fut_stem")
    if fut_stem:
        forms["futuro"] = [fut_stem + end for end in FUT_ENDINGS]
        forms["condizionale"] = [fut_stem + end for end in COND_ENDINGS]
    else:
        forms["futuro"] = list(regular["futuro"])
        forms["condizionale"] = list(regular["condizionale"])
    forms["congiuntivo_presente"] = list(
        entry.get("cong_pres") or regular["congiuntivo_presente"]
    )
    forms["congiuntivo_imperfetto"] = list(
        entry.get("cong_impf") or regular["congiuntivo_imperfetto"]
    )
    # الأمر بيتحسب من الصيغ الفعلية (مش من القاعدة)، عشان rimanere تطلع rimanga
    # و morire تطلع muoia، وبعدها اللي في الجدول بيكسب.
    pres = forms["presente"]
    cong = forms["congiuntivo_presente"]
    imperativo = {
        "tu": pres[2] if conj == "are" else pres[1],
        "lei": cong[2],
        "noi": pres[3],
        "voi": pres[4],
        "loro": cong[5],
    }
    imperativo.update(entry.get("imperativo") or {})
    if entry.get("no_imperativo"):
        imperativo = {key: "—" for key in ("tu", "lei", "noi", "voi", "loro")}
    forms["imperativo"] = imperativo
    # جدول كامل لأي فعل صيغه كلها شاذة (زي tradurre).
    for tense, rows in (entry.get("forms") or {}).items():
        forms[tense] = list(rows) if tense != "imperativo" else dict(rows)

    aux = entry.get("aux") or ("essere" if clean in AUX_ESSERE else "avere")
    participle = entry.get("part") or regular["participio"]
    forms["passato_prossimo"] = _with_aux(aux, participle)

    irregular = [
        tense
        for tense in ("presente", "imperfetto", "futuro", "condizionale",
                      "congiuntivo_presente", "congiuntivo_imperfetto", "imperativo")
        if forms[tense] != regular[tense]
    ]
    if participle != regular["participio"]:
        irregular.append("participio")

    return {
        "verb": clean,
        "conj": conj,
        "aux": aux,
        "participle": participle,
        "forms": forms,
        "irregular": irregular,
        "regular": not irregular,
        "note": entry.get("note", ""),
        "known": clean in VERBS,
    }


def render(info) -> str:
    """نص عربي مرتب بيتعرض للمستخدم."""
    conj = info["conj"]
    kind = {"are": "-are", "ere": "-ere", "ire": "-ire", "isc": "-ire (نوع -isc-)"}[conj]
    head = f"🔤 تصريف «{info['verb']}» — {kind}"
    if info["regular"]:
        head += " · منتظم"
    else:
        head += " · شاذ"
    lines = [head]

    if info["irregular"]:
        names = {
            "presente": "المضارع",
            "imperfetto": "الماضي الناقص",
            "futuro": "المستقبل",
            "condizionale": "الشرطي",
            "congiuntivo_presente": "الشكية الحاضرة",
            "congiuntivo_imperfetto": "الشكية الماضية",
            "imperativo": "الأمر",
            "participio": "اسم المفعول",
        }
        lines.append(
            "⚠️ شاذ في: " + "، ".join(names.get(t, t) for t in info["irregular"])
        )
    lines.append("")
    for tense in TENSES:
        label = TENSE_LABELS[tense]
        mark = " ⚠️ شاذ" if tense in info["irregular"] else ""
        if tense == "passato_prossimo":
            aux = info["aux"]
            extra = " · المساعد: essere" if aux == "essere" else " · المساعد: avere"
            lines.append(f"{label}{extra}{mark}")
        else:
            lines.append(f"{label}{mark}")
        if tense == "imperativo":
            row = info["forms"]["imperativo"]
            if all(value == "—" for value in row.values()):
                lines.append("مالهاش أمر حقيقي (فعل ناقص).")
                lines.append("")
                continue
            lines.append(
                " | ".join(
                    f"{name} {row[key]}" for name, key in (
                        ("tu", "tu"), ("Lei", "lei"), ("noi", "noi"),
                        ("voi", "voi"), ("loro", "loro"),
                    )
                )
            )
            if conj == "are" and "imperativo" not in info["irregular"]:
                lines.append(f"(النفي: non {info['verb']})")
        else:
            for person, form in zip(PERSONS, info["forms"][tense]):
                lines.append(f"{person} {form}")
        if tense == "passato_prossimo" and info["aux"] == "essere":
            stem = info["participle"][:-1] if info["participle"].endswith("o") else info["participle"]
            lines.append(
                f"(مع essere النعت بيتطابق مع الفاعل: {stem}o / {stem}a / {stem}i / {stem}e)"
            )
        lines.append("")
    if info["note"]:
        lines.append(f"ملاحظة: {info['note']}")
    if not info["known"]:
        lines.append(
            "(الفعل ده مش في قاموس الشاذة عندي، فالصيغ دي محسوبة على القاعدة "
            "المنتظمة — لو طلع شاذ في حاجة قوللي وأنا أضيفه.)"
        )
    return "\n".join(lines).rstrip()


def conjugate(verb) -> str:
    """الواجهة اللي الأداة بتنادي عليها: نص عربي، ومفيش استثناء بيطلع للمستخدم."""
    try:
        info = analyze(verb)
    except NotAVerb:
        return (
            f"«{str(verb or '').strip()}» مش فعل في المصدر. "
            "قوللي الفعل زي ما هو في القاموس: parlare، prendere، capire، essere، andare."
        )
    return render(info)
