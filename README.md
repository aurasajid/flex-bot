# UCBOT — Telegram Userbot, Top-Up Engine & Admin Console

> Developed and maintained by **Flex Solutions** (configurable via `DEVELOPER_CREDIT` in `.env`).

---

## 1. Project Overview

UCBOT is a modular, production-ready Telegram userbot and operations platform built with **Telethon**, **FastAPI**, and **SQLite (WAL mode)**. It automates Free Fire diamond/UC top-ups, UniPin & Garena Shell voucher delivery, payment invoice verification, user credit/due accounting, AI customer assistance, and Free Fire UID/name lookups—controlled from a secured web-based Admin Panel and an authenticated REST API.

---

## 2. Features & Functionality

- **Modular Command Loader**: Automatically discovers and registers all enabled command modules in `commands/` with case-insensitive prefix matching.
- **Automatic Telegram Session Management (`session.py`)**: Validates existing `StringSession` tokens on startup, runs interactive phone/OTP/2FA authentication when needed, and persists `SESSION_STRING` to `.env` without clobbering unrelated settings.
- **3-Tier UID/Name Lookup System (`services/uid_checker.py`)**: Supports three independent Free Fire UID APIs with provider-specific JSON parsers, configurable priority ordering, per-API timeouts, TTL caching, persistent metrics, and automatic failover.
- **Web Admin Panel (`admin/`)** (17-section responsive control center with Dark/Light themes):
  - **Overview**: Bot connection status, runtime telemetry, user & inventory totals, UID pipeline health, and recent warnings/errors.
  - **User Management & Signup/Signout**: Search/filter users, create/edit/delete accounts, manage groups (`adduser`/`removeuser`/`groupchange`), toggle `Special` tiers, and view signup audit history.
  - **Balance & Baki Limit Management**: Decimal-safe credit/deduction/override with auditable `balance_history`, per-user Baki credit limits, utilization meters, access toggles, and `baki_limit_history`.
  - **Stock, Unipin Vouchers & Duplicate Cleanup**: Searchable/paginated voucher & shell inventory, bulk Unipin `BDMB`/`UPBD` auto-detect loader, single & bulk delete, CSV export, case-insensitive duplicate scanner, and safe cleanup keeping one valid record per code.
  - **Pricing & Payment Settings**: Manage normal/special rates (`rate`/`ratemanage`), toggle special customer pricing, load default product catalog, view `pricing_history`, and configure bKash/Nagad/Rocket/Upay/Bank/Binance accounts.
  - **Transaction Management**: Filterable financial audit log with before/after balances, customer/date/status filters, detail inspection, and CSV export.
  - **Telegram Command & Response Manager**: Auto-discovers commands and configures per-command `enabled`, `response_mode` (`admin_only`, `customers_only`, `everyone`, `disabled`), visibility, and custom response templates with dynamic placeholders—while enforcing admin authorization independently.
  - **Message Templates & Live Preview**: Customize Top-up Success, Top-up Failure, Unipin Voucher Delivery, Payment Success/Failure, Balance Addition/Deduction, and Due Cleared templates with `Decimal` precision, Unicode monospace digits (`𝟶-𝟿`), `Asia/Dhaka` timestamps, live Telegram-style preview, and strict voucher hiding on failures.
  - **UID Lookup APIs, Bot Settings, Activity Logs & System**: Toggle APIs, change priorities/timeouts/URLs, run diagnostic UID tests (without leaking source names to Telegram customers), manage command modules, inspect redacted runtime logs, and check SQLite health.
- **REST API (`api_routes.py`)**: API-key-protected endpoints (`/api/order/voucher`, `/api/order/shell`, `/api/order/topup`, `/api/order/status/{id}`, `/api/balance`, `/api/products`, `/api/uid-check/{uid}`).
- **Commerce & Accounting**: Multi-product UC/Shell orders, atomic code reservation, ZiniPay payment link creation & SMS verification, due (baki) credit limits, custom per-user rates, and broadcast/forward tools.

---

## 3. Project Directory Structure

