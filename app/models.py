from pydantic import BaseModel, Field
from typing import Optional, Dict

class ScrapeRequest(BaseModel):
    profile_url: str
    li_at_cookie: str
    jsessionid: Optional[str] = None
    html: Optional[str] = None
    contact_info: Optional[str] = None

class ProfileResult(BaseModel):
    name: Optional[str] = None
    headline: Optional[str] = None
    about: Optional[str] = None
    current_company: Optional[str] = None
    location: Optional[str] = None
    experience: list[str] = Field(default_factory=list)
    work_email: Optional[str] = None
    personal_email: Optional[str] = None
    phone: Optional[str] = None
    confidence: Dict[str, int] = Field(default_factory=dict)
    source: Dict[str, str] = Field(default_factory=dict)
