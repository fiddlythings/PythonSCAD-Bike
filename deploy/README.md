# Serving the web version yourself

The web version is a static site. `tools/build_web.py` writes it to `dist/web/`;
this folder holds a container that serves it:

- `scadbike-web.Containerfile`: Caddy (`caddy:2-alpine`, pinned by digest) with
  `dist/web/` in `/srv`, run as the unprivileged user `caddy`;
- `Caddyfile.static`: its configuration, plain HTTP on port 8080.

## 1. Build the site

From the repository root:

```
uv run python tools/build_web.py
```

This downloads the pinned engine (PythonSCAD v1.2.2's WebAssembly release zip)
and checks it against `web/engine.lock.json`; set `SCADBIKE_ENGINE_DIR` to a
folder holding the three engine files to use those instead. The main README's
"Try it in the browser" has the details.

## 2. Build and run the image

From the repository root, with podman:

```
podman build -f deploy/scadbike-web.Containerfile -t scadbike-web .
podman run -d --name scadbike-web -p 127.0.0.1:8080:8080 scadbike-web
```

Docker takes the same commands (`docker build ...`, `docker run ...`). The image
holds the site as it was built, so rebuild the image after each site build.

Check it: `curl -I http://127.0.0.1:8080/` answers `200 OK` with
`Cache-Control: no-cache`, and the page at that address shows "Engine:
PythonSCAD ..." in its footer once the engine has loaded.

## 3. Put it behind HTTPS

The container speaks plain HTTP. To serve it to others, put any HTTPS reverse
proxy in front of port 8080 and pass its replies through unchanged. With Caddy,
for example:

```
scadbike.example.org {
	reverse_proxy 127.0.0.1:8080
}
```

The container already sends the large files compressed and sets the cache
header, so the proxy needs no compression or caching rules of its own.

## Caching, and why

Every file, the engine included, is served `Cache-Control: no-cache`. A browser
keeps its copy but asks on each visit whether it is still current; a file that
has not changed costs only a small "304 Not Modified" reply (each file has an
ETag). So a rebuilt page, or a new engine, shows at once, and a browser never
mixes old and new files.

## Using another static server

Serve `dist/web/` with:

- the right types: `.html` `text/html`, `.js` `text/javascript`, `.css`
  `text/css`, `.json` `application/json`, `.wasm` `application/wasm`, `.py` a
  text type such as `text/x-python`, `.data` `application/octet-stream`;
- `Cache-Control: no-cache` on every file;
- ideally, the pre-compressed siblings the build writes for every file of 100 KB
  or more (`.gz`, and `.br` when the `brotli` module is installed), sent with
  `Content-Encoding` to browsers that accept them. The engine is about 36 MB
  uncompressed and 12 MB gzipped.

## Testing a deployed copy

The web test suite runs against any copy, given its address:

```
SCADBIKE_WEB_URL=http://127.0.0.1:8080/ uv run --extra dev pytest -m web tests/e2e_web
```

Besides the browser tests, this checks the server's replies: the types,
compression, `no-cache` and "not modified" answers.
