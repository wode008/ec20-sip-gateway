FROM node:22.21.1-bookworm-slim AS frontend
WORKDIR /src
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm test && npm run build

FROM golang:1.25.5-bookworm AS backend
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd ./cmd
COPY deploy/asterisk/extensions.conf ./deploy/asterisk/extensions.conf
COPY deploy/asterisk/patch_quectel.py ./deploy/asterisk/patch_quectel.py
RUN go test ./...
RUN CGO_ENABLED=1 go build -trimpath -o /gateway ./cmd/gateway

FROM debian:bookworm-slim AS asterisk-build
ARG ASTERISK_VERSION=22.12.0
ARG QUECTEL_COMMIT=005f74f11a8bac5102e17a6d092136f20336f4db
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential autoconf automake libtool pkg-config curl ca-certificates bzip2 patch python3 \
    libasound2-dev libsqlite3-dev libedit-dev libssl-dev libxml2-dev uuid-dev libjansson-dev zlib1g-dev
WORKDIR /build
RUN curl -fsSL "https://downloads.asterisk.org/pub/telephony/asterisk/releases/asterisk-${ASTERISK_VERSION}.tar.gz" -o asterisk.tgz \
    && echo 'f8b2ba98aac6c4ff3376bc0a2868bea6ed577ca684efb7ec739ae6e8ce6e35e2  asterisk.tgz' | sha256sum -c - \
    && tar -xf asterisk.tgz && mv "asterisk-${ASTERISK_VERSION}" asterisk
WORKDIR /build/asterisk
RUN ./configure --prefix=/usr --libdir=/usr/lib --sysconfdir=/etc --localstatedir=/var --with-pjproject-bundled \
    && make menuselect.makeopts \
    && menuselect/menuselect --disable BUILD_NATIVE --disable-category MENUSELECT_CORE_SOUNDS --disable-category MENUSELECT_MOH --disable-category MENUSELECT_EXTRA_SOUNDS menuselect.makeopts \
    && make -j"$(nproc)" && make install DESTDIR=/out && make install-headers
COPY deploy/asterisk/patch_sms_receipts.py /tmp/patch_sms_receipts.py
RUN python3 /tmp/patch_sms_receipts.py \
    && make -j"$(nproc)" && make install DESTDIR=/out
WORKDIR /build/driver
COPY deploy/asterisk/patch_quectel.py /tmp/patch_quectel.py
COPY tests/quectel_hangup_regression.py /tmp/quectel_hangup_regression.py
RUN curl -fsSL "https://codeload.github.com/biaide/asterisk-chan-quectel/tar.gz/${QUECTEL_COMMIT}" -o driver.tgz \
    && tar -xf driver.tgz --strip-components=1 \
    && python3 /tmp/quectel_hangup_regression.py . --patch /tmp/patch_quectel.py \
    && python3 /tmp/patch_quectel.py . \
    && ./bootstrap \
    && ./configure --with-astversion="${ASTERISK_VERSION}" --with-asterisk=/usr/include DESTDIR=/out/usr/lib/asterisk/modules \
    && make -j"$(nproc)" && make install \
    && install -Dm644 LICENSE.txt /out/usr/share/doc/chan-quectel/LICENSE.txt

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libasound2 libsqlite3-0 libedit2 libssl3 libxml2 libuuid1 libjansson4 zlib1g libcrypt1 \
    supervisor curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 gateway && useradd --uid 10001 --gid 10001 --no-create-home gateway \
    && install -d -o gateway -g gateway /etc/asterisk /config /data /var/lib/asterisk /var/log/asterisk /var/spool/asterisk /run/asterisk \
    && install -o gateway -g gateway /dev/null /config/.volume \
    && install -o gateway -g gateway /dev/null /data/.volume \
    && install -o gateway -g gateway /dev/null /var/lib/asterisk/.volume
COPY --from=asterisk-build /out/usr /usr
COPY --from=asterisk-build /out/var/lib/asterisk/documentation /usr/share/asterisk/documentation
COPY --from=backend /gateway /usr/local/bin/gateway
COPY --from=frontend /src/dist/ /web/
COPY deploy/asterisk/*.conf /etc/asterisk/
COPY --chmod=755 deploy/asterisk/start.sh /usr/local/bin/start-asterisk
COPY --chmod=644 deploy/supervisord.conf /etc/supervisor/conf.d/gateway.conf
USER 10001:10001
ENV TZ=UTC
HEALTHCHECK --interval=10s --timeout=3s --retries=6 CMD curl -fsS "http://${LAN_IP}:${WEB_PORT:-8080}/healthz" >/dev/null && asterisk -rx 'module show like chan_quectel.so' | grep -q Running
ENTRYPOINT ["/usr/bin/supervisord", "-n", "-c", "/etc/supervisor/conf.d/gateway.conf"]
