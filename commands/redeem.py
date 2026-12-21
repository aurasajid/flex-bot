"""
Garena UID lookup and voucher redemption with DataDome handling
FIXED VERSION - Single browser profile per complete flow
"""

import asyncio
import re
import random
import json
import time
import logging
from datetime import datetime
from typing import Optional, Dict, List, Tuple
from collections import OrderedDict
import urllib.parse

from config.settings import get_settings
from services.runtime import runtime
from firestoredb import (
    add_invoice_ids, 
    get_invoice_ids, 
    delete_invoice_id,
    count_invoice_ids,
    is_regular_user
)

def _dev_credit() -> str:
    return get_settings().developer_credit

# Try to import curl_cffi for TLS fingerprinting; fall back to httpx if absent
try:
    from curl_cffi.requests import AsyncSession
    USE_CURL_CFFI = True
except ImportError:
    import httpx
    USE_CURL_CFFI = False

    class AsyncSession:  # type: ignore[no-redef]
        """Lightweight httpx fallback when curl_cffi is not installed."""

        def __init__(self) -> None:
            self.proxies: Optional[Dict[str, str]] = None
            self._client: Optional[httpx.AsyncClient] = None

        def _ensure_client(self, verify: bool = False) -> httpx.AsyncClient:
            if self._client is None or self._client.is_closed:
                proxy_url = None
                if self.proxies:
                    proxy_url = self.proxies.get("https") or self.proxies.get("http")
                self._client = httpx.AsyncClient(
                    verify=verify,
                    proxy=proxy_url,
                    follow_redirects=False,
                )
            return self._client

        async def get(self, url: str, **kwargs):
            kwargs.pop("impersonate", None)
            kwargs.pop("proxies", None)
            verify = kwargs.pop("verify", False)
            follow = kwargs.pop("allow_redirects", False)
            client = self._ensure_client(verify=verify)
            return await client.get(url, follow_redirects=follow, **kwargs)

        async def post(self, url: str, **kwargs):
            kwargs.pop("impersonate", None)
            kwargs.pop("proxies", None)
            verify = kwargs.pop("verify", False)
            follow = kwargs.pop("allow_redirects", False)
            client = self._ensure_client(verify=verify)
            return await client.post(url, follow_redirects=follow, **kwargs)

        async def close(self) -> None:
            if self._client is not None and not self._client.is_closed:
                await self._client.aclose()
                self._client = None

logger = logging.getLogger(__name__)

async def human_delay(min_ms: int = 0, max_ms: int = 0):
    """Mimic human behavior with realistic delays"""
    # ⚡ DISABLED DELAYS - Set to 0 for fast processing
    return  # Skip all delays
    
    # Original code (now disabled):
    # base_delay = random.uniform(min_ms, max_ms) / 1000.0
    # await asyncio.sleep(base_delay)

# Global state
COOKIE_GENERATOR_TASK = None
PROXY_LIST = []
PROXY_LIST_UNIPIN = []  
CURRENT_PROXY_INDEX = 0
CURRENT_PROXY_INDEX_UNIPIN = 0
REQUEST_STATS = {
    'success': 0,
    'failed': 0,
    'total': 0
}
COOKIE_CONFIG = {
    'enabled': True,
    'max_pool_size': 100,
    'min_pool_size': 50,
    'generation_batch': 10
}
# ⚡ NEW: Batch processing configuration
BATCH_CONFIG = {
    'enable_delays': False,  # False = no delays (FAST)
    'parallel_processing': True,  # True = parallel processing
    'max_concurrent': 5  # Process 5 vouchers at same time
}
BROWSER_PROFILES = [
    {
        'name': 'Samsung_Galaxy_S21',
        'user_agent': 'Mozilla/5.0 (Linux; Android 13; SM-G998B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
        'sec_ch_ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
        'sec_ch_ua_mobile': '?1',
        'sec_ch_ua_platform': '"Android"',
    },
    {
        'name': 'Samsung_Galaxy_S22',
        'user_agent': 'Mozilla/5.0 (Linux; Android 13; SM-S901B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
        'sec_ch_ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
        'sec_ch_ua_mobile': '?1',
        'sec_ch_ua_platform': '"Android"',
    },
    {
        'name': 'Xiaomi_13',
        'user_agent': 'Mozilla/5.0 (Linux; Android 13; 2211133C) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
        'sec_ch_ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
        'sec_ch_ua_mobile': '?1',
        'sec_ch_ua_platform': '"Android"',
    },
]
# ============================================================================
# USER SESSION MANAGEMENT - PREVENTS ORDER MIXING
# ============================================================================
import threading
from dataclasses import dataclass, field
from typing import Optional
import uuid

@dataclass
class UserSession:
    """Isolated session per user request"""
    user_id: int
    request_id: str
    session_key: Optional[str] = None
    datadome_cookie: Optional[str] = None
    csrf_token: Optional[str] = None
    profile: Optional[Dict] = None
    created_at: float = field(default_factory=time.time)
    http_session: Optional[AsyncSession] = None  # ⭐ ADD THIS
    http_session_unipin: Optional[AsyncSession] = None  # ⭐ ADD THIS

# Thread-safe user session storage
USER_SESSIONS_LOCK = threading.Lock()
USER_SESSIONS: Dict[str, UserSession] = {}

def create_user_session(user_id: int) -> UserSession:
    """Create isolated session for user request"""
    request_id = f"{user_id}_{uuid.uuid4().hex[:8]}"
    
    with USER_SESSIONS_LOCK:
        session = UserSession(
            user_id=user_id,
            request_id=request_id,
            profile=get_browser_profile()  # Each user gets own profile
        )
        USER_SESSIONS[request_id] = session
        
    logger.info(f"✅ Created session {request_id} for user {user_id}")
    return session

def cleanup_user_session(request_id: str):
    """Cleanup user session after completion"""
    with USER_SESSIONS_LOCK:
        if request_id in USER_SESSIONS:
            del USER_SESSIONS[request_id]
            logger.info(f"🧹 Cleaned up session {request_id}")

# ============================================================================
# THREAD-SAFE COOKIE POOL - PREVENTS RACE CONDITIONS
# ============================================================================
class ThreadSafeCookiePool:
    """Thread-safe cookie pool to prevent multiple users grabbing same cookie"""
    
    def __init__(self):
        self._lock = asyncio.Lock()
    
    async def acquire_cookie(self, user_id: int) -> Optional[str]:
        """Acquire cookie with lock - prevents race conditions"""
        async with self._lock:
            cookies = get_invoice_ids()
            if not cookies:
                logger.warning(f"❌ No cookies available for user {user_id}")
                return None
            
            cookie = cookies[0]
            delete_invoice_id(cookie)
            logger.info(f"🍪 User {user_id} acquired cookie: {cookie[:20]}...")
            return cookie
    
    async def get_pool_size(self) -> int:
        """Thread-safe pool size check"""
        async with self._lock:
            return count_invoice_ids()

# Global cookie pool instance
COOKIE_POOL = ThreadSafeCookiePool()

# Product mapping based on voucher serial pattern
PRODUCT_MAPPING = {
    'BDMB-T-S': '20UC/25 Diamond',
    'UPBD-Q-S': '20UC/25 Diamond',
    'BDMB-U-S': '36UC/50 Diamond',
    'UPBD-R-S': '36UC/50 Diamond',
    'BDMB-J-S': '80UC/115 Diamond',
    'UPBD-G-S': '80UC/115 Diamond',
    'BDMB-I-S': '160UC/240 Diamond',
    'UPBD-F-S': '160UC/240 Diamond',
    'BDMB-Q-S': '161UC/Weekly',
    'UPBD-N-S': '161UC/Weekly',
    'BDMB-K-S': '405UC/610 Diamond',
    'UPBD-H-S': '405UC/610 Diamond',
    'BDMB-S-S': '800UC/Monthly',
    'UPBD-P-S': '800UC/Monthly',
    'BDMB-L-S': '810UC/1240 Diamond',
    'UPBD-I-S': '810UC/1240 Diamond',
    'BDMB-M-S': '1625UC/2530 Diamond',
    'UPBD-J-S': '1625UC/2530 Diamond',
    'UPBD-7-S': '2000UC/Wallet Loadable UC',
}

# Denomination mapping based on voucher serial pattern
DENOMINATION_MAPPING = {
    'BDMB-T-S': {"name":"25 Diamond","amount":"20","amount_uc":"20","amount_up":20},
    'UPBD-Q-S': {"name":"25 Diamond","amount":"20","amount_uc":"20","amount_up":20},
    'BDMB-U-S': {"name":"50 Diamond","amount":"36","amount_uc":"36","amount_up":36},
    'UPBD-R-S': {"name":"50 Diamond","amount":"36","amount_uc":"36","amount_up":36},
    'BDMB-J-S': {"name":"115 Diamond","amount":"80","amount_uc":"80","amount_up":80},
    'UPBD-G-S': {"name":"115 Diamond","amount":"80","amount_uc":"80","amount_up":80},
    'BDMB-I-S': {"name":"240 Diamond","amount":"160","amount_uc":"160","amount_up":160},
    'UPBD-F-S': {"name":"240 Diamond","amount":"160","amount_uc":"160","amount_up":160},
    'BDMB-Q-S': {"name":"Weekly Membership","amount":"161","amount_uc":"161","amount_up":161},
    'UPBD-N-S': {"name":"Weekly Membership","amount":"161","amount_uc":"161","amount_up":161},
    'BDMB-K-S': {"name":"610 Diamond","amount":"405","amount_uc":"405","amount_up":405},
    'UPBD-H-S': {"name":"610 Diamond","amount":"405","amount_uc":"405","amount_up":405},
    'BDMB-S-S': {"name":"Monthly Membership","amount":"800","amount_uc":"800","amount_up":800},
    'UPBD-P-S': {"name":"Monthly Membership","amount":"800","amount_uc":"800","amount_up":800},
    'BDMB-L-S': {"name":"1240 Diamond","amount":"810","amount_uc":"810","amount_up":810},
    'UPBD-I-S': {"name":"1240 Diamond","amount":"810","amount_uc":"810","amount_up":810},
    'BDMB-M-S': {"name":"2530 Diamond","amount":"1625","amount_uc":"1625","amount_up":1625},
    'UPBD-J-S': {"name":"2530 Diamond","amount":"1625","amount_uc":"1625","amount_up":1625},
    'UPBD-7-S': {"name":"2000UC Wallet Loadable","amount":"2000","amount_uc":"2000","amount_up":2000},
}

# Endpoint mapping based on serial prefix
VOUCHER_ENDPOINT_MAP = {
    'BDMB': '659',
    'UPBD': '670'
}

def generate_curl_command(url: str, headers: OrderedDict, form_data: str) -> str:
    """Generate curl command for debugging"""
    curl_parts = [f"curl '{url}' \\"]
    
    # Add headers
    for key, value in headers.items():
        # Escape single quotes in header values
        escaped_value = value.replace("'", "'\\''")
        curl_parts.append(f"  -H '{key}: {escaped_value}' \\")
    
    # Add form data
    curl_parts.append(f"  --data-raw '{form_data}' \\")
    curl_parts.append("  --compressed")
    
    return '\n'.join(curl_parts)
    
