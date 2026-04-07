import re
import json
import base64
from bs4 import BeautifulSoup
from typing import Dict, Any, List
from urllib.parse import unquote

def concat_hidden_spans(soup: BeautifulSoup, selector: str) -> str:
    """Join ALL text nodes inside a container regardless of display."""
    container = soup.select_one(selector)
    if not container: return ""
    return "".join(t.get_text() for t in container.find_all(True)).strip()

def decode_tel_uris(html: str) -> List[str]:
    return [unquote(m) for m in re.findall(r'href="(tel:[^"]+)"', html)]

def try_decode_data_attrs(soup: BeautifulSoup) -> List[str]:
    results = []
    # Sometimes it's data-email, sometimes data-email-encoded or similar
    for tag in soup.find_all(lambda t: any(k.startswith('data-email') for k in t.attrs)):
        for k in t.attrs:
            if k.startswith('data-email'):
                raw = t.attrs[k]
                for decoder in [
                    lambda x: x,
                    lambda x: base64.b64decode(x).decode('utf-8'),
                    lambda x: x.encode('utf-8').decode('rot_13')
                ]:
                    try:
                        results.append(decoder(raw))
                        break
                    except:
                        pass
    return results

def parse_voyager_blob(blob: Dict) -> Dict[str, Any]:
    # This is a highly varied JSON tree depending on profile structure.
    # We recursively search for email and phone fields in the dict.
    result = {}
    
    def extract_text(val):
        if isinstance(val, str):
            val_clean = val.strip()
            if val_clean == "string" or val_clean == "boolean":
                return ""
            return val_clean
        if isinstance(val, dict):
            if "localized" in val and isinstance(val["localized"], dict) and val["localized"]:
                return list(val["localized"].values())[0]
            if "text" in val and isinstance(val["text"], str):
                return val["text"]
        return ""

    def search_dict(d):
        if isinstance(d, dict):
            # Exclude metadata definitions
            if d.get("type") == "string" or d.get("type") == "boolean":
                return

            # Check common keys
            if "emailAddress" in d and isinstance(d["emailAddress"], str) and "@" in d["emailAddress"]:
                result["work_email"] = d["emailAddress"] # Or personal
                
            if "phoneNumber" in d and d["phoneNumber"]:
                if isinstance(d["phoneNumber"], dict) and "number" in d["phoneNumber"]:
                    result["phone"] = d["phoneNumber"]["number"]
                elif isinstance(d["phoneNumber"], str):
                    result["phone"] = d["phoneNumber"]
                    
            if "firstName" in d and "lastName" in d:
                fn = extract_text(d["firstName"])
                ln = extract_text(d["lastName"])
                if fn and ln:
                    if "name" not in result or len(result["name"]) < 3:
                        result["name"] = f"{fn} {ln}".strip()
            
            if "locationName" in d:
                loc_name = extract_text(d["locationName"])
                if loc_name:
                    result["location"] = loc_name
            
            for v in d.values():
                search_dict(v)
        elif isinstance(d, list):
            for item in d:
                search_dict(item)
                
    search_dict(blob)
    return result

import logging
logger = logging.getLogger(__name__)

