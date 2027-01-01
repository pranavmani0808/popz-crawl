# Use Python 3.11 slim image as base
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies required for Playwright and Chrome
RUN apt-get update && apt-get install -y \
    wget \
    gnupg \
    ca-certificates \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libatspi2.0-0 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libwayland-client0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better layer caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright system dependencies for all browsers (requires root)
RUN playwright install-deps

# Create a non-root user to run the application
RUN groupadd -r popz-crawl && useradd -r -g popz-crawl -u 1000 popz-crawl \
    && mkdir -p /home/popz-crawl && chown -R popz-crawl:popz-crawl /home/popz-crawl

# Copy application code
COPY --chown=popz-crawl:popz-crawl . .

# Create directory for user database if it doesn't exist
RUN mkdir -p /app/data && chown -R popz-crawl:popz-crawl /app/data

# Change ownership of the entire app directory
RUN chown -R popz-crawl:popz-crawl /app

# Switch to non-root user
USER popz-crawl

# Install all Playwright browsers as non-root user (installs to /home/popz-crawl/.cache/ms-playwright)
RUN playwright install

# Expose Flask port
EXPOSE 5000

# Set environment variables
ENV FLASK_APP=main.py
ENV PYTHONUNBUFFERED=1

# Run the application
# The command is handled by docker-compose.yml
CMD ["python", "main.py"]
