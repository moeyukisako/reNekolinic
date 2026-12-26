from app.shared.drug_search import drug_initials


def test_drug_initials_include_both_names_without_duplicates():
    assert drug_initials("云南白药", "云南白药") == "YNBY"
    assert drug_initials("盐酸舍曲林", "左洛复") == "YSSQL ZLF"
    assert drug_initials("阿莫西林", None) == "AMXL"