```text
UCBOT/
├── main.py                     # Main entry point (bot, web server, lifecycle)
├── session.py                  # Automatic Telethon StringSession manager
├── api_routes.py               # Authenticated REST API endpoints (/api/*)
├── firestoredb.py              # Backwards-compatible database facade
├── requirements.txt            # Python dependencies
├── Dockerfile                  # Production container image
├── .env.example                # Safe environment configuration template
├── .env                        # Local environment configuration (gitignored)
├── .gitignore                  # Protects secrets, sessions, DBs, and logs
├── config/
│   ├── __init__.py
│   └── settings.py             # Centralized .env loader and startup validator
├── database/
│   ├── __init__.py             # Sync + async database interface
│   └── sqlite_db.py            # Thread-safe SQLite WAL engine & schema
├── services/
│   ├── __init__.py
│   ├── runtime.py              # Shared runtime state & task registry
│   ├── uid_checker.py          # 3-API UID lookup service with fallback & cache
│   ├── bot_operations.py       # Shared business logic for Telegram & Admin GUI
│   ├── command_manager.py      # Dynamic command permissions & custom responses
│   └── templates.py            # Decimal/Unicode transaction receipt templates
├── utils/
│   ├── __init__.py
│   ├── logging_config.py       # Rotating file, console & redacted ring-buffer logs
│   └── security.py             # scrypt hashing, HMAC sessions, CSRF & rate limit
├── admin/
│   ├── __init__.py
│   ├── app.py                  # FastAPI factory & security headers middleware
│   ├── routes.py               # Protected Admin Panel pages & APIs
│   └── templates/
│       ├── login.html          # Admin sign-in view
│       └── dashboard.html      # Full Admin Console UI
└── commands/                   # Auto-loaded Telegram command modules
    ├── __init__.py
    ├── cid.py                  # UID lookup (.cid / auto 7-12 digit lookup)
    ├── uc.py                   # Top-up (.tp) and UC voucher orders (.uc)
    ├── shell.py                # Shell purchases (.shell / .shellbaki)
    ├── redeem.py               # Direct Garena/UniPin voucher redemption
    ├── pay.py / verify.py      # ZiniPay payment creation & SMS verification
    ├── rateandproduct.py       # Live rate display & bulk product loader
    ├── ratemanage.py           # Global & special user rate management
    ├── apikey.py               # API key lifecycle commands
    └── ...                     # User, stock, balance, due, AI, and utility commands
```

---

## 4. Python Version Requirements

- **Python 3.10+** (verified on **Python 3.13**; Dockerfile targets **Python 3.11-slim**).

---

## 5. Dependency Installation

```bash
# Create and activate a virtual environment
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# Linux / macOS
source .venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 6. Telegram API Credential Setup

1. Visit [https://my.telegram.org](https://my.telegram.org) and sign in with your Telegram phone number.
2. Open **API development tools** and create an application.
3. Copy your numeric **App `api_id`** and **App `api_hash`**.
4. Get your numeric Telegram user ID (e.g., via `@userinfobot` or `.myinfo`) to add to `ADMIN_IDS`.

---

## 7. Environment Configuration

Copy `.env.example` to `.env` if you have not already, and configure your values:

```bash
cp .env.example .env
```

Key variables:
- `API_ID` / `API_HASH`: Required Telegram API credentials.
- `SESSION_STRING`: Leave blank on first run—`session.py` populates it automatically after login.
- `ADMIN_IDS`: Comma-separated Telegram numeric user IDs for bot admin commands.
- `COMMAND_PREFIX`: Command prefix (default `.`).
- `DEVELOPER_CREDIT`: Centralized developer branding string (default `Flex Solutions`).
- `DB_PATH`: SQLite database file path (default `data/database.db`).

---

## 8. Admin Panel Configuration

Configure the Admin Panel in `.env`:

```env
ADMIN_ENABLED=true
ADMIN_HOST=0.0.0.0
ADMIN_PORT=8080
ADMIN_USERNAME=admin
ADMIN_PASSWORD=change_this_password
# Optional: scrypt password hash (overrides ADMIN_PASSWORD when set)
ADMIN_PASSWORD_HASH=
# Optional: random secret for signing session cookies (recommended in production)
ADMIN_SECRET_KEY=
```

To generate a persistent `scrypt` password hash for `ADMIN_PASSWORD_HASH`:

```bash
python -c "from utils.security import hash_password; print(hash_password('your_strong_password'))"
```

Once running, access the Admin Console at `http://localhost:8080/admin`.

