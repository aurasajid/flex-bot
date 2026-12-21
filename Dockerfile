# ═══════════════════════════════════════════════════════════
#                    FLASH-UCBOT DOCKERFILE
#                  Production-Ready Container
# ═══════════════════════════════════════════════════════════

FROM python:3.11-slim

# ═══════════════════════════════════════════════════════════
#                    METADATA
# ═══════════════════════════════════════════════════════════

LABEL maintainer="Flex Solutions"
LABEL description="UCBOT - Telegram Userbot with Auto-Loading Commands & Admin Panel"
LABEL version="2.0"

# ═══════════════════════════════════════════════════════════
#                    ENVIRONMENT VARIABLES
# ═══════════════════════════════════════════════════════════

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# ═══════════════════════════════════════════════════════════
#                    WORKING DIRECTORY
# ═══════════════════════════════════════════════════════════

WORKDIR /app

# ═══════════════════════════════════════════════════════════
#                    SYSTEM DEPENDENCIES
# ═══════════════════════════════════════════════════════════

RUN apt-get update && apt-get install -y --no-install-recommends \
    # Build essentials
    gcc \
    g++ \
    # Git for version control (optional for auto-update features)
    git \
    # Useful utilities
    curl \
    wget \
    # Timezone data
    tzdata \
    # Clean up
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /tmp/* \
    && rm -rf /var/tmp/*

# ═══════════════════════════════════════════════════════════
#                    PYTHON DEPENDENCIES
# ═══════════════════════════════════════════════════════════

# Copy requirements first (Docker layer caching optimization)
COPY requirements.txt .

# Install Python packages
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt

# ═══════════════════════════════════════════════════════════
#                    COPY APPLICATION FILES
# ═══════════════════════════════════════════════════════════

# Copy application packages & modules
COPY main.py session.py api_routes.py firestoredb.py ./
COPY config/ ./config/
COPY database/ ./database/
COPY services/ ./services/
COPY utils/ ./utils/
COPY admin/ ./admin/
COPY commands/ ./commands/

# Create __init__.py if not exists
RUN touch commands/__init__.py 2>/dev/null || true

# ═══════════════════════════════════════════════════════════
#                    CREATE NECESSARY DIRECTORIES
# ═══════════════════════════════════════════════════════════

RUN mkdir -p /app/logs \
    && chmod -R 755 /app

# ═══════════════════════════════════════════════════════════
#                    GIT CONFIGURATION (OPTIONAL)
# ═══════════════════════════════════════════════════════════

# Only needed if you plan to use git pull for updates
RUN git config --global --add safe.directory /app 2>/dev/null || true

# ═══════════════════════════════════════════════════════════
#                    HEALTH CHECK
# ═══════════════════════════════════════════════════════════

# Simple health check - verifies Python and main files exist
HEALTHCHECK --interval=60s \
            --timeout=10s \
            --start-period=40s \
            --retries=3 \
    CMD python -c "import os; exit(0 if os.path.exists('main.py') else 1)" || exit 1

# ═══════════════════════════════════════════════════════════
#                    TIMEZONE SETUP (OPTIONAL)
# ═══════════════════════════════════════════════════════════

# Set timezone (change to your preference)
ENV TZ=Asia/Dhaka
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && \
    echo $TZ > /etc/timezone

# ═══════════════════════════════════════════════════════════
#                    USER SETUP (SECURITY)
# ═══════════════════════════════════════════════════════════

# Create non-root user for security (optional but recommended)
# RUN useradd -m -u 1000 botuser && \
#     chown -R botuser:botuser /app
# USER botuser

# ═══════════════════════════════════════════════════════════
#                    STARTUP COMMAND
# ═══════════════════════════════════════════════════════════

EXPOSE 8080

# Run the bot with unbuffered output (-u flag)
CMD ["python", "-u", "main.py"]

# ═══════════════════════════════════════════════════════════
#                    BUILD INFORMATION
# ═══════════════════════════════════════════════════════════

# To build this image:
#   docker build -t flash-ucbot:latest .
#
# To run with .env file:
#   docker run -d --name flash-ucbot --env-file .env flash-ucbot:latest
#
# To run with environment variables:
#   docker run -d --name flash-ucbot \
#     -e API_ID=your_api_id \
#     -e API_HASH=your_api_hash \
#     -e SESSION_STRING=your_session \
#     flash-ucbot:latest
#
# To view logs:
#   docker logs -f flash-ucbot
#
# To restart:
#   docker restart flash-ucbot