def extract_static(html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    result = {}
    source = {}

    # 1. Stable DOM Anchor Points (Highest Priority because of SPA stale state)
    try:
        if "name" not in result:
            # The <h1> tag generally has the active profile name
            h1 = soup.find('h1')
            if h1:
                result["name"] = h1.get_text(strip=True)
                source["name"] = "dom_h1"

        headline_div = soup.find('div', {'data-generated-suggestion-target': True})
        if headline_div:
            result["headline"] = headline_div.get_text(strip=True)
            source["headline"] = "dom_suggestion_target"

        loc_span = soup.find('span', class_='text-body-small inline t-black--light break-words')
        if loc_span:
            result["location"] = loc_span.get_text(strip=True)
            source["location"] = "dom_location"

        about_div = soup.find('div', {'data-generated-suggestion-target': 'eml-intro'})
        if about_div:
            result["about"] = about_div.get_text(strip=True)
            source["about"] = "dom_eml_intro"

        company_elem = soup.select_one('span[data-field="company"]') or soup.find(lambda tag: tag.name and tag.has_attr("aria-label") and "Current company" in tag["aria-label"])
        if company_elem:
            text = company_elem.get_text(strip=True)
            if "Current company" in text:
                text = text.replace("Current company", "").strip()
            result["current_company"] = text
            source["current_company"] = "dom_company"

        jobs = soup.select('section:has(#experience) li.artdeco-list__item')
        if jobs:
            result["experience"] = [job.get_text(separator=' ', strip=True)[:200] for job in jobs]
            source["experience"] = "dom_section_experience"
        
        # If still no company, use the first experience job
        if "current_company" not in result and jobs:
            job_text = jobs[0].get_text(separator=' ', strip=True)
            if " at " in job_text.lower():
                result["current_company"] = job_text.lower().split(" at ", 1)[1].split()[0].title()
                source["current_company"] = "inferred_from_experience"

    except Exception as e:
        logger.error(f"Error extracting DOM anchors: {e}")

    # 2. JSON-LD
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string)
            if data.get("@type") == "Person":
                if data.get("name") and "name" not in result:
                    result["name"] = data.get("name")
                    source["name"] = "json_ld"
                if data.get("email") and "work_email" not in result:
                    result["work_email"] = data.get("email")
                    source["work_email"] = "json_ld"
        except Exception as e:
            logger.error(f"Error parsing JSON-LD: {e}")

    # 3. Voyager blob (Fallback for deeply hydrated state)
    code_blocks = soup.find_all("code", {"id": re.compile(r".*bpr-guid.*")})
    logger.info(f"Found {len(code_blocks)} voyager bpr-guid blocks.")
    for code_block in code_blocks:
        try:
            raw = json.loads(code_block.string or "{}")
            voyager_data = parse_voyager_blob(raw)
            for k, v in voyager_data.items():
                if k not in result and v:
                    result[k] = v
                    source[k] = "voyager"
        except Exception as e:
            logger.error(f"Error parsing voyager blob {code_block.get('id')}: {e}")

    # 3. Hidden elements and encoded data
    decoded_emails = try_decode_data_attrs(soup)
    for de in decoded_emails:
        if "@" in de and "work_email" not in result:
            result["work_email"] = de
            source["work_email"] = "data_attr_decode"
            break

    decoded_phones = decode_tel_uris(html)
    if decoded_phones and "phone" not in result:
        result["phone"] = decoded_phones[0].replace("tel:", "")
        source["phone"] = "tel_uri_decode"

    # 4. Regex fallback (only if missing)
    # Ignore common image extensions
    emails = re.findall(r"(?:[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.(?!png|jpg|jpeg|gif|svg|webp)[a-zA-Z]{2,})", html, re.IGNORECASE)
    
    if emails and "work_email" not in result:
        # Filter out random css assets or javascript identifiers
        valid_emails = [e for e in emails if "linkedin.com" not in e and not e.startswith("urn:li")]
        if valid_emails:
            result["work_email"] = valid_emails[0]
            source["work_email"] = "regex"

    return {"data": result, "source": source}

def extract_contact_info_json(raw_json: str, result: Dict, source: Dict):
    try:
        data = json.loads(raw_json)
        
        def recursive_search(d):
            if isinstance(d, dict):
                if "emailAddress" in d and isinstance(d["emailAddress"], str) and "@" in d["emailAddress"]:
                    result["work_email"] = d["emailAddress"]
                    result["personal_email"] = d["emailAddress"]
                    source["work_email"] = "voyager_api_direct"
                    source["personal_email"] = "voyager_api_direct"
                
                if "phoneNumbers" in d and isinstance(d["phoneNumbers"], list) and len(d["phoneNumbers"]) > 0:
                    for p in d["phoneNumbers"]:
                        if isinstance(p, dict) and "number" in p:
                            result["phone"] = p["number"]
                            source["phone"] = "voyager_api_direct"
                            break
                            
                # Fallback to single phoneNumber object just in case
                if "phoneNumber" in d and isinstance(d["phoneNumber"], dict) and "number" in d["phoneNumber"]:
                    result["phone"] = d["phoneNumber"]["number"]
                    source["phone"] = "voyager_api_direct"
                    
                for v in d.values():
                    recursive_search(v)
            elif isinstance(d, list):
                for item in d:
                    recursive_search(item)
                    
        recursive_search(data)
                
    except Exception as e:
        logger.error(f"Contact Info parsing error: {e}")