---

## 9. Automatic Telegram Session Generation

When `python main.py` starts:
1. It checks `SESSION_STRING` in `.env`.
2. If a valid session string exists, it reuses it immediately without prompting.
3. If `SESSION_STRING` is empty, invalid, or expired, `session.py` automatically prompts for:
   - `API_ID` and `API_HASH` (only if missing)
   - Your phone number with country code
   - The Telegram verification code
   - Your Two-Step Verification (2FA) password (hidden input, if enabled on the account)
4. Upon authentication, the `StringSession` is written directly into `.env` without modifying unrelated settings.

You can also run session setup standalone:

```bash
python session.py
```

---

## 10. Application Startup Instructions

**Standard startup (Telegram Bot + Admin Panel + REST API):**

```bash
python main.py
```

**Admin Panel & REST API only (without connecting Telegram):**

```bash
python main.py --admin-only
```

**Docker:**

```bash
docker build -t ucbot:latest .
docker run -d --name ucbot -p 8080:8080 --env-file .env -v ucbot_data:/app/data ucbot:latest
```

---

## 11. Configuring UID / Name-Fetching APIs

The UID lookup service (`services/uid_checker.py`) supports three configurable endpoints in priority order:

| Slot | Default URL | Environment Variable |
|------|-------------|----------------------|
| API 1 | `https://nahianx.shop/api/uid-check?uid={}` | `UID_API_1_URL` |
| API 2 | `https://topupkoro.com/api/checkuid?uid={}` | `UID_API_2_URL` |
| API 3 | `https://8035.pinbot.shop/api/web/uid-check?uid={}` | `UID_API_3_URL` |

Each provider uses a dedicated JSON parser because the three endpoints return different schemas (`raw_name`/`nickname`, `message`, and `name`/`ok`).

You can customize URLs, timeouts (`UID_API_TIMEOUT`), cache TTL (`UID_CACHE_TTL`), enable/disable toggles, and failover priorities either in `.env` or live inside **Admin Console -> UID APIs**.

---

## 12. Troubleshooting Common Errors

- **`TelegramSessionError: Valid SESSION_STRING is missing and no interactive terminal is available`**:
  Run `python session.py` locally in an interactive terminal first, then copy the generated `SESSION_STRING` to your server/Docker `.env`.
- **`AuthKeyError` or session expired**:
  Delete the old `SESSION_STRING` value from `.env` (or leave it empty) and restart `python main.py` to re-authenticate.
- **Database permission error**:
  Ensure `DB_PATH` points to a writable location (default `data/database.db`).
- **Admin login returns `429 Too Many Requests`**:
  Brute-force protection triggers after 5 consecutive failed attempts per IP for 5 minutes. Wait for the cooldown or restart the server.
- **UID lookup fails on all APIs**:
  Open **Admin Console -> UID APIs** to run a live UID probe, inspect `last_error` per API, increase timeout, or verify outbound HTTPS connectivity.

---

## 13. Security Recommendations

- Change `ADMIN_PASSWORD` immediately from `change_this_password`, and prefer setting `ADMIN_PASSWORD_HASH` (scrypt) plus a persistent `ADMIN_SECRET_KEY`.
- Never commit `.env`, `*.session`, `*.db`, or `logs/` to Git.
- Place the Admin Panel behind a TLS reverse proxy (Nginx / Caddy / Cloudflare) when exposing port `8080` over the internet.
- Restrict `ADMIN_IDS` strictly to trusted operator Telegram user IDs.

---

## 14. Developer Information

- **Developer / Maintainer**: `Flex Solutions` (configured via `DEVELOPER_CREDIT` in `.env`)
- Changing `DEVELOPER_CREDIT` in `.env` (or via the Admin Panel) dynamically updates developer attribution across bot commands, receipts, footers, and the Admin Console.
