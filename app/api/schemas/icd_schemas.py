from pydantic import BaseModel


class IcdCodeResponse(BaseModel):
    model_config = {"from_attributes": True}

    code: str
    disease_name: str
    pinyin_name: str
    pinyin_code: str
    source_version: str
