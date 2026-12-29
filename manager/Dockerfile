# syntax=docker/dockerfile:1
FROM docker:28-cli AS worker
RUN apk add --no-cache python3 bash openssl iproute2 util-linux coreutils curl ca-certificates 'cmd:findmnt' \
    && docker compose version && findmnt --version
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /opt/mediabox
COPY lib/ lib/
COPY modules/ modules/
COPY ovpn/check.py ovpn/check.py
COPY homer_assets/icons/ homer_assets/icons/
COPY legacy-migration-prep.sh compose.base.yml ./
COPY manager/init.py manager/init.py
RUN chmod -R a+rX /opt/mediabox
ENTRYPOINT ["python3"]
CMD ["/opt/mediabox/lib/worker.py"]

FROM python:3.13-alpine AS web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
COPY web/ /site/
COPY homer_assets/icons/ /icons/
COPY webserver/ /server/
RUN chmod -R a+rX /server /site /icons
ENTRYPOINT ["python3","/server/server.py"]
