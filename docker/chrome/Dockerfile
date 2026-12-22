# Headless Chrome for render_ui with fonts close to what phones use.
# The plain chromedp/headless-shell only ships DejaVu, which runs noticeably wider than
# the iOS/Android system fonts, so texts get cut off in screenshots that fit on the device.
FROM chromedp/headless-shell:latest
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-roboto fonts-noto-color-emoji fontconfig \
 && rm -rf /var/lib/apt/lists/*
COPY fonts.conf /etc/fonts/local.conf
RUN fc-cache -f
