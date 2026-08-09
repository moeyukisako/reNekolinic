"""Import the supplied ICD-10 workbook into the single icd_codes table.

Example: python scripts/import_icd10.py --file 202006071591510274566155.xlsx --version 2020
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

from openpyxl import load_workbook
from pypinyin import lazy_pinyin, Style
from sqlalchemy.dialects.postgresql import insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.infrastructure.database.models import IcdCode
from app.infrastructure.database.session import SessionLocal


def pinyin_fields(name: str) -> tuple[str, str]:
    syllables = lazy_pinyin(name, style=Style.NORMAL, errors="ignore")
    full = " ".join(syllables)
    code = "".join(part[0].upper() for part in syllables if part)
    return full, code


def read_rows(path: Path, version: str) -> list[dict[str, str]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook["总表"]
    headers = [str(value or "").strip() for value in next(sheet.iter_rows(values_only=True))]
    code_key = next((key for key in headers if key in {"疾病编码", "疾病代码", "编码"}), None)
    name_key = next((key for key in headers if key in {"疾病名称", "疾病名称（中文）", "名称"}), None)
    if not code_key or not name_key:
        raise ValueError("The workbook must contain 疾病编码 and 疾病名称 columns in 总表")
    code_index, name_index = headers.index(code_key), headers.index(name_key)
    rows: dict[str, dict[str, str]] = {}
    for values in sheet.iter_rows(values_only=True):
        code = str(values[code_index] or "").strip().upper()
        name = str(values[name_index] or "").strip()
        if not code or not name or not re.match(r"^[A-Z][0-9]{2}(?:\.[0-9A-Z]{3,})$", code):
            continue
        pinyin_name, pinyin_code = pinyin_fields(name)
        rows[code] = {"code": code, "disease_name": name, "pinyin_name": pinyin_name, "pinyin_code": pinyin_code, "source_version": version, "is_active": True}
    return list(rows.values())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--version", default="2020")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    rows = read_rows(args.file, args.version)
    digest = hashlib.sha256(args.file.read_bytes()).hexdigest()
    print(f"file_sha256={digest} rows={len(rows)}")
    if args.dry_run or not rows:
        return
    with SessionLocal() as session:
        for offset in range(0, len(rows), 500):
            statement = insert(IcdCode).values(rows[offset:offset + 500])
            statement = statement.on_conflict_do_update(index_elements=[IcdCode.code], set_={"disease_name": statement.excluded.disease_name, "pinyin_name": statement.excluded.pinyin_name, "pinyin_code": statement.excluded.pinyin_code, "source_version": statement.excluded.source_version, "is_active": True})
            session.execute(statement)
        session.commit()
    print(f"imported={len(rows)}")


if __name__ == "__main__":
    main()
