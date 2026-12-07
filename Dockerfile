# check=skip=FromPlatformFlagConstDisallowed
# linux/amd64 only: Chrome for Testing has no linux/arm64 build.
FROM --platform=linux/amd64 python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG CHROME_VERSION=127.0.6533.119

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates unzip gcc libc6-dev sudo \
        xvfb xauth nftables iproute2 \
        libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0 libxcomposite1 \
        libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 libpango-1.0-0 libcairo2 libgtk-3-0 \
        fonts-liberation fonts-noto-cjk \
        texlive-latex-base texlive-latex-extra texlive-fonts-recommended cm-super dvipng \
    && rm -rf /var/lib/apt/lists/*

# Chrome version used in the paper
RUN curl -fsSL -o /tmp/chrome.zip \
        "https://storage.googleapis.com/chrome-for-testing-public/${CHROME_VERSION}/linux64/chrome-linux64.zip" \
    && unzip -q /tmp/chrome.zip -d /opt && rm /tmp/chrome.zip \
    && ln -s /opt/chrome-linux64/chrome /usr/local/bin/google-chrome

WORKDIR /artifact
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
