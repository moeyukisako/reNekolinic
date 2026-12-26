from pypinyin import Style, lazy_pinyin


def drug_initials(generic_name: str, product_name: str | None) -> str:
    names = dict.fromkeys(name for name in (generic_name, product_name) if name)
    codes = ("".join(lazy_pinyin(name, style=Style.FIRST_LETTER)).upper() for name in names)
    return " ".join(dict.fromkeys(codes))[:50]
