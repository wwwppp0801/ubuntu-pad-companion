const security = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
};

function reply(body, status = 200, extra = {}) {
  return new Response(body, { status, headers: { ...security, ...extra } });
}

export default {
  async fetch(request, env) {
    if (!["GET", "HEAD"].includes(request.method)) {
      return reply("仅支持 GET / HEAD", 405, { Allow: "GET, HEAD" });
    }
    const path = new URL(request.url).pathname;
    let key;
    let manifest = false;
    if (/^\/api\/(stable|preview)\.json$/.test(path)) {
      key = `channels/${path.split("/").pop()}`;
      manifest = true;
    } else if (/^\/downloads\/(releases\/\d+\.\d+\.\d+|previews\/[a-f0-9]{40})\/[a-zA-Z0-9_.-]+$/.test(path)) {
      key = path.slice("/downloads/".length);
    } else if (path.startsWith("/api/") || path.startsWith("/downloads/")) {
      return reply("未找到下载", 404);
    } else {
      const response = await env.ASSETS.fetch(request);
      const headers = new Headers(response.headers);
      for (const [key, value] of Object.entries(security)) headers.set(key, value);
      return new Response(response.body, { status: response.status, headers });
    }
    try {
      const options = {};
      if (!manifest) {
        if (request.headers.has("if-none-match")) options.onlyIf = new Headers({
          "If-None-Match": request.headers.get("if-none-match"),
        });
        if (request.headers.has("range")) options.range = request.headers;
      }
      const object = request.method === "HEAD"
        ? await env.DOWNLOADS.head(key)
        : await env.DOWNLOADS.get(key, options);
      if (!object) return reply(manifest ? '{"error":"尚无通过验证的版本"}' : "文件不存在", 404, {
        "Content-Type": manifest ? "application/json; charset=utf-8" : "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
      });
      const headers = new Headers(security);
      object.writeHttpMetadata(headers);
      headers.set("ETag", object.httpEtag);
      headers.set("Cache-Control", manifest ? "no-store" : "public, max-age=31536000, immutable");
      if (manifest) headers.set("Content-Type", "application/json; charset=utf-8");
      if (!manifest) {
        headers.set("Content-Disposition", `attachment; filename="${key.split("/").pop()}"`);
        headers.set("Accept-Ranges", "bytes");
      }
      if (request.method === "HEAD") {
        if (request.headers.get("if-none-match") === object.httpEtag) {
          return new Response(null, { status: 304, headers });
        }
        headers.set("Content-Length", object.size);
        return new Response(null, { headers });
      }
      if (!("body" in object)) return new Response(null, { status: 304, headers });
      if (object.range) {
        const start = object.range.offset ?? Math.max(0, object.size - object.range.suffix);
        const length = object.range.length ?? Math.min(object.range.suffix, object.size);
        headers.set("Content-Range", `bytes ${start}-${start + length - 1}/${object.size}`);
        headers.set("Content-Length", length);
        return new Response(object.body, { status: 206, headers });
      }
      headers.set("Content-Length", object.size);
      return new Response(object.body, { headers });
    } catch {
      return reply("下载暂时不可用，请稍后重试", 503, { "Cache-Control": "no-store" });
    }
  },
};