def parse_voucher_input(text: str) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    """
    Parse voucher input with ULTIMATE ROBUSTNESS
    
    Handles ALL formats including Telegram formatting:
    ✅ Plain text
    ✅ Code blocks (```...```)
    ✅ Inline code (`...`)
    ✅ Multiple lines
    ✅ All on one line
    ✅ Mixed spacing/tabs/newlines
    ✅ Copy-pasted from Telegram
    ✅ Unicode quotes, dashes, spaces
    
    Returns: (uid, [(serial, pin), ...])
    """
    if not text:
        return None
    
    # ========================================================================
    # STEP 1: AGGRESSIVE CLEANUP - Remove Telegram formatting artifacts
    # ========================================================================
    
    # Remove code block markers (``` or ` ` `)
    text = re.sub(r'```[a-z]*\n?', '', text)  # Remove ```python, ```text, etc.
    text = re.sub(r'```', '', text)  # Remove remaining ```
    
    # Remove inline code markers (`)
    text = text.replace('`', '')
    
    # Remove markdown formatting
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)  # **bold**
    text = re.sub(r'__([^_]+)__', r'\1', text)      # __italic__
    text = re.sub(r'\*([^*]+)\*', r'\1', text)      # *italic*
    text = re.sub(r'_([^_]+)_', r'\1', text)        # _italic_
    
    # Normalize unicode characters that look like ASCII
    # Unicode dashes → ASCII dash
    text = text.replace('–', '-').replace('—', '-').replace('−', '-')
    
    # Unicode spaces → ASCII space
    text = text.replace('\u00a0', ' ')  # Non-breaking space
    text = text.replace('\u2003', ' ')  # Em space
    text = text.replace('\u2002', ' ')  # En space
    text = text.replace('\u2009', ' ')  # Thin space
    
    # Remove any other invisible/control characters
    text = ''.join(char for char in text if char.isprintable() or char in ['\n', '\r', '\t', ' '])
    
    # Normalize all whitespace to spaces and newlines only
    text = re.sub(r'[\t\r]+', ' ', text)  # Tabs/CR → space
    text = re.sub(r' +', ' ', text)       # Multiple spaces → single space
    text = re.sub(r'\n+', '\n', text)     # Multiple newlines → single newline
    
    # Strip leading/trailing whitespace
    text = text.strip()
    
    if not text:
        logger.warning("Input is empty after cleanup")
        return None
    
    logger.info(f"🧹 Cleaned input: {text[:100]}...")
    
    # ========================================================================
    # STEP 2: SMART EXTRACTION - Handle any structure
    # ========================================================================
    
    # Create a continuous string by removing ALL whitespace
    # This lets us find patterns regardless of formatting
    continuous = re.sub(r'\s+', '', text)
    
    logger.info(f"🔍 Continuous string: {continuous[:100]}...")
    
    # ========================================================================
    # STEP 3: EXTRACT UID (first occurrence of 6-15 digits)
    # ========================================================================
    
    uid_match = re.search(r'(\d{6,15})', continuous)
    
    if not uid_match:
        logger.warning(f"No valid UID found (6-15 digits)")
        return None
    
    uid = uid_match.group(1)
    logger.info(f"✅ Detected UID: {uid}")
    
    # Remove UID from continuous string
    uid_pos = continuous.find(uid)
    remaining = continuous[uid_pos + len(uid):]
    
    logger.info(f"🔍 Remaining after UID: {remaining[:100]}...")
    
    # ========================================================================
    # STEP 4: EXTRACT ALL SERIAL + PIN PAIRS
    # ========================================================================
    
    vouchers = []
    
    # Pattern for serial: XXXX-X-X-XXXXXXXX
    # 4 uppercase letters, dash, 1 letter, dash, 1 letter, dash, 8 digits
    serial_pattern = r'([A-Z]{4}-[A-Z]-[A-Z]-\d{8})'
    
    # Find all serials in remaining string
    serial_matches = list(re.finditer(serial_pattern, remaining))
    
    if not serial_matches:
        logger.warning(f"No valid serials found. Remaining: {remaining[:100]}")
        return None
    
    logger.info(f"🔍 Found {len(serial_matches)} serial(s)")
    
    # For each serial, extract the following 16 digits (PIN)
    for idx, match in enumerate(serial_matches):
        serial = match.group(1)
        serial_end_pos = match.end()
        
        # Look for 16 digits after this serial
        after_serial = remaining[serial_end_pos:]
        
        # Extract all digits (remove any non-digit characters)
        pin_digits = re.sub(r'[^0-9]', '', after_serial)
        
        # Check if we have at least 16 digits
        if len(pin_digits) < 16:
            logger.warning(f"Serial {serial}: Insufficient PIN digits (found {len(pin_digits)})")
            
            # Try to be helpful - show what we found
            if len(pin_digits) > 0:
                logger.warning(f"  Found digits: {pin_digits}")
            
            continue
        
        # Take first 16 digits as PIN
        pin_digits = pin_digits[:16]
        
        # Format PIN as XXXX-XXXX-XXXX-XXXX
        pin = f"{pin_digits[0:4]}-{pin_digits[4:8]}-{pin_digits[8:12]}-{pin_digits[12:16]}"
        
        vouchers.append((serial, pin))
        logger.info(f"✅ Voucher {len(vouchers)}: {serial} {pin}")
        
        # Remove matched pair from remaining to prevent re-matching
        # Remove serial + the 16 digits we used
        pattern_to_remove = serial + '.*?' + pin_digits
        remaining = re.sub(pattern_to_remove, '', remaining, count=1)
    
    # ========================================================================
    # STEP 5: VALIDATION
    # ========================================================================
    
    if not vouchers:
        logger.warning("No valid serial+PIN pairs extracted")
        logger.warning(f"Original input: {text[:200]}")
        return None
    
    logger.info(f"✅ Successfully parsed: UID={uid}, {len(vouchers)} voucher(s)")
    
    return (uid, vouchers)
    
def get_product_name(serial: str) -> str:
    """Get product name from serial pattern (first 9 chars)"""
    pattern = serial[:9] if len(serial) >= 9 else serial
    pattern = pattern.rstrip('-')
    return PRODUCT_MAPPING.get(pattern, 'Unknown Product')

def get_denomination(serial: str) -> Optional[Dict]:
    """Get denomination data from serial pattern (first 9 chars, excluding last dash if present)"""
    # Extract first 9 characters
    pattern = serial[:9] if len(serial) >= 9 else serial
    
    # Remove trailing dash if present (e.g., "BDMB-T-S-" becomes "BDMB-T-S")
    pattern = pattern.rstrip('-')
    
    logger.info(f"🔍 Looking up denomination for pattern: {pattern}")
    
    denomination = DENOMINATION_MAPPING.get(pattern)
    
    if denomination:
        logger.info(f"✅ Found denomination: {denomination['name']}")
    else:
        logger.error(f"❌ No denomination mapping for pattern: {pattern}")
    
    return denomination
    
# Thread-safe proxy rotation
import threading
_proxy_index_lock = threading.Lock()
_proxy_index_lock_unipin = threading.Lock()  # ⭐ NEW

def rotate_proxy(use_unipin: bool = False) -> Optional[str]:
    """
    Thread-safe proxy rotation
    
    Args:
        use_unipin: If True, use PROXY_LIST_UNIPIN; otherwise use PROXY_LIST
    """
    global CURRENT_PROXY_INDEX, CURRENT_PROXY_INDEX_UNIPIN
    
    proxy_list = PROXY_LIST_UNIPIN if use_unipin else PROXY_LIST
    lock = _proxy_index_lock_unipin if use_unipin else _proxy_index_lock
    
    if not proxy_list:
        return None
    
    with lock:
        if use_unipin:
            proxy = proxy_list[CURRENT_PROXY_INDEX_UNIPIN]
            CURRENT_PROXY_INDEX_UNIPIN = (CURRENT_PROXY_INDEX_UNIPIN + 1) % len(proxy_list)
        else:
            proxy = proxy_list[CURRENT_PROXY_INDEX]
            CURRENT_PROXY_INDEX = (CURRENT_PROXY_INDEX + 1) % len(proxy_list)
    
    return proxy

def get_browser_profile() -> Dict:
    """Get random browser profile"""
    return random.choice(BROWSER_PROFILES)


def generate_ordered_headers(region: str, profile: Dict, is_post: bool = False, 
                            session_key: Optional[str] = None,
                            datadome_cookie: Optional[str] = None,
                            csrf_token: Optional[str] = None,
                            for_unipin: bool = False,
                            unipin_url: Optional[str] = None) -> OrderedDict:
    """Generate headers in EXACT Chrome 120 Android order"""
    headers = OrderedDict()
    
    if for_unipin:
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['cache-control'] = 'max-age=0'
        headers['content-type'] = 'application/x-www-form-urlencoded'
        headers['origin'] = 'https://www.unipin.com'
        headers['referer'] = unipin_url if unipin_url else 'https://www.unipin.com'
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'same-origin'
        headers['sec-fetch-user'] = '?1'
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        return headers
    
    if is_post:
        headers['content-type'] = 'application/json'
    
    headers['accept'] = 'application/json, text/plain, */*'
    headers['sec-ch-ua'] = profile['sec_ch_ua']
    headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
    headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
    headers['user-agent'] = profile['user_agent']
    
    if is_post:
        headers['origin'] = f'https://shop.garena.{region.lower()}'
    
    headers['sec-fetch-site'] = 'same-origin'
    headers['sec-fetch-mode'] = 'cors'
    headers['sec-fetch-dest'] = 'empty'
    headers['referer'] = f'https://shop.garena.{region.lower()}/'
    headers['accept-encoding'] = 'gzip, deflate, br, zstd'
    headers['accept-language'] = 'en-US,en;q=0.9'
    
    cookie_parts = []
    cookie_parts.append(f'region={region}')
    cookie_parts.append('language=en')
    
    if session_key:
        cookie_parts.append(f'session_key={session_key}')
    
    if datadome_cookie:
        cookie_parts.append(f'datadome={datadome_cookie}')
    
    if csrf_token:
        cookie_parts.append(f'__csrf__={csrf_token}')
    
    headers['cookie'] = '; '.join(cookie_parts)
    
    if csrf_token and is_post:
        headers['x-csrf-token'] = csrf_token
    
    return headers
    

def generate_unipin_headers(profile: Dict, xsrf_token: str, unipin_session: str, 
                            transaction_id: str, endpoint_id: str,
                            is_get: bool = False, skip_xsrf: bool = False) -> OrderedDict:
    """Generate headers for Unipin - EXACT Chrome order, NO URL encoding"""
    headers = OrderedDict()
    
    headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
    headers['accept-language'] = 'en-US,en;q=0.9'
    
    if not is_get:
        headers['cache-control'] = 'max-age=0'
        headers['content-type'] = 'application/x-www-form-urlencoded'
    
    cookie_parts = ['region=BGD']
    
    if not skip_xsrf and xsrf_token:
        cookie_parts.append(f'__Host-XSRF-TOKEN={xsrf_token}')
    
    if unipin_session:
        cookie_parts.append(f'unipin_session={unipin_session}')
    
    headers['cookie'] = '; '.join(cookie_parts)
    
    if not is_get:
        headers['origin'] = 'https://www.unipin.com'
    
    if is_get:
        headers['referer'] = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'
    else:
        headers['referer'] = f'https://www.unipin.com/unibox/c/{transaction_id}/{endpoint_id}?b=1'
    
    headers['sec-ch-ua'] = profile['sec_ch_ua']
    headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
    headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
    headers['sec-fetch-dest'] = 'document'
    headers['sec-fetch-mode'] = 'navigate'
    headers['sec-fetch-site'] = 'same-origin' if not is_get else 'cross-site'
    
    if not is_get:
        headers['sec-fetch-user'] = '?1'
    
    headers['upgrade-insecure-requests'] = '1'
    headers['user-agent'] = profile['user_agent']
    
    return headers
    
