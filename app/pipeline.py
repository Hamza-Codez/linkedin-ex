from app.models import ScrapeRequest, ProfileResult
from app.session import fetch_html
from app.parser import extract_static
from app.contact_enricher import normalize_phone, EnrichmentService
import re
import logging

logger = logging.getLogger(__name__)

async def run_full_pipeline(req: ScrapeRequest) -> ProfileResult:
    # 1. Fetch HTML (either from request or live)
    if req.html:
        html = req.html
    else:
        html = await fetch_html(req.profile_url, req.li_at_cookie, req.jsessionid)
    
    # 2. Parse (Static extraction from DOM/JSON-LD/Voyager)
    parsed = extract_static(html)
    data = parsed.get("data", {})
    source_map = parsed.get("source", {})
    
    # 2.5 Extract direct Contact Info JSON if explicitly retrieved by extension
    if getattr(req, "contact_info", None):
        from app.parser import extract_contact_info_json
        extract_contact_info_json(req.contact_info, data, source_map)
        
    confidence_map = {}
    
    # 3. Initial Confidence Scoring
    for field, src in source_map.items():
        if src in ("voyager", "json_ld", "voyager_api_direct"):
            confidence_map[field] = 100
        elif src == "data_attr_decode":
            confidence_map[field] = 95
        elif src == "regex":
            confidence_map[field] = 60
        else:
            confidence_map[field] = 50

    # Normalize phone if found
    if data.get("phone"):
        data["phone"] = normalize_phone(data["phone"])
        
    # 4. Multi-Stage Genuine Enrichment (Phase 2)
    work_email = data.get("work_email")
    phone = data.get("phone")
    name = data.get("name")
    company = data.get("current_company", "")
    location = data.get("location", "")
    
    enricher = EnrichmentService()
    
    # Check if we need to discover email
    if not work_email:
        logger.info(f"Attempting genuine email discovery for {name} at {company}")
        discovery = await enricher.discover_professional_email(name, company)
        
        if discovery:
            work_email = discovery["email"]
            source_map["work_email"] = discovery["source"]
            confidence_map["work_email"] = discovery["confidence"]
        else:
            # Fallback to pattern prediction (Genuine Model)
            username = ""
            m = re.search(r'/in/([^/?#]+)', req.profile_url)
            if m:
                username = m.group(1)
            
            fallback = enricher.predict_fallback(name, company, location, username)
            work_email = fallback["work_email"]
            source_map["work_email"] = fallback["source"]
            confidence_map["work_email"] = fallback["confidence"]
            
    # Check if we need to discover phone (we currently only have prediction for phone in genuine build)
    if not phone:
        # If email fallback wasn't already called, call it for phone
        username = ""
        m = re.search(r'/in/([^/?#]+)', req.profile_url)
        if m:
            username = m.group(1)
            
        fallback = enricher.predict_fallback(name, company, location, username)
        phone = fallback["phone"]
        source_map["phone"] = fallback["source"]
        confidence_map["phone"] = fallback["confidence"]

    # Finalize Profile Result
    return ProfileResult(
        name=name,
        headline=data.get("headline"),
        about=data.get("about"),
        current_company=company,
        location=location,
        experience=data.get("experience", []),
        work_email=work_email,
        personal_email=data.get("personal_email"),
        phone=phone,
        confidence=confidence_map,
        source=source_map
    )
