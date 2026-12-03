const security = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
};

function reply(body, status = 200, extra = {}) {
  return new Response(body, { status, headers: { ...security, ...extra } });
}

function matchesEtag(value, etag) {
  return value?.split(",").some(part => part.trim() === "*" || part.trim().replace(/^W\//, "") === etag) ?? false;
}

function parseRange(value, size) {
  const match = /^bytes=(\d*)-(\d*)$/.exec(value);
  if (!match || (!match[1] && !match[2]) || size === 0) return null;
  const first = match[1] ? Number(match[1]) : null;
  const last = match[2] ? Number(match[2]) : null;
  if ([first, last].some(number => number !== null && !Number.isSafeInteger(number))) return null;
  if (first === null) {
    if (last === 0) return null;
    const length = Math.min(last, size);
    return { offset: size - length, length };
  }
  if (first >= size || (last !== null && last < first)) return null;
  return { offset: first, length: Math.min(last ?? size - 1, size - 1) - first + 1 };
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
      // 下载先查完整大小以校验范围；频道直接全量读，永不使用条件/范围查询。
      let object = request.method === "HEAD" || !manifest
        ? await env.DOWNLOADS.head(key)
        : await env.DOWNLOADS.get(key);
      if (!object) return reply(manifest ? '{"error":"尚无通过验证的版本"}' : "文件不存在", 404, {
        "Content-Type": manifest ? "application/json; charset=utf-8" : "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
      });
      const headers = new Headers(security);
      object.writeHttpMetadata(headers);
      headers.delete("Content-Range");
      headers.delete("Content-Length");
      headers.set("ETag", object.httpEtag);
      headers.set("Cache-Control", manifest ? "no-store" : "public, max-age=31536000, immutable");
      if (manifest) headers.set("Content-Type", "application/json; charset=utf-8");
      if (!manifest) {
        headers.set("Content-Disposition", `attachment; filename="${key.split("/").pop()}"`);
        headers.set("Accept-Ranges", "bytes");
      }
      if (!manifest && matchesEtag(request.headers.get("if-none-match"), object.httpEtag)) {
        return new Response(null, { status: 304, headers });
      }
      // HEAD 忽略 Range，返回与全量 GET 一致的元数据，不读取对象体。
      if (request.method === "HEAD") {
        headers.set("Content-Length", object.size);
        return new Response(null, { headers });
      }
      let range;
      const ifRange = request.headers.get("if-range");
      if (!manifest && request.headers.has("range") && (!ifRange || ifRange === object.httpEtag)) {
        range = parseRange(request.headers.get("range"), object.size);
        if (!range) {
          headers.set("Content-Range", `bytes */${object.size}`);
          headers.set("Cache-Control", "no-store");
          return new Response(null, { status: 416, headers });
        }
      }
      if (!manifest) {
        object = await env.DOWNLOADS.get(key, range ? { range } : undefined);
        if (!object || !("body" in object)) return reply("下载对象已变更，请重试", 503, { "Cache-Control": "no-store" });
      }
      // R2 全量 GET 也可能带 range={offset:0,length:size}，不能据此决定 206。
      if (range) {
        headers.set("Content-Range", `bytes ${range.offset}-${range.offset + range.length - 1}/${object.size}`);
        headers.set("Content-Length", range.length);
        return new Response(object.body, { status: 206, headers });
      }
      headers.set("Content-Length", object.size);
      return new Response(object.body, { headers });
    } catch {
      return reply("下载暂时不可用，请稍后重试", 503, { "Cache-Control": "no-store" });
    }
  },
};