def parse_unipin_error_page(html: str) -> str:
    """Extract error message from UniPin error page"""
    
    # Check if it's an error page
    if '<title>UniPin - Unibox Error</title>' not in html:
        return None
    
    # Try to find error message in common locations
    patterns = [
        # Look for alert boxes
        r'<div[^>]*class=["\'][^"\']*alert[^"\']*["\'][^>]*>\s*([^<]+)',
        # Look for error divs
        r'<div[^>]*class=["\'][^"\']*error[^"\']*["\'][^>]*>([^<]+)',
        # Look for message spans
        r'<span[^>]*class=["\'][^"\']*message[^"\']*["\'][^>]*>([^<]+)',
        # Look for any h1-h4 headings on error page (often contains error summary)
        r'<h[1-4][^>]*>([^<]+)</h[1-4]>',
        # Look for paragraph with error class
        r'<p[^>]*class=["\'][^"\']*error[^"\']*["\'][^>]*>([^<]+)',
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, html, re.IGNORECASE | re.DOTALL)
        if matches:
            for match in matches:
                message = match.strip()
                # Clean up HTML entities and whitespace
                message = re.sub(r'&[a-z]+;', ' ', message)
                message = re.sub(r'\s+', ' ', message)
                # Skip generic messages
                if message and len(message) > 5 and message.lower() not in ['error', 'oops', 'sorry']:
                    return message
    
    # Fallback: search for common error keywords in page body
    html_lower = html.lower()
    if 'invalid voucher' in html_lower or 'voucher not found' in html_lower:
        return "Invalid Voucher Code"
    elif 'incorrect pin' in html_lower or 'wrong pin' in html_lower:
        return "Incorrect PIN"
    elif 'consumed' in html_lower or 'already used' in html_lower or 'already redeemed' in html_lower:
        return "Voucher Already Consumed"
    elif 'expired' in html_lower:
        return "Voucher Expired"
    elif 'invalid serial' in html_lower:
        return "Invalid Serial Number"
    
    # Last resort: just say it's an error
    return "Redemption Failed - Check voucher details"
    
def generate_datadome_headers(region: str = 'MY') -> OrderedDict:
    """Generate headers for DataDome cookie generation"""
    profile = get_browser_profile()
    headers = OrderedDict()
    headers['authority'] = 'datadome.garena.com'
    headers['accept'] = '*/*'
    headers['accept-language'] = 'en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7'
    headers['content-type'] = 'application/x-www-form-urlencoded'
    headers['origin'] = f'https://shop.garena.{region.lower()}'
    headers['referer'] = f'https://shop.garena.{region.lower()}/'
    
    if profile.get('sec_ch_ua'):
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
    
    headers['sec-fetch-dest'] = 'empty'
    headers['sec-fetch-mode'] = 'cors'
    headers['sec-fetch-site'] = 'cross-site'
    headers['user-agent'] = profile['user_agent']
    return headers


async def make_request_with_retry(method: str, url: str, headers: Dict,
                                   json_data: Optional[Dict] = None,
                                   form_data: Optional[str] = None,
                                   max_retries: int = 2,
                                   use_unipin_proxy: bool = False,
                                   reuse_session: Optional[AsyncSession] = None) -> Optional[tuple]:
    """
    Make request using curl_cffi with OPTIMIZED SOCKS5 proxy support
    
    Args:
        use_unipin_proxy: If True, use UniPin-specific proxies
        reuse_session: Reuse existing AsyncSession for connection pooling
    """
    
    if not USE_CURL_CFFI:
        logger.debug("curl_cffi not installed; using httpx fallback for %s", url[:50])
    
    proxy = rotate_proxy(use_unipin=use_unipin_proxy)
    
    if 'unipin.com' in url:
        max_retries = 5
    
    for attempt in range(max_retries):
        try:
            # ⭐ USE PROVIDED SESSION OR CREATE NEW ONE
            if reuse_session is None:
                session = AsyncSession()
                should_close = True
            else:
                session = reuse_session
                should_close = False
            
            try:
                kwargs = {
                    'headers': dict(headers),
                    'timeout': 60,
                    'allow_redirects': False,
                    'verify': False,
                }
                
                if proxy:
                    if proxy.startswith('socks5://'):
                        kwargs['proxies'] = {
                            'http': proxy,
                            'https': proxy
                        }
                        kwargs['impersonate'] = 'chrome110'
                        logger.debug(f"⚡ Using optimized SOCKS5: {proxy.split('@')[1] if '@' in proxy else 'hidden'}")
                    else:
                        kwargs['proxies'] = {
                            'http': proxy,
                            'https': proxy
                        }
                        kwargs['impersonate'] = 'chrome110'
                else:
                    kwargs['impersonate'] = 'chrome110'
                
                if method.upper() == 'POST':
                    if form_data:
                        kwargs['data'] = form_data
                    elif json_data:
                        kwargs['json'] = json_data
                    response = await session.post(url, **kwargs)
                else:
                    response = await session.get(url, **kwargs)
                
                cookies_dict = {}
                if hasattr(response, 'cookies') and response.cookies:
                    for cookie in response.cookies.jar:
                        cookies_dict[cookie.name] = cookie.value
                
                logger.info(f"✅ Request successful: {url[:50]}... Status: {response.status_code}")
                return (response.status_code, response.text, cookies_dict)
            
            finally:
                if should_close:
                    await session.close()
                
        except Exception as e:
            logger.error(f"❌ Attempt {attempt + 1}/{max_retries} failed: {e}")
            
            if attempt < max_retries - 1:
                delay = random.uniform(0.5 + (attempt * 0.3), 1.0 + (attempt * 0.5))
                logger.info(f"⏳ Retrying in {delay:.1f}s...")
                await asyncio.sleep(delay)
            else:
                logger.error(f"💥 All {max_retries} attempts failed for {url[:50]}...")
                return None
    
    return None

async def generate_datadome_cookie(region: str = 'MY') -> Optional[str]:
    """Generate DataDome cookie with realistic fingerprint"""
    url = 'https://datadome.garena.com/js/'
    headers = generate_datadome_headers(region)
    
    event_counters = {
        "mousemove": random.randint(8, 25),
        "click": random.randint(2, 6),
        "scroll": random.randint(15, 35),
        "touchstart": random.randint(3, 8),
        "touchend": random.randint(3, 8),
        "touchmove": random.randint(5, 15),
        "keydown": random.randint(0, 2),
        "keyup": random.randint(0, 2)
    }
    
    cid_chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789~-_'
    cid = 'xbm~' + ''.join(random.choice(cid_chars) for _ in range(90))
    
    jspl_chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_=+/'
    jspl_payload = 'w' + ''.join(random.choice(jspl_chars) for _ in range(random.randint(3500, 4500)))
    
    form_params = {
        'jspl': jspl_payload,
        'eventCounters': json.dumps(event_counters),
        'jsType': 'le',
        'cid': cid,
        'ddk': 'AE3F04AD3F0D3A462481A337485081',
        'Referer': urllib.parse.quote(f'https://shop.garena.{region.lower()}/?channel=202953', safe=''),
        'request': urllib.parse.quote('/?channel=202953', safe=''),
        'responsePage': 'origin',
        'ddv': '5.1.13'
    }
    
    form_data = '&'.join([f'{k}={v}' for k, v in form_params.items()])
    
    try:
        result = await make_request_with_retry('POST', url, headers, form_data=form_data)
        
        if not result or result[0] != 200:
            logger.warning(f"DataDome generation failed: {result[0] if result else 'No response'}")
            return None
        
        status, text, cookies = result
        response_json = json.loads(text)
        
        if response_json.get('status') == 200 and 'cookie' in response_json:
            match = re.search(r'datadome=([^;]+)', response_json['cookie'])
            if match:
                cookie = match.group(1)
                logger.info(f"✅ Generated DataDome cookie: {cookie[:30]}...")
                return cookie
        
        logger.warning(f"Invalid DataDome response: {response_json}")
        return None
        
    except Exception as e:
        logger.error(f"Error generating DataDome: {e}")
        return None

async def cookie_generator_worker():
    """Background worker to continuously generate DataDome cookies"""
    logger.info("🍪 DataDome cookie generator started")
    
    while True:
        try:
            if not COOKIE_CONFIG['enabled']:
                logger.info("⏸️ Cookie generator paused")
                await asyncio.sleep(10)
                continue
            
            current_count = count_invoice_ids()
            max_size = COOKIE_CONFIG['max_pool_size']
            min_size = COOKIE_CONFIG['min_pool_size']
            
            if current_count >= max_size:
                logger.info(f"✅ Cookie pool full: {current_count}/{max_size} - Waiting...")
                await asyncio.sleep(random.uniform(30, 60))
                continue
            
            if current_count < min_size:
                needed = min_size - current_count
                batch_size = min(random.randint(1, 3), needed)
                
                logger.info(f"📊 Pool low ({current_count}/{max_size}) - Generating {batch_size}...")
                
                valid_cookies = []
                for i in range(batch_size):
                    await human_delay(2000, 5000)
                    cookie = await generate_datadome_cookie('MY')
                    if cookie:
                        valid_cookies.append(cookie)
                
                if valid_cookies:
                    add_invoice_ids(valid_cookies)
                    logger.info(f"✅ Added {len(valid_cookies)} cookies")
                
                await asyncio.sleep(random.uniform(10, 30))
            else:
                logger.info(f"💚 Cookie pool healthy: {current_count}/{max_size}")
                await asyncio.sleep(random.uniform(20, 40))
                
        except Exception as e:
            logger.error(f"Cookie generator error: {e}")
            await asyncio.sleep(5)


