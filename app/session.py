import httpx
import logging
try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/114.0"
]

def build_headers(li_at: str, jsessionid: str) -> dict:
    import random
    ua = random.choice(USER_AGENTS)
    cookie_str = f"li_at={li_at};"
    if jsessionid:
        cookie_str += f" JSESSIONID={jsessionid};"
    
    return {
        "cookie": cookie_str,
        "user-agent": ua,
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "accept-language": "en-US,en;q=0.9",
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "document",
        "sec-fetch-mode": "navigate",
        "sec-fetch-site": "none",
        "sec-fetch-user": "?1",
        "upgrade-insecure-requests": "1"
    }

async def fetch_with_httpx(url: str, li_at: str, jsessionid: str = None) -> str:
    headers = build_headers(li_at, jsessionid)
    async with httpx.AsyncClient(follow_redirects=True, timeout=10.0) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        return resp.text

async def fetch_with_playwright(url: str, li_at: str) -> str:
    if not PLAYWRIGHT_AVAILABLE:
        logger.error("Playwright fallback disabled due to Python environment DLL issues.")
        return ""
        
    logger.info("Falling back to playwright...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context()
        await ctx.add_cookies([
            {"name": "li_at", "value": li_at, "domain": ".linkedin.com", "path": "/"}
        ])
        page = await ctx.new_page()
        # Wait for either network idle or timeout to get most rendered content
        try:
            await page.goto(url, wait_until="networkidle", timeout=15000)
        except Exception as e:
            logger.warning(f"Playwright navigation timeout/error: {e}")
        content = await page.content()
        await browser.close()
        return content

async def fetch_html(url: str, li_at: str, jsessionid: str = None) -> str:
    try:
        html = await fetch_with_httpx(url, li_at, jsessionid)
        logger.info(f"httpx fetched {len(html)} bytes")
        # Check if auth wall or challenge page
        if "authwall" in html.lower() or "challenge" in html.lower() or "data-searchbar-type" not in html:
            logger.warning(f"LinkedIn rejected httpx (authwall/challenge detected). Snippet: {html[:200]}")
            # Let's fallback
            html = await fetch_with_playwright(url, li_at)    
        return html
    except Exception as e:
        logger.error(f"Httpx failed: {e}. Falling back to playwright.")
        return await fetch_with_playwright(url, li_at)

