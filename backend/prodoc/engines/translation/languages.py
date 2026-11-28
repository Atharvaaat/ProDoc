"""Language names (for LLM prompts) and FLORES-200 codes (for NLLB). Keys are ISO 639-1/3 codes as
users type them ("fr", "hi", "zh", "pt-BR" → normalized to the primary subtag where needed)."""

# code → (English name, NLLB/FLORES-200 code)
LANGUAGES: dict[str, tuple[str, str]] = {
    "af": ("Afrikaans", "afr_Latn"), "am": ("Amharic", "amh_Ethi"), "ar": ("Arabic", "arb_Arab"),
    "as": ("Assamese", "asm_Beng"), "az": ("Azerbaijani", "azj_Latn"), "be": ("Belarusian", "bel_Cyrl"),
    "bg": ("Bulgarian", "bul_Cyrl"), "bn": ("Bengali", "ben_Beng"), "bs": ("Bosnian", "bos_Latn"),
    "ca": ("Catalan", "cat_Latn"), "cs": ("Czech", "ces_Latn"), "cy": ("Welsh", "cym_Latn"),
    "da": ("Danish", "dan_Latn"), "de": ("German", "deu_Latn"), "el": ("Greek", "ell_Grek"),
    "en": ("English", "eng_Latn"), "es": ("Spanish", "spa_Latn"), "et": ("Estonian", "est_Latn"),
    "eu": ("Basque", "eus_Latn"), "fa": ("Persian", "pes_Arab"), "fi": ("Finnish", "fin_Latn"),
    "fr": ("French", "fra_Latn"), "ga": ("Irish", "gle_Latn"), "gl": ("Galician", "glg_Latn"),
    "gu": ("Gujarati", "guj_Gujr"), "he": ("Hebrew", "heb_Hebr"), "hi": ("Hindi", "hin_Deva"),
    "hr": ("Croatian", "hrv_Latn"), "hu": ("Hungarian", "hun_Latn"), "hy": ("Armenian", "hye_Armn"),
    "id": ("Indonesian", "ind_Latn"), "is": ("Icelandic", "isl_Latn"), "it": ("Italian", "ita_Latn"),
    "ja": ("Japanese", "jpn_Jpan"), "ka": ("Georgian", "kat_Geor"), "kk": ("Kazakh", "kaz_Cyrl"),
    "km": ("Khmer", "khm_Khmr"), "kn": ("Kannada", "kan_Knda"), "ko": ("Korean", "kor_Hang"),
    "lo": ("Lao", "lao_Laoo"), "lt": ("Lithuanian", "lit_Latn"), "lv": ("Latvian", "lvs_Latn"),
    "mk": ("Macedonian", "mkd_Cyrl"), "ml": ("Malayalam", "mal_Mlym"), "mr": ("Marathi", "mar_Deva"),
    "ms": ("Malay", "zsm_Latn"), "my": ("Burmese", "mya_Mymr"), "ne": ("Nepali", "npi_Deva"),
    "nl": ("Dutch", "nld_Latn"), "no": ("Norwegian", "nob_Latn"), "or": ("Odia", "ory_Orya"),
    "pa": ("Punjabi", "pan_Guru"), "pl": ("Polish", "pol_Latn"), "pt": ("Portuguese", "por_Latn"),
    "ro": ("Romanian", "ron_Latn"), "ru": ("Russian", "rus_Cyrl"), "si": ("Sinhala", "sin_Sinh"),
    "sk": ("Slovak", "slk_Latn"), "sl": ("Slovenian", "slv_Latn"), "sq": ("Albanian", "als_Latn"),
    "sr": ("Serbian", "srp_Cyrl"), "sv": ("Swedish", "swe_Latn"), "sw": ("Swahili", "swh_Latn"),
    "ta": ("Tamil", "tam_Taml"), "te": ("Telugu", "tel_Telu"), "th": ("Thai", "tha_Thai"),
    "tl": ("Tagalog", "tgl_Latn"), "tr": ("Turkish", "tur_Latn"), "uk": ("Ukrainian", "ukr_Cyrl"),
    "ur": ("Urdu", "urd_Arab"), "uz": ("Uzbek", "uzn_Latn"), "vi": ("Vietnamese", "vie_Latn"),
    "zh": ("Chinese (Simplified)", "zho_Hans"), "zh-tw": ("Chinese (Traditional)", "zho_Hant"),
    "zh-hant": ("Chinese (Traditional)", "zho_Hant"), "zu": ("Zulu", "zul_Latn"),
}


def _key(code: str) -> str:
    c = code.strip().lower().replace("_", "-")
    if c in LANGUAGES:
        return c
    return c.split("-")[0]


def language_name(code: str) -> str:
    entry = LANGUAGES.get(_key(code))
    return f"{entry[0]} ({code})" if entry else code


def nllb_code(code: str) -> str | None:
    """ISO code → FLORES-200 code; FLORES codes (e.g. "fra_Latn") pass through."""
    if "_" in code and len(code.split("_")[-1]) == 4:
        return code
    entry = LANGUAGES.get(_key(code))
    return entry[1] if entry else None