async def get_player_info_and_session(uid: str, region: str, 
                                      initial_datadome_cookie: str,
                                      profile: Dict,
                                      max_retries: int = 3,
                                      reuse_session: Optional[AsyncSession] = None) -> Optional[Dict]:
    """
    Get player information and extract session_key and updated datadome from response cookies
    """
    url = f'https://shop.garena.{region.lower()}/api/auth/player_id_login'
    
    payload = {
        'app_id': 100067,
        'login_id': uid
    }
    
    for attempt in range(max_retries):
        headers = generate_ordered_headers(region, profile, is_post=True, datadome_cookie=initial_datadome_cookie)
        
        result = await make_request_with_retry('POST', url, headers, json_data=payload, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on attempt {attempt + 1}")
            await asyncio.sleep(0.5)
            continue
        
        status, text, cookies = result
        
        logger.info(f"Player login attempt {attempt + 1}: Status {status}")
        
        if status == 200:
            try:
                player_info = json.loads(text)
                
                # ⭐ NEW: Check if response contains an error
                if 'error' in player_info:
                    error_type = player_info['error']
                    logger.warning(f"❌ Player login returned error: {error_type}")
                    
                    # Return the error info immediately - don't retry
                    return {
                        'player_info': player_info,  # Contains {'error': 'invalid_id'} or {'error': 'error_role_region'}
                        'session_key': None,
                        'datadome_cookie': initial_datadome_cookie
                    }
                
                # No error - proceed normally
                session_key = cookies.get('session_key')
                datadome_cookie = cookies.get('datadome', initial_datadome_cookie)
                
                logger.info(f"✅ Player info: {player_info}")
                logger.info(f"✅ Session key: {session_key}")
                logger.info(f"✅ DataDome cookie: {datadome_cookie[:20] if datadome_cookie else 'None'}...")
                
                if session_key:
                    return {
                        'player_info': player_info,
                        'session_key': session_key,
                        'datadome_cookie': datadome_cookie
                    }
                else:
                    logger.warning(f"❌ Missing session_key in attempt {attempt + 1}")
                    
            except Exception as e:
                logger.error(f"Error parsing player info: {e}", exc_info=True)
        else:
            logger.warning(f"❌ Login failed with status {status}: {text[:200]}")
        
        await asyncio.sleep(0.5)
    
    logger.error(f"❌ Failed to get player info after {max_retries} attempts")
    return None


async def call_preflight(session_key: str, datadome_cookie: str, 
                        region: str, profile: Dict, max_retries: int = 3,
                        reuse_session: Optional[AsyncSession] = None) -> Optional[str]:
    """
    Call preflight endpoint to get __csrf__ token from response cookies
    """
    url = f'https://shop.garena.{region.lower()}/api/preflight'
    
    for attempt in range(max_retries):
        # Only session_key and datadome for preflight
        headers = generate_ordered_headers(
            region,
            profile,
            is_post=True, 
            session_key=session_key,
            datadome_cookie=datadome_cookie
        )
        
        # Preflight is a POST with empty body
        result = await make_request_with_retry('POST', url, headers, json_data={}, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on preflight attempt {attempt + 1}")
            await asyncio.sleep(0.5)
            continue
        
        status, text, cookies = result
        
        logger.info(f"Preflight attempt {attempt + 1}: Status {status}")
        
        if status == 200:
            csrf_token = cookies.get('__csrf__')
            if csrf_token:
                logger.info(f"✅ Got __csrf__ token from preflight: {csrf_token[:20]}...")
                return csrf_token
            else:
                logger.warning("❌ No __csrf__ token in preflight response cookies")
        else:
            logger.warning(f"❌ Preflight failed with status {status}: {text[:200]}")
        
        await asyncio.sleep(0.5)
    
    logger.error(f"❌ Failed to get __csrf__ from preflight after {max_retries} attempts")
    return None


async def init_payment(session_key: str, datadome_cookie: str, csrf_token: str,
                      region: str, profile: Dict, max_retries: int = 3,
                      reuse_session: Optional[AsyncSession] = None) -> Optional[str]:
    """
    Call shop/pay/init endpoint with session_key, datadome cookie, and __csrf__ token
    """
    url = f'https://shop.garena.{region.lower()}/api/shop/pay/init?region={region}&language=en'
    
    payload = {
        "app_id": 100067,
        "packed_role_id": 0,
        "channel_id": 221179,
        "service": "mb",
        "channel_data": {
            "need_return": True,
            "payment_channel": None
        },
        "revamp_experiment": {
            "group": "treatment2",
            "service_version": "mshop_frontend_20260106",
            "source": "mb",
            "domain": f"shop.garena.{region.lower()}"
        }
    }
    
    for attempt in range(max_retries):
        # Now includes session_key, datadome, and __csrf__
        headers = generate_ordered_headers(
            region,
            profile,
            is_post=True, 
            session_key=session_key,
            datadome_cookie=datadome_cookie,
            csrf_token=csrf_token
        )
        
        result = await make_request_with_retry('POST', url, headers, json_data=payload, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on payment init attempt {attempt + 1}")
            await asyncio.sleep(0.5)
            continue
        
        status, text, cookies = result
        
        logger.info(f"Payment init attempt {attempt + 1}: Status {status}")
        
        if status == 200:
            try:
                response_json = json.loads(text)
                logger.info(f"✅ Payment init response: {response_json}")
                
                if response_json.get('result') == 'success' and 'init' in response_json:
                    unipin_url = response_json['init'].get('url')
                    if unipin_url:
                        logger.info(f"✅ Got Unipin URL: {unipin_url}")
                        return unipin_url
                    else:
                        logger.warning("❌ No URL in response")
                else:
                    logger.warning(f"❌ Unexpected response: {response_json}")
                    
            except Exception as e:
                logger.error(f"Error parsing payment init: {e}", exc_info=True)
        elif status == 403:
            logger.error(f"❌ 403 Forbidden - DataDome blocking. Response: {text[:200]}")
        else:
            logger.warning(f"❌ Payment init failed with status {status}: {text[:200]}")
        
        await asyncio.sleep(0.5)
    
    logger.error(f"❌ Failed to init payment after {max_retries} attempts")
    return None


async def call_unipin_d_first(transaction_id: str, profile: Dict, max_retries: int = 3,
                              reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    STEP 1: First call to /unibox/d/ endpoint to get initial cookies
    Returns: {'xsrf_token': '...', 'unipin_session': '...'}
    """
    d_url = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'
    
    logger.info(f"📞 STEP 1: First call to /d/ endpoint...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'  # ✅ ADDED
        headers['referer'] = 'https://shop.garena.my/'
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'cross-site'
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('GET', d_url, headers, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on first /d/ attempt {attempt + 1}")
            await asyncio.sleep(1)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ First /d/ call: Status {status}, Response length: {len(html)}")
        
        if status in [200, 302]:
            xsrf_token = cookies.get('__Host-XSRF-TOKEN')
            unipin_session = cookies.get('unipin_session')
            
            if xsrf_token and unipin_session:
                logger.info(f"✅ Got initial __Host-XSRF-TOKEN: {xsrf_token[:20]}...")
                logger.info(f"✅ Got initial unipin_session: {unipin_session[:30]}...")
                
                return {
                    'xsrf_token': xsrf_token,
                    'unipin_session': unipin_session
                }
            else:
                logger.warning("❌ Missing cookies in first /d/ response")
                logger.info(f"Available cookies: {list(cookies.keys())}")
        else:
            logger.warning(f"❌ First /d/ failed with status {status}")
        
        await asyncio.sleep(1)
    
    logger.error(f"❌ Failed first /d/ call after {max_retries} attempts")
    return None

async def call_unipin_d_second(transaction_id: str, xsrf_token: str, unipin_session: str, 
                                profile: Dict, max_retries: int = 3,
                                reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    STEP 2: Second call to /unibox/d/ endpoint WITH cookies from step 1
    Returns: {'xsrf_token': '...', 'unipin_session': '...'}
    """
    d_url = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'
    
    logger.info(f"📞 STEP 2: Second call to /d/ endpoint with cookies...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'  # ✅ ADDED
        headers['cache-control'] = 'no-cache'
        
        # ✅ NO URL ENCODING - use raw values
        headers['cookie'] = f'region=BGD; __Host-XSRF-TOKEN={xsrf_token}; unipin_session={unipin_session}'
        
        headers['pragma'] = 'no-cache'
        headers['referer'] = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'  # ✅ FIXED referer
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'same-origin'  # ✅ FIXED (was cross-site)
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('GET', d_url, headers, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on second /d/ attempt {attempt + 1}")
            await asyncio.sleep(1)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ Second /d/ call: Status {status}, Response length: {len(html)}")
        
        if status in [200, 302]:
            new_xsrf = cookies.get('__Host-XSRF-TOKEN')
            new_session = cookies.get('unipin_session')
            
            if new_xsrf and new_session:
                logger.info(f"✅ Got NEW __Host-XSRF-TOKEN: {new_xsrf[:20]}...")
                logger.info(f"✅ Got NEW unipin_session: {new_session[:30]}...")
                
                return {
                    'xsrf_token': new_xsrf,
                    'unipin_session': new_session
                }
            else:
                logger.warning("❌ Missing cookies in second /d/ response")
                logger.info(f"Available cookies: {list(cookies.keys())}")
        else:
            logger.warning(f"❌ Second /d/ failed with status {status}")
        
        await asyncio.sleep(1)
    
    logger.error(f"❌ Failed second /d/ call after {max_retries} attempts")
    return None

async def get_select_denom_and_extract_all_tokens(transaction_id: str, profile: Dict, 
                                                   max_retries: int = 3,
                                                   reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    OPTIMIZED: Direct GET to select_denom to extract ALL tokens at once
    Skips the /d endpoint entirely!
    Returns: {'xsrf_token': '...', 'unipin_session': '...', 'csrf_token': '...'}
    """
    select_denom_url = f'https://www.unipin.com/unibox/select_denom/{transaction_id}?lg=en'
    
    logger.info(f"📞 OPTIMIZED: Direct GET to select_denom (skipping /d endpoint)...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'
        headers['cache-control'] = 'no-cache'
        
        # Start with just region cookie
        headers['cookie'] = 'region=BGD'
        
        headers['pragma'] = 'no-cache'
        headers['referer'] = 'https://shop.garena.my/'  # Coming from Garena shop
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'cross-site'  # Coming from different domain
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('GET', select_denom_url, headers, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on direct select_denom attempt {attempt + 1}")
            await asyncio.sleep(1)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ Direct select_denom: Status {status}, Response length: {len(html)}")
        
        if status == 200:
            # Extract CSRF token from HTML
            csrf_match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html, re.IGNORECASE)
            
            if not csrf_match:
                logger.error("❌ Could not extract CSRF token from meta tag")
                await asyncio.sleep(1)
                continue
            
            csrf_token = csrf_match.group(1)
            
            # Extract cookies from response
            xsrf_token = cookies.get('__Host-XSRF-TOKEN')
            unipin_session = cookies.get('unipin_session')
            
            if not xsrf_token or not unipin_session:
                logger.error(f"❌ Missing cookies. Available: {list(cookies.keys())}")
                await asyncio.sleep(1)
                continue
            
            logger.info(f"✅ Got ALL tokens in ONE request!")
            logger.info(f"✅ CSRF token (_token): {csrf_token[:20]}...")
            logger.info(f"✅ __Host-XSRF-TOKEN: {xsrf_token[:20]}...")
            logger.info(f"✅ unipin_session: {unipin_session[:30]}...")
            
            return {
                'xsrf_token': xsrf_token,
                'unipin_session': unipin_session,
                'csrf_token': csrf_token
            }
        else:
            logger.warning(f"❌ Direct select_denom failed with status {status}")
        
        await asyncio.sleep(1)
    
    logger.error(f"❌ Failed direct select_denom after {max_retries} attempts")
    return None

async def post_select_denomination(transaction_id: str, serial: str, xsrf_token: str, 
                                     unipin_session: str, csrf_token: str, profile: Dict,
                                     max_retries: int = 3,
                                     reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    STEP 4: POST /unibox/select_denom/ with _token and denomination
    Returns: {'xsrf_token': '...', 'unipin_session': '...'}
    """
    select_denom_url = f'https://www.unipin.com/unibox/select_denom/{transaction_id}?lg=en'
    
    denomination = get_denomination(serial)
    
    if not denomination:
        logger.error(f"❌ No denomination mapping found for serial: {serial[:9]}")
        return None
    
    logger.info(f"📞 STEP 4: POST select_denom with denomination and _token...")
    
    denomination_json = json.dumps(denomination, separators=(',', ':'), ensure_ascii=True)
    denomination_encoded = urllib.parse.quote(denomination_json, safe='')
    
    form_data = f'_token={csrf_token}&denomination={denomination_encoded}'
    
    logger.info(f"🔍 Denomination: {denomination['name']}")
    logger.info(f"🔍 Using _token: {csrf_token[:10]}...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'  # ✅ ADDED
        headers['cache-control'] = 'max-age=0'
        headers['content-type'] = 'application/x-www-form-urlencoded'
        
        # ✅ NO URL ENCODING
        headers['cookie'] = f'region=BGD; __Host-XSRF-TOKEN={xsrf_token}; unipin_session={unipin_session}'
        
        headers['origin'] = 'https://www.unipin.com'
        headers['referer'] = f'https://www.unipin.com/unibox/select_denom/{transaction_id}?lg=en'
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'same-origin'
        headers['sec-fetch-user'] = '?1'
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('POST', select_denom_url, headers, form_data=form_data, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on POST select_denom attempt {attempt + 1}")
            await asyncio.sleep(1)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ POST select_denom: Status {status}, Response length: {len(html)}")
        
        new_xsrf = cookies.get('__Host-XSRF-TOKEN', xsrf_token)
        new_session = cookies.get('unipin_session', unipin_session)
        
        logger.info(f"✅ Got NEW __Host-XSRF-TOKEN: {new_xsrf[:20]}...")
        logger.info(f"✅ Got NEW unipin_session: {new_session[:30]}...")
        
        return {
            'xsrf_token': new_xsrf,
            'unipin_session': new_session
        }
    
    logger.error(f"❌ Failed POST select_denom after {max_retries} attempts")
    return None


async def call_unipin_d_third(transaction_id: str, xsrf_token: str, unipin_session: str, 
                               profile: Dict, max_retries: int = 3,
                               reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    STEP 5: Third call to /unibox/d/ endpoint WITH cookies from step 4
    Returns: {'xsrf_token': '...', 'unipin_session': '...'}
    """
    d_url = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'
    
    logger.info(f"📞 STEP 5: Third call to /d/ endpoint with cookies from POST select_denom...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'  # ✅ ADDED
        headers['cache-control'] = 'no-cache'
        
        # ✅ NO URL ENCODING
        headers['cookie'] = f'region=BGD; __Host-XSRF-TOKEN={xsrf_token}; unipin_session={unipin_session}'
        
        headers['pragma'] = 'no-cache'
        headers['referer'] = f'https://www.unipin.com/unibox/select_denom/{transaction_id}?lg=en'
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'same-origin'
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('GET', d_url, headers, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on third /d/ attempt {attempt + 1}")
            await asyncio.sleep(1)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ Third /d/ call: Status {status}, Response length: {len(html)}")
        
        if status in [200, 302]:
            new_xsrf = cookies.get('__Host-XSRF-TOKEN')
            new_session = cookies.get('unipin_session')
            
            if new_xsrf and new_session:
                logger.info(f"✅ Got NEW __Host-XSRF-TOKEN: {new_xsrf[:20]}...")
                logger.info(f"✅ Got NEW unipin_session: {new_session[:30]}...")
                
                return {
                    'xsrf_token': new_xsrf,
                    'unipin_session': new_session
                }
            else:
                logger.warning("❌ Missing cookies in third /d/ response")
                logger.info(f"Available cookies: {list(cookies.keys())}")
        else:
            logger.warning(f"❌ Third /d/ failed with status {status}")
        
        await asyncio.sleep(1)
    
    logger.error(f"❌ Failed third /d/ call after {max_retries} attempts")
    return None

async def call_b1_endpoint(transaction_id: str, endpoint_id: str, xsrf_token: str, 
                           unipin_session: str, profile: Dict, max_retries: int = 3,
                           reuse_session: Optional[AsyncSession] = None) -> Optional[Dict[str, str]]:
    """
    STEP 6: GET /unibox/c/{transaction_id}/{endpoint_id}?b=1
    Returns: {'xsrf_token': '...', 'unipin_session': '...'}
    """
    b1_url = f'https://www.unipin.com/unibox/c/{transaction_id}/{endpoint_id}?b=1'
    
    logger.info(f"📞 STEP 6: GET b=1 endpoint...")
    
    for attempt in range(max_retries):
        headers = OrderedDict()
        headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
        headers['accept-language'] = 'en-US,en;q=0.9'
        headers['accept-encoding'] = 'gzip, deflate, br, zstd'  # ✅ ADDED
        headers['cache-control'] = 'no-cache'
        
        # ✅ NO URL ENCODING
        headers['cookie'] = f'region=BGD; __Host-XSRF-TOKEN={xsrf_token}; unipin_session={unipin_session}'
        
        headers['pragma'] = 'no-cache'
        headers['referer'] = f'https://www.unipin.com/unibox/d/{transaction_id}?lg=en'
        
        headers['sec-ch-ua'] = profile['sec_ch_ua']
        headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
        headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
        headers['sec-fetch-dest'] = 'document'
        headers['sec-fetch-mode'] = 'navigate'
        headers['sec-fetch-site'] = 'same-origin'
        headers['upgrade-insecure-requests'] = '1'
        headers['user-agent'] = profile['user_agent']
        
        result = await make_request_with_retry('GET', b1_url, headers, use_unipin_proxy=True, reuse_session=reuse_session)
        
        if not result:
            logger.warning(f"No response on b=1 attempt {attempt + 1}")
            await asyncio.sleep(0.5)
            continue
        
        status, html, cookies = result
        
        logger.info(f"✅ b=1 GET response: Status {status}, Response length: {len(html)}")
        
        if status in [200, 302]:
            fresh_xsrf = cookies.get('__Host-XSRF-TOKEN')
            fresh_session = cookies.get('unipin_session')
            
            if fresh_xsrf and fresh_session:
                logger.info(f"✅ Got NEW __Host-XSRF-TOKEN: {fresh_xsrf[:20]}...")
                logger.info(f"✅ Got NEW unipin_session: {fresh_session[:30]}...")
                
                return {
                    'xsrf_token': fresh_xsrf,
                    'unipin_session': fresh_session
                }
            else:
                logger.warning("❌ Missing cookies in b=1 response")
                logger.info(f"Available cookies: {list(cookies.keys())}")
        else:
            logger.warning(f"❌ b=1 failed with status {status}")
        
        await asyncio.sleep(0.5)
    
    logger.error(f"❌ Failed b=1 call after {max_retries} attempts")
    return None
    
# ============================================================================
# REPLACE the entire redeem_voucher_final function (around line 1450-1600)
# with this INSTANT DETECTION version:
# ============================================================================

async def redeem_voucher_final(transaction_id: str, endpoint_id: str, serial: str, pin: str,
                                xsrf_token: str, unipin_session: str, csrf_token: str,
                                profile: Dict,
                                reuse_session: Optional[AsyncSession] = None) -> Dict[str, any]:
    """
    STEP 7: POST /unibox/c/{transaction_id}/{endpoint_id} - Final redemption
    WITH INSTANT URL DETECTION - No waiting for redirects!
    """
    submit_url = f'https://www.unipin.com/unibox/c/{transaction_id}/{endpoint_id}'
    
    pin_parts = pin.split('-')
    if len(pin_parts) != 4:
        return {
            "success": False,
            "message": "Invalid PIN format",
            "html": ""
        }
    
    serial_clean = serial.replace('-', '')
    
    logger.info(f"📞 STEP 7: Final redemption POST...")
    logger.info(f"🎯 Serial={serial_clean}, Endpoint={endpoint_id}")
    logger.info(f"🔑 Using _token from step 3: {csrf_token[:20]}...")
    logger.info(f"🍪 Using cookies from step 6")
    
    form_data = f'_token={csrf_token}&serial={serial_clean}&pin_1={pin_parts[0]}&pin_2={pin_parts[1]}&pin_3={pin_parts[2]}&pin_4={pin_parts[3]}'
    
    headers = OrderedDict()
    headers['accept'] = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7'
    headers['accept-language'] = 'en-US,en;q=0.9'
    headers['accept-encoding'] = 'gzip, deflate, br, zstd'
    headers['cache-control'] = 'max-age=0'
    headers['content-type'] = 'application/x-www-form-urlencoded'
    headers['cookie'] = f'region=BGD; __Host-XSRF-TOKEN={xsrf_token}; unipin_session={unipin_session}'
    headers['origin'] = 'https://www.unipin.com'
    headers['referer'] = f'https://www.unipin.com/unibox/c/{transaction_id}/{endpoint_id}?b=1'
    headers['sec-ch-ua'] = profile['sec_ch_ua']
    headers['sec-ch-ua-mobile'] = profile['sec_ch_ua_mobile']
    headers['sec-ch-ua-platform'] = profile['sec_ch_ua_platform']
    headers['sec-fetch-dest'] = 'document'
    headers['sec-fetch-mode'] = 'navigate'
    headers['sec-fetch-site'] = 'same-origin'
    headers['sec-fetch-user'] = '?1'
    headers['upgrade-insecure-requests'] = '1'
    headers['user-agent'] = profile['user_agent']
    
    submit_result = await make_request_with_retry('POST', submit_url, headers, form_data=form_data, use_unipin_proxy=True, reuse_session=reuse_session)
    
    if not submit_result:
        return {"success": False, "message": "Failed to submit", "html": ""}
    
    submit_status, submit_html, submit_cookies = submit_result
    logger.info(f"✅ Submit response: {submit_status}, {len(submit_html)} bytes")
    
    # ⭐ INSTANT DETECTION - Check rate limit first
    if submit_status == 429 or 'Just a moment' in submit_html or 'Cloudflare' in submit_html:
        logger.error(f"❌ Rate limited or Cloudflare challenge detected")
        return {
            "success": False,
            "message": "Rate Limited - Try again",
            "html": submit_html
        }
    
    # ⭐ INSTANT URL DETECTION - Parse meta refresh FIRST
    meta_refresh_pattern = r'<meta\s+http-equiv=["\']refresh["\']\s+content=["\']0;url=[\'"](https://www\.unipin\.com/unibox/(?:error|result)/[^"\']+)["\']'
    meta_match = re.search(meta_refresh_pattern, submit_html, re.IGNORECASE)
    
    if meta_match:
        redirect_url = meta_match.group(1)
        logger.info(f"🔍 INSTANT DETECTION: Found redirect URL: {redirect_url}")
        
        # ⭐⭐⭐ INSTANT CONSUMED VOUCHER DETECTION ⭐⭐⭐
        if 'Consumed%20Voucher' in redirect_url or 'Consumed+Voucher' in redirect_url or 'consumed' in redirect_url.lower():
            logger.error("❌ CONSUMED VOUCHER detected in URL - INSTANT RESPONSE!")
            return {
                "success": False,
                "message": "Consumed Voucher",
                "html": submit_html
            }
        
        # ⭐⭐⭐ INSTANT ERROR DETECTION ⭐⭐⭐
        if '/unibox/error/' in redirect_url:
            error_match = re.search(r'/unibox/error/([^"\'?]+)', redirect_url)
            if error_match:
                error_msg = urllib.parse.unquote(error_match.group(1))
                logger.error(f"❌ ERROR detected in URL - INSTANT RESPONSE: {error_msg}")
                return {
                    "success": False,
                    "message": error_msg,
                    "html": submit_html
                }
        
        # ⭐⭐⭐ INSTANT SUCCESS DETECTION ⭐⭐⭐
        if '/unibox/result/' in redirect_url:
            logger.info("✅ SUCCESS detected in URL - INSTANT RESPONSE!")
            return {
                "success": True,
                "message": "Success",
                "html": submit_html
            }
        
        # If we reach here, it's an unknown redirect - still instant response
        logger.warning(f"⚠️ Unknown redirect pattern: {redirect_url}")
        return {
            "success": False,
            "message": "Unknown redirect - check manually",
            "html": submit_html
        }
    
    # ⭐ INSTANT HTML CONTENT DETECTION (if no meta refresh)
    
    # Check for success indicators in HTML
    if '<title>UniPin  - UniPin Voucher G Checkout </title>' in submit_html or \
       'UniPin Voucher G Checkout' in submit_html or \
       'Voucher G Checkout' in submit_html:
        logger.info("✅ SUCCESS - Checkout page detected in HTML")
        return {
            "success": True,
            "message": "Success",
            "html": submit_html
        }
    
    if '<title>UniPin - Unibox Result</title>' in submit_html or \
       'Unibox Result' in submit_html:
        logger.info("✅ SUCCESS - Result page detected in HTML")
        return {
            "success": True,
            "message": "Success",
            "html": submit_html
        }
    
    # Check for consumed voucher in HTML
    if 'Consumed%20Voucher' in submit_html or 'Consumed Voucher' in submit_html or \
       'consumed' in submit_html.lower() and 'voucher' in submit_html.lower():
        logger.error("❌ Consumed Voucher detected in HTML")
        return {
            "success": False,
            "message": "Consumed Voucher",
            "html": submit_html
        }
    
    # Check for error page in HTML
    if '<title>UniPin - Unibox Error</title>' in submit_html:
        logger.error("❌ Error page detected in HTML")
        error_message = parse_unipin_error_page(submit_html)
        return {
            "success": False,
            "message": error_message or "Error - check voucher details",
            "html": submit_html
        }
    
    # Unknown response
    logger.error(f"❌ UNKNOWN RESPONSE FORMAT")
    title_match = re.search(r'<title>([^<]+)</title>', submit_html)
    if title_match:
        logger.error(f"Page title: {title_match.group(1)}")
    logger.error(f"First 500 chars: {submit_html[:500]}")
    
    return {
        "success": False,
        "message": "Unknown response format",
        "html": submit_html
    }
async def process_single_voucher_completely_isolated(
    uid: str,
    serial: str, 
    pin: str,
    region: str,
    user_id: int,
    voucher_index: int
) -> Dict:
    """
    Process ONE voucher with OPTIMIZED flow (skips /d endpoints)
    """
    logger.info(f"🚀 [{user_id}] Voucher {voucher_index}: Starting OPTIMIZED processing")
    
    # Create dedicated sessions for THIS voucher
    garena_proxy = rotate_proxy(use_unipin=False)
    unipin_proxy = rotate_proxy(use_unipin=True)
    
    garena_session = AsyncSession()
    unipin_session = AsyncSession()
    
    if garena_proxy:
        garena_session.proxies = {'http': garena_proxy, 'https': garena_proxy}
    if unipin_proxy:
        unipin_session.proxies = {'http': unipin_proxy, 'https': unipin_proxy}
    
    try:
        # Get dedicated browser profile
        profile = get_browser_profile()
        
        # Step 1: Get dedicated DataDome cookie
        datadome_cookie = await COOKIE_POOL.acquire_cookie(user_id)
        if not datadome_cookie:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'No cookie available',
                'product': get_product_name(serial)
            }
        
        # Step 2: Login with dedicated session
        login_result = await get_player_info_and_session(
            uid, region, datadome_cookie, profile,
            reuse_session=garena_session
        )
        
        if not login_result:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'Login failed',
                'product': get_product_name(serial)
            }
        
        # ⭐ Check for errors
        player_info = login_result['player_info']
        
        if 'error' in player_info:
            error_type = player_info['error']
            
            if error_type == 'invalid_id':
                return {
                    'serial': serial,
                    'pin': pin,
                    'success': False,
                    'message': 'UID is invalid',
                    'product': get_product_name(serial)
                }
            
            elif error_type == 'error_role_region':
                return {
                    'serial': serial,
                    'pin': pin,
                    'success': False,
                    'message': 'Inaccurate Region',
                    'product': get_product_name(serial)
                }
            
            else:
                return {
                    'serial': serial,
                    'pin': pin,
                    'success': False,
                    'message': f'Login Error: {error_type}',
                    'product': get_product_name(serial)
                }
        
        # ⭐ Check region
        player_region = player_info.get('region', '').upper()
        
        if player_region != 'BD':
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': f'Only BD region supported. Your region: {player_region}',
                'product': get_product_name(serial)
            }
        
        session_key = login_result['session_key']
        datadome_cookie = login_result['datadome_cookie']
        
        # Step 3: Get dedicated CSRF token
        csrf_token = await call_preflight(
            session_key, datadome_cookie, region, profile,
            reuse_session=garena_session
        )
        
        if not csrf_token:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'CSRF failed',
                'product': get_product_name(serial)
            }
        
        # Step 4: Initialize payment
        unipin_url = await init_payment(
            session_key, datadome_cookie, csrf_token, region, profile,
            reuse_session=garena_session
        )
        
        if not unipin_url:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'Payment init failed',
                'product': get_product_name(serial)
            }
        
        # Extract transaction ID
        match = re.search(r'/unibox/d/([^?]+)', unipin_url)
        if not match:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'Invalid transaction URL',
                'product': get_product_name(serial)
            }
        
        transaction_id = match.group(1)
        
        # Determine endpoint ID
        serial_prefix = serial[:4]
        endpoint_id = VOUCHER_ENDPOINT_MAP.get(serial_prefix)
        
        if not endpoint_id:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': f'Unknown serial prefix: {serial_prefix}',
                'product': get_product_name(serial)
            }
        
        # ⭐⭐⭐ OPTIMIZED FLOW - Get all tokens in ONE request! ⭐⭐⭐
        logger.info(f"⚡ [{user_id}] Voucher {voucher_index}: Using OPTIMIZED flow (skipping /d)")
        
        tokens = await get_select_denom_and_extract_all_tokens(
            transaction_id, profile, reuse_session=unipin_session
        )
        
        if not tokens:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'Failed to get tokens',
                'product': get_product_name(serial)
            }
        
        # Step: POST select_denomination
        step3 = await post_select_denomination(
            transaction_id, serial, 
            tokens['xsrf_token'],
            tokens['unipin_session'],
            tokens['csrf_token'], 
            profile,
            reuse_session=unipin_session
        )
        
        if not step3:
            return {
                'serial': serial,
                'pin': pin,
                'success': False,
                'message': 'Select denomination failed',
                'product': get_product_name(serial)
            }
        
        # Final redemption
        redemption_result = await redeem_voucher_final(
            transaction_id, endpoint_id, serial, pin,
            step3['xsrf_token'], step3['unipin_session'],
            tokens['csrf_token'], profile,
            reuse_session=unipin_session
        )
        
        logger.info(f"✅ [{user_id}] Voucher {voucher_index}: {'SUCCESS' if redemption_result['success'] else 'FAILED'}")
        
        return {
            'serial': serial,
            'pin': pin,
            'success': redemption_result['success'],
            'message': redemption_result['message'],
            'product': get_product_name(serial)
        }
        
    except Exception as e:
        logger.error(f"❌ [{user_id}] Voucher {voucher_index} error: {e}")
        return {
            'serial': serial,
            'pin': pin,
            'success': False,
            'message': f'Exception: {str(e)}',
            'product': get_product_name(serial)
        }
    finally:
        # Clean up dedicated sessions
        await garena_session.close()
        await unipin_session.close()
async def process_voucher_redemption(uid: str, serial: str, pin: str, 
                                     region: str = 'MY', 
                                     user_id: int = 0) -> str:
    """
    Complete voucher redemption workflow with OPTIMIZED flow + SMART CONNECTIONS
    Same power as process_single_voucher_completely_isolated!
    """
    start_time = time.time()
    
    # ⭐ CREATE ISOLATED SESSION FOR THIS USER
    user_session = create_user_session(user_id)
    request_id = user_session.request_id
    
    logger.info(f"🎯 [{request_id}] Starting OPTIMIZED redemption for UID={uid}, Serial={serial}")
    
    # ⭐ CREATE REUSABLE HTTP SESSIONS WITH PROXIES (SMART CONNECTIONS)
    garena_proxy = rotate_proxy(use_unipin=False)
    unipin_proxy = rotate_proxy(use_unipin=True)
    
    user_session.http_session = AsyncSession()
    user_session.http_session_unipin = AsyncSession()
    
    # Configure sessions with proxies
    if garena_proxy:
        user_session.http_session.proxies = {'http': garena_proxy, 'https': garena_proxy}
        logger.info(f"🌐 [{request_id}] Garena proxy: {garena_proxy.split('@')[1] if '@' in garena_proxy else 'direct'}")
    if unipin_proxy:
        user_session.http_session_unipin.proxies = {'http': unipin_proxy, 'https': unipin_proxy}
        logger.info(f"🌐 [{request_id}] UniPin proxy: {unipin_proxy.split('@')[1] if '@' in unipin_proxy else 'direct'}")
    
    try:
        # Try up to 3 times with different cookies
        for attempt in range(3):
            logger.info(f"🔄 [{request_id}] Attempt {attempt + 1}/3")
            
            # ⭐ USE SESSION-SPECIFIC PROFILE (prevents mixing)
            profile = user_session.profile
            logger.info(f"🌐 [{request_id}] Using profile: {profile['name']}")
            
            # Step 1: Get DataDome cookie (THREAD-SAFE)
            initial_cookie = await COOKIE_POOL.acquire_cookie(user_id)
            if not initial_cookie:
                logger.warning(f"❌ [{request_id}] No cookie available, retrying...")
                await asyncio.sleep(1)
                continue
            
            user_session.datadome_cookie = initial_cookie
            
            # Step 2: Login with player ID
            await human_delay()
            login_result = await get_player_info_and_session(
                uid, region, initial_cookie, profile,
                reuse_session=user_session.http_session
            )
            
            if not login_result:
                logger.warning(f"❌ [{request_id}] Failed to get player info")
                await asyncio.sleep(1)
                continue
            
            # ⭐ Check for errors in player info
            player_info = login_result['player_info']
            
            if 'error' in player_info:
                error_type = player_info['error']
                cleanup_user_session(request_id)
                
                if error_type == 'invalid_id':
                    return f"```❌ UID is invalid\n\nPlease check your UID and try again.```\n\nDeveloped by {_dev_credit()}"
                
                elif error_type == 'error_role_region':
                    return f"```❌ Inaccurate Region!\n\nUnable to determine player region.```\n\nDeveloped by {_dev_credit()}"
                
                else:
                    return f"```❌ Login Error: {error_type}\n\nPlease try again.```\n\nDeveloped by {_dev_credit()}"
            
            # ⭐ Check if region is BD
            player_region = player_info.get('region', '').upper()
            
            if player_region != 'BD':
                cleanup_user_session(request_id)
                return f"""```❌ Only BD region supports Unipin top-up

Your FF ID region: {player_region}
Nickname: {player_info.get('nickname', 'N/A')}

⚠️ This service only works for Bangladesh region accounts.```

Developed by {_dev_credit()}"""
            
            # Region is valid (BD), continue
            user_session.session_key = login_result['session_key']
            user_session.datadome_cookie = login_result['datadome_cookie']
            
            logger.info(f"✅ [{request_id}] Logged in as: {player_info.get('nickname', 'N/A')} | Region: {player_region}")
            
            # Step 3: Get CSRF token
            await human_delay()
            csrf_token = await call_preflight(
                user_session.session_key,
                user_session.datadome_cookie,
                region,
                profile,
                reuse_session=user_session.http_session  # ← SMART CONNECTION
            )
            
            if not csrf_token:
                logger.warning(f"❌ [{request_id}] Failed to get CSRF")
                await asyncio.sleep(1)
                continue
            
            user_session.csrf_token = csrf_token
            
            # Step 4: Initialize payment
            await human_delay()
            unipin_url = await init_payment(
                user_session.session_key,
                user_session.datadome_cookie,
                user_session.csrf_token,
                region,
                profile,
                reuse_session=user_session.http_session  # ← SMART CONNECTION
            )
            
            if not unipin_url:
                logger.warning(f"❌ [{request_id}] Failed to get Unipin URL")
                await asyncio.sleep(1)
                continue
            
            # Extract transaction ID
            match = re.search(r'/unibox/d/([^?]+)', unipin_url)
            if not match:
                logger.error(f"❌ [{request_id}] Invalid transaction URL")
                continue
            
            transaction_id = match.group(1)
            logger.info(f"✅ [{request_id}] Transaction ID: {transaction_id}")
            
            # Determine endpoint
            serial_prefix = serial[:4]
            endpoint_id = VOUCHER_ENDPOINT_MAP.get(serial_prefix)
            
            if not endpoint_id:
                REQUEST_STATS['failed'] += 1
                REQUEST_STATS['total'] += 1
                return f"❌ **Unknown serial prefix: {serial_prefix}**"
            
            logger.info(f"✅ [{request_id}] Endpoint ID: {endpoint_id}")
            
            # ⭐⭐⭐ OPTIMIZED UNIPIN FLOW - Get all tokens in ONE request! ⭐⭐⭐
            logger.info(f"⚡ [{request_id}] OPTIMIZED: Getting all tokens in ONE request (skipping /d)")
            
            tokens = await get_select_denom_and_extract_all_tokens(
                transaction_id, profile, 
                reuse_session=user_session.http_session_unipin  # ← SMART CONNECTION
            )
            
            if not tokens:
                logger.warning(f"❌ [{request_id}] Failed to get tokens")
                await asyncio.sleep(1)
                continue
            
            logger.info(f"✅ [{request_id}] Got all tokens in one shot!")
            
            # POST select_denomination
            await human_delay()
            step3_result = await post_select_denomination(
                transaction_id, serial,
                tokens['xsrf_token'],
                tokens['unipin_session'],
                tokens['csrf_token'], profile,
                reuse_session=user_session.http_session_unipin  # ← SMART CONNECTION
            )
            
            if not step3_result:
                logger.warning(f"❌ [{request_id}] POST select_denom failed")
                await asyncio.sleep(1)
                continue
            
            logger.info(f"✅ [{request_id}] Denomination selected")
            
            # Final redemption
            await human_delay()
            logger.info(f"🎯 [{request_id}] Submitting final redemption...")
            
            redemption_result = await redeem_voucher_final(
                transaction_id, endpoint_id, serial, pin,
                step3_result['xsrf_token'],
                step3_result['unipin_session'],
                tokens['csrf_token'], profile,
                reuse_session=user_session.http_session_unipin  # ← SMART CONNECTION
            )
            
            # Format response
            elapsed = time.time() - start_time
            product_name = get_product_name(serial)
            
            if redemption_result['success'] is True:
                status_emoji = "✓"
                status_text = "SUCCESS ✅"
                REQUEST_STATS['success'] += 1
                logger.info(f"🎉 [{request_id}] SUCCESS in {elapsed:.2f}s")
            else:
                status_emoji = "🅧"
                status_text = "FAILED ❌"
                REQUEST_STATS['failed'] += 1
                logger.warning(f"❌ [{request_id}] FAILED: {redemption_result['message']}")
            
            REQUEST_STATS['total'] += 1
            
            result = f"""```
{status_text}
1 voucher Processed
┌────────────────────┐
│ UID: {uid}
│ FF Name: {player_info.get('nickname', 'N/A')}
└────────────────────┘
│ Voucher Results:
│ Voucher 1: {serial} {pin} ({product_name}) {status_emoji}
"""

            if not redemption_result['success']:
                result += f"│ Error: {redemption_result['message']}\n"

            result += f"""┌─────────────────────┐
│ Voucher Type:-
│ 1) {product_name}
│ Status: {'Success' if redemption_result['success'] else 'Failed'}
│ Duration: {elapsed:.2f}s
└─ Powered by {_dev_credit()} ───┘```

Developed by {_dev_credit()}"""
            
            return result
        
        # All attempts failed
        REQUEST_STATS['failed'] += 1
        REQUEST_STATS['total'] += 1
        
        return f"""```❌ Failed after 3 attempts

⚠️ Please try again.
🍪 Cookie pool: {await COOKIE_POOL.get_pool_size()}```

Developed by {_dev_credit()}"""
    
    except Exception as e:
        logger.error(f"💥 [{request_id}] Exception: {e}", exc_info=True)
        REQUEST_STATS['failed'] += 1
        REQUEST_STATS['total'] += 1
        return f"""```❌ Error occurred

{str(e)}

⚠️ Please try again.```

Developed by {_dev_credit()}"""
    
    finally:
        # ⭐ CLOSE HTTP SESSIONS (cleanup)
        if user_session.http_session:
            await user_session.http_session.close()
            logger.info(f"🧹 [{request_id}] Closed Garena session")
        if user_session.http_session_unipin:
            await user_session.http_session_unipin.close()
            logger.info(f"🧹 [{request_id}] Closed UniPin session")
        
        # ⭐ CLEANUP SESSION (prevents memory leaks)
        cleanup_user_session(request_id)


async def process_multiple_vouchers_sequential(
    uid: str, 
    vouchers: List[Tuple[str, str]], 
    region: str = 'MY',
    user_id: int = 0
) -> str:
    """
    Process multiple vouchers in TRUE PARALLEL mode
    Each voucher gets completely isolated session
    """
    start_time = time.time()
    
    max_concurrent = BATCH_CONFIG['max_concurrent']
    
    logger.info(f"🎯 [User {user_id}] TRUE PARALLEL: {len(vouchers)} vouchers, {max_concurrent} concurrent")
    
    # Get player info ONCE just for display name and region validation
    profile = get_browser_profile()
    temp_cookie = await COOKIE_POOL.acquire_cookie(user_id)
    
    player_info = {}
    if temp_cookie:
        login_result = await get_player_info_and_session(uid, region, temp_cookie, profile)
        if login_result:
            player_info = login_result['player_info']
            
            # ⭐ NEW: Check for errors before processing multiple vouchers
            if 'error' in player_info:
                error_type = player_info['error']
                
                if error_type == 'invalid_id':
                    return f"```❌ UID is invalid\n\nPlease check your UID and try again.```\n\nDeveloped by {_dev_credit()}"
                
                elif error_type == 'error_role_region':
                    return f"```❌ Inaccurate Region!\n\nUnable to determine player region.```\n\nDeveloped by {_dev_credit()}"
                
                else:
                    return f"```❌ Login Error: {error_type}\n\nPlease try again.```\n\nDeveloped by {_dev_credit()}"
            
            # ⭐ NEW: Check if region is BD
            player_region = player_info.get('region', '').upper()
            
            if player_region != 'BD':
                return f"""```❌ Only BD region supports Unipin top-up

Your FF ID region: {player_region}
Nickname: {player_info.get('nickname', 'N/A')}

⚠️ This service only works for Bangladesh region accounts.```

Developed by {_dev_credit()}"""
    
    # Process vouchers in parallel batches
    all_results = []
    
    for i in range(0, len(vouchers), max_concurrent):
        chunk = vouchers[i:i + max_concurrent]
        logger.info(f"🚀 [User {user_id}] Batch {i//max_concurrent + 1}: Processing {len(chunk)} vouchers SIMULTANEOUSLY")
        
        # Create isolated tasks
        tasks = [
            process_single_voucher_completely_isolated(
                uid, serial, pin, region, user_id, i + idx + 1
            )
            for idx, (serial, pin) in enumerate(chunk)
        ]
        
        # Run truly in parallel
        batch_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Handle exceptions
        for idx, result in enumerate(batch_results):
            if isinstance(result, Exception):
                logger.error(f"[User {user_id}] Voucher {i+idx+1} exception: {result}")
                all_results.append({
                    'serial': chunk[idx][0],
                    'pin': chunk[idx][1],
                    'success': False,
                    'message': f'Exception: {str(result)}',
                    'product': get_product_name(chunk[idx][0])
                })
            else:
                all_results.append(result)
    
    # Format results
    elapsed = time.time() - start_time
    success_count = sum(1 for r in all_results if r['success'])
    failed_count = len(all_results) - success_count
    
    if success_count == len(all_results):
        status_line = "SUCCESS ✅"
    elif failed_count == len(all_results):
        status_line = "FAILED ❌"
    else:
        status_line = "PARTIAL ⚠️"
    
    response = f"""```
{status_line}
{len(all_results)} vouchers Processed 
┌────────────────────┐
│ UID: {uid}
│ FF Name: {player_info.get('nickname', 'N/A')}
└────────────────────┘
│ Voucher Results:
"""

    for idx, result in enumerate(all_results, 1):
        emoji = "✓" if result['success'] else "🅧"
        response += f"│ Voucher {idx}: {result['serial']} {result['pin']} ({result['product']}) {emoji}\n"
        
        if not result['success']:
            response += f"│ Error: {result['message']}\n"

    voucher_types = {}
    for result in all_results:
        product = result['product']
        voucher_types[product] = voucher_types.get(product, 0) + 1

    response += "┌─────────────────────┐\n"
    response += "│ Voucher Type:-\n"
    for idx, (product, count) in enumerate(voucher_types.items(), 1):
        response += f"│ {idx}) {product}\n"

    response += f"│ Status: {'Success' if success_count == len(all_results) else 'Failed' if failed_count == len(all_results) else 'Partial'}\n"
    response += f"│ Duration: {elapsed:.2f}s\n"
    response += f"└─ Powered by {_dev_credit()} ───┘```\n\n"
    response += f"Developed by {_dev_credit()}"
    
    REQUEST_STATS['success'] += success_count
    REQUEST_STATS['failed'] += failed_count
    REQUEST_STATS['total'] += len(all_results)
    
    return response
    
def register(client, prefix):
    """Register Garena command"""
    global COOKIE_GENERATOR_TASK, PROXY_LIST, PROXY_LIST_UNIPIN, COOKIE_CONFIG
    
    import os
    from telethon import events
    
    # ======= NEW: Load Admin IDs from environment =======
    ADMIN_IDS = []
    admin_ids_env = os.getenv('ADMIN_IDS', '').strip()
    if admin_ids_env:
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_env.split(',') if id.strip().isdigit()]
            logger.info(f"👑 Loaded {len(ADMIN_IDS)} admin IDs: {ADMIN_IDS}")
        except Exception as e:
            logger.error(f"Failed to parse ADMIN_IDS: {e}")
    
    # Helper function to check if user is admin
    async def is_admin(event):
        """Check if user is admin"""
        user_id = event.sender_id
        
        if user_id in ADMIN_IDS:
            logger.info(f"👑 Admin user {user_id} - allowing access")
            return True
        
        logger.warning(f"❌ Non-admin {user_id} tried to access admin command")
        await event.respond("```❌ Admin only command!```")
        return False
    
    # Helper function to check if user can use bot
    async def can_use_bot(event):
        """Check if user can use the bot (admin, regular user, or in group)"""
        user_id = event.sender_id
        
        # Admin can use anywhere
        if user_id in ADMIN_IDS:
            logger.info(f"👑 Admin user {user_id} - allowing access")
            return True
        
        # Check if regular user (works in groups AND private chat)
        if is_regular_user(user_id):
            logger.info(f"✅ Regular user {user_id} - allowing access")
            return True
        
        # Check if message is in a group
        if event.is_group:
            # Get the group ID (negative number)
            group_id = event.chat_id
            if is_regular_user(group_id):
                logger.info(f"✅ Authorized group {group_id} - allowing access")
                return True
        
        # ⭐ SILENT REJECTION - No annoying message
        logger.warning(f"❌ Unauthorized user/group {user_id} - silent block")
        return False
    # ====================================================
    
    # Load configuration
    COOKIE_CONFIG['max_pool_size'] = int(os.getenv('COOKIE_MAX_POOL', '100'))
    COOKIE_CONFIG['min_pool_size'] = int(os.getenv('COOKIE_MIN_POOL', '50'))
    COOKIE_CONFIG['generation_batch'] = int(os.getenv('COOKIE_BATCH_SIZE', '10'))
    COOKIE_CONFIG['enabled'] = os.getenv('COOKIE_GENERATOR', 'true').lower() == 'true'
    
    # Load Garena proxies
    proxy_list_env = os.getenv('PROXY_LIST', '').strip()
    if proxy_list_env:
        PROXY_LIST = [p.strip() for p in proxy_list_env.split(',') if p.strip()]
    
    proxy_url = os.getenv('PROXY_URL', '').strip()
    if proxy_url and not PROXY_LIST:
        PROXY_LIST = [proxy_url]
    
    # ⭐ NEW: Load UniPin proxies
    proxy_list_unipin_env = os.getenv('PROXY_LIST_UNIPIN', '').strip()
    if proxy_list_unipin_env:
        PROXY_LIST_UNIPIN = [p.strip() for p in proxy_list_unipin_env.split(',') if p.strip()]
    
    proxy_url_unipin = os.getenv('PROXY_URL_UNIPIN', '').strip()
    if proxy_url_unipin and not PROXY_LIST_UNIPIN:
        PROXY_LIST_UNIPIN = [proxy_url_unipin]
    
    logger.info(f"🌐 Loaded {len(PROXY_LIST)} Garena proxies")
    logger.info(f"🌐 Loaded {len(PROXY_LIST_UNIPIN)} UniPin proxies")
    logger.info(f"⚙️ Cookie config: Max={COOKIE_CONFIG['max_pool_size']}, Min={COOKIE_CONFIG['min_pool_size']}")
    
    # Prevent duplicate cookie generator background tasks across reloads
    if COOKIE_CONFIG['enabled']:
        if COOKIE_GENERATOR_TASK is None or COOKIE_GENERATOR_TASK.done():
            COOKIE_GENERATOR_TASK = asyncio.create_task(cookie_generator_worker(), name="cookie_generator")
            runtime.register_task("cookie_generator", COOKIE_GENERATOR_TASK, "DataDome cookie pool generator")
            logger.info("✅ Background cookie generator started")
        else:
            logger.info("ℹ️ Cookie generator already running")
    else:
        logger.info("⏸️ Background cookie generator disabled by configuration")
    
    # Cookie management commands
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookiepool$'))
    async def pool_status_handler(event):
        """Check cookie pool status - ADMIN ONLY"""
        # ADMIN CHECK
        if not await is_admin(event):
            raise events.StopPropagation
        
        count = count_invoice_ids()
        
        status_emoji = "✅" if count >= COOKIE_CONFIG['min_pool_size'] else "⚠️"
        generator_status = "🟢 Running" if COOKIE_CONFIG['enabled'] else "🔴 Stopped"
        
        response = f"""```
📊 DataDome Cookie Pool Status

🍪 Available Cookies: {count}/{COOKIE_CONFIG['max_pool_size']}
{status_emoji} Pool Status: {'Healthy' if count >= COOKIE_CONFIG['min_pool_size'] else 'Low'}
{generator_status} Generator: {'Active' if COOKIE_CONFIG['enabled'] else 'Paused'}

📈 Statistics:
├─ Success Rate: {REQUEST_STATS['success']/(REQUEST_STATS['total'] or 1)*100:.1f}%
├─ Total Requests: {REQUEST_STATS['total']}
├─ Successful: {REQUEST_STATS['success']}
└─ Failed: {REQUEST_STATS['failed']}

🌐 Garena Proxies: {len(PROXY_LIST)}
🌐 UniPin Proxies: {len(PROXY_LIST_UNIPIN)}
⚙️ Min Pool: {COOKIE_CONFIG['min_pool_size']}
⚙️ Max Pool: {COOKIE_CONFIG['max_pool_size']}
🎭 Browser Profiles: {len(BROWSER_PROFILES)}
└─ Powered by {_dev_credit()} ───┘```"""
        
        await event.respond(response)
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookiestop$'))
    async def stop_generator_handler(event):
        """Stop cookie generation - ADMIN ONLY"""
        # ADMIN CHECK
        if not await is_admin(event):
            raise events.StopPropagation
        
        COOKIE_CONFIG['enabled'] = False
        await event.respond(f"```🔴 Cookie generator stopped. Pool: {count_invoice_ids()}```")
        logger.info("⏸️ Cookie generator stopped")
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookiestart$'))
    async def start_generator_handler(event):
        """Start cookie generation - ADMIN ONLY"""
        # ADMIN CHECK
        if not await is_admin(event):
            raise events.StopPropagation
        
        COOKIE_CONFIG['enabled'] = True
        if COOKIE_GENERATOR_TASK is None or COOKIE_GENERATOR_TASK.done():
            COOKIE_GENERATOR_TASK = asyncio.create_task(cookie_generator_worker(), name="cookie_generator")
            runtime.register_task("cookie_generator", COOKIE_GENERATOR_TASK, "DataDome cookie pool generator")
        await event.respond(f"```🟢 Cookie generator started. Pool: {count_invoice_ids()}```")
        logger.info("▶️ Cookie generator started")
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookielimit\s+(\d+)(?:\s+(\d+))?$'))
    async def set_limit_handler(event):
        """Set cookie pool limits - ADMIN ONLY"""
        # ADMIN CHECK
        if not await is_admin(event):
            raise events.StopPropagation
        
        max_limit = int(event.pattern_match.group(1))
        min_limit = int(event.pattern_match.group(2)) if event.pattern_match.group(2) else max_limit // 2
        
        if min_limit >= max_limit:
            await event.respond("```❌ Min must be < Max!```")
            raise events.StopPropagation
        
        if max_limit > 1000 or min_limit < 10:
            await event.respond("```❌ Invalid! Max≤1000, Min≥10```")
            raise events.StopPropagation
        
        COOKIE_CONFIG['max_pool_size'] = max_limit
        COOKIE_CONFIG['min_pool_size'] = min_limit
        
        await event.respond(f"```⚙️ Limits updated: Min={min_limit}, Max={max_limit}```")
        logger.info(f"⚙️ Limits: Min={min_limit}, Max={max_limit}")
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookieclear$'))
    async def clear_pool_handler(event):
        """Clear cookie pool - ADMIN ONLY"""
        # ADMIN CHECK
        if not await is_admin(event):
            raise events.StopPropagation
        
        from firestoredb import delete_all_invoice_ids
        
        current = count_invoice_ids()
        delete_all_invoice_ids()
        
        await event.respond(f"```🗑️ Cleared {current} cookies```")
        logger.warning(f"🗑️ Pool cleared ({current} cookies)")
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}testcookie$'))
    async def test_cookie_handler(event):
        """Test cookie generation - ADMIN ONLY"""
        if not await is_admin(event):
            raise events.StopPropagation
        
        await event.respond("```🧪 Testing cookie generation...```")
        
        cookie = await generate_datadome_cookie('MY')
        
        if cookie:
            await event.respond(f"```✅ Generated cookie successfully!\n\nCookie: {cookie[:40]}...\nLength: {len(cookie)} chars```")
        else:
            await event.respond("```❌ Cookie generation failed\n\nCheck logs for details```")
        
        raise events.StopPropagation
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}cookiehelp$'))
    async def help_handler(event):
        """Show help"""
        # Regular users can see help in groups, admins anywhere
        if not await can_use_bot(event):
            raise events.StopPropagation
        
        user_id = event.sender_id
        is_user_admin = user_id in ADMIN_IDS
        
        admin_commands = ""
        if is_user_admin:
            admin_commands = f"""
👑 Admin Commands:
• {prefix}cookiepool - Pool status
• {prefix}cookiestart/stop - Control generator
• {prefix}cookielimit <max> [min] - Set limits
• {prefix}cookieclear - Clear pool
• {prefix}testcookie - Test cookie generation
"""
        
        response = f"""```
📚 Garena Voucher Bot

✨ FEATURES:
• Single browser profile per flow
• Consistent fingerprinting
• TRUE PARALLEL processing ({BATCH_CONFIG['max_concurrent']} concurrent)
• Group chat only (admins anywhere)

USAGE:
1️⃣ UID Lookup: Send UID
   Example: 2716319203

2️⃣ Single Voucher:
   UID
   SERIAL PIN
   
   Example:
   2716319203
   BDMB-S-S-02611542 5414-3515-3911-6346

3️⃣ Multiple Vouchers (PARALLEL):
   UID
   SERIAL1 PIN1
   SERIAL2 PIN2
   
   Example:
   2716319203
   BDMB-S-S-02611542 5414-3515-3911-6346
   UPBD-G-S-03534956 3671-4415-6259-7235
{admin_commands}
🎭 Browser Profiles: {len(BROWSER_PROFILES)}
🌐 Garena Proxies: {len(PROXY_LIST)}
🌐 UniPin Proxies: {len(PROXY_LIST_UNIPIN)}
⚙️ Config: Max={COOKIE_CONFIG['max_pool_size']}, Min={COOKIE_CONFIG['min_pool_size']}
{'🟢 Active' if COOKIE_CONFIG['enabled'] else '🔴 Paused'}
└─ Powered by {_dev_credit()} ───┘```"""
        
        await event.respond(response)
        raise events.StopPropagation
    
    # Voucher handler (catches remaining messages)
    @client.on(events.NewMessage())
    async def voucher_handler(event):
        """Handle both UID lookup and voucher redemption"""
        text = event.message.text
        
        if not text:
            return
        
        text = text.strip()
        
        # Skip commands
        if text.startswith(prefix):
            return
        
        # ⭐ NEW: Skip messages that look like order confirmations or receipts
        skip_patterns = [
            'ORDER DELIVERED',
            'DUE ORDER',
            'Order ID',
            'TOPUP DONE',
            'Status',
            'Duration',
            'Powered by',
            'Price Calculation',
            'Total',
            'BDT',
            '━━━',
            '┌──',
            '└──',
            '│',
            'Admin Order',
        ]
        
        # Check if message contains any skip patterns
        text_upper = text.upper()
        for pattern in skip_patterns:
            if pattern.upper() in text_upper:
                logger.info(f"⏭️ Skipping message - contains '{pattern}'")
                return
        
        # Skip if message has too many vouchers (likely a list/receipt)
        # Count how many serial patterns exist
        serial_count = len(re.findall(r'[A-Z]{4}-[A-Z]-[A-Z]-\d{8}', text))
        if serial_count > 5:
            logger.info(f"⏭️ Skipping message - contains {serial_count} serials (likely a receipt)")
            return
        
        # Skip if too long or contains URLs
        if len(text) > 500 or 'http' in text.lower():
            return
        
        # Parse voucher format FIRST so unrelated messages (e.g. bare UIDs, math) are not blocked
        parsed = parse_voucher_input(text)
        if not parsed:
            return

        # Check permissions (silent rejection if unauthorized)
        if not await can_use_bot(event):
            raise events.StopPropagation

        user_id = event.sender_id
        logger.info(f"📨 User {user_id} processing voucher input")

        if parsed:
            uid, vouchers = parsed
            
            # ⭐⭐⭐ CHECK IF USER IS ADMIN ⭐⭐⭐
            is_user_admin = user_id in ADMIN_IDS
            
            # ⭐⭐⭐ ENFORCE 1 VOUCHER LIMIT FOR NON-ADMINS ⭐⭐⭐
            if len(vouchers) > 1 and not is_user_admin:
                # Non-admin trying to redeem multiple vouchers
                await event.respond(
                    "```❌ PREMIUM FEATURE REQUIRED\n\n"
                    "Multiple voucher redemption is only available for premium users.\n\n"
                    f"You sent: {len(vouchers)} vouchers\n"
                    "Free users can redeem 1 voucher at a time.\n\n"
                    "💎 Upgrade to Premium to unlock:\n"
                    "✓ Batch redemption (unlimited vouchers)\n"
                    "✓ Faster processing\n"
                    "✓ Priority support\n\n"
                    "Contact admin to upgrade!```"
                )
                raise events.StopPropagation
            
            try:
                if len(vouchers) == 1:
                    # Single voucher - available for everyone (admins + regular users)
                    serial, pin = vouchers[0]
                    status_msg = await event.respond("```🔄 Processing voucher redemption...```")
                    
                    # ⭐ PASS user_id FOR SESSION ISOLATION
                    response = await process_voucher_redemption(uid, serial, pin, user_id=user_id)
                    await status_msg.edit(response, link_preview=True)
                else:
                    # Multiple vouchers - ADMIN ONLY (already checked above)
                    status_msg = await event.respond(f"```🔄 Processing {len(vouchers)} vouchers in TRUE PARALLEL...```")
                    
                    # ⭐ PASS user_id FOR SESSION ISOLATION
                    response = await process_multiple_vouchers_sequential(uid, vouchers, user_id=user_id)
                    await status_msg.edit(response, link_preview=True)
                    
            except Exception as e:
                logger.error(f"Error processing vouchers for user {user_id}: {e}", exc_info=True)
                await status_msg.edit(f"```❌ An error occurred: {str(e)}\n\nPlease try again.```")
            
            raise events.StopPropagation
