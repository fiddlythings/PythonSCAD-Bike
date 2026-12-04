# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

# The Sketch-A-Bike CAD web page as a static site (PRD FR-34): Caddy serves dist/web on port 8080,
# plain HTTP, for an HTTPS reverse proxy in front. Build dist/web first, then build the image
# from the repository root (see deploy/README.md):
#
#     podman build -f deploy/sabcad-web.Containerfile -t sabcad-web .
#
# The base image is caddy:2-alpine, pinned by the digest of its multi-platform index.
FROM docker.io/library/caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
# Caddy runs as the unprivileged user "caddy". The site and the Caddyfile stay root's, and
# readable by all (the build makes every file mode 644). Even with the admin endpoint off,
# Caddy writes its own state, so the user owns those two folders: /config/caddy (the
# autosaved config) and /data/caddy (an instance id and storage locks).
RUN addgroup -S caddy \
    && adduser -S -D -H -h /data/caddy -s /sbin/nologin -G caddy caddy \
    && chown caddy:caddy /config/caddy /data/caddy \
    && chmod 0755 /config/caddy /data/caddy
COPY deploy/Caddyfile.static /etc/caddy/Caddyfile
COPY dist/web/ /srv/
USER caddy
EXPOSE 8080
