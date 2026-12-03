import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/worker.js";

function env(object = null) {
  const keys = [];
  return {
    keys,
    DOWNLOADS: {
      async get(key, options) { keys.push([key, options]); return object; },
      async head(key) { keys.push([key]); return object; },
    },
    ASSETS: { async fetch() { return new Response("page"); } },
  };
}

function object(body, range) {
  return { body, size: body.length, httpEtag: '"hash"', range,
    writeHttpMetadata(headers) { headers.set("Content-Type", "application/octet-stream"); } };
}

test("频道只映射到固定对象，未发布时返回 404 且不缓存", async () => {
  const binding = env();
  const response = await worker.fetch(new Request("https://pad.wangp.org/api/stable.json"), binding);
  assert.equal(response.status, 404);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal(binding.keys[0][0], "channels/stable.json");
});

test("下载流、附件头与 HEAD", async () => {
  const binding = env(object("package"));
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  const response = await worker.fetch(new Request(url), binding);
  assert.equal(await response.text(), "package");
  assert.match(response.headers.get("content-disposition"), /test.deb/);
  assert.match(response.headers.get("cache-control"), /immutable/);
  assert.equal(binding.keys[0][0], "releases/0.1.0/test.deb");
  const head = await worker.fetch(new Request(url, { method: "HEAD" }), binding);
  assert.equal(await head.text(), "");
  assert.equal(head.headers.get("content-length"), "7");
});

test("不暴露任意 R2 key 或接受写操作", async () => {
  for (const path of ["/downloads/private/token", "/downloads/releases/0.1.0/a%2fb", "/api/unknown.json"]) {
    const binding = env();
    assert.equal((await worker.fetch(new Request(`https://pad.wangp.org${path}`), binding)).status, 404);
    assert.equal(binding.keys.length, 0);
  }
  assert.equal((await worker.fetch(new Request("https://pad.wangp.org/", { method: "POST" }), env())).status, 405);
});

test("静态页面拥有 CSP 等安全头", async () => {
  const response = await worker.fetch(new Request("https://pad.wangp.org/"), env());
  assert.equal(await response.text(), "page");
  assert.match(response.headers.get("content-security-policy"), /default-src 'self'/);
});

test("Range 下载和条件请求", async () => {
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  const value = object("package", { offset: 1, length: 3 });
  value.body = "ack";
  const binding = env(value);
  const partial = await worker.fetch(new Request(url, { headers: { Range: "bytes=1-3" } }), binding);
  assert.equal(partial.status, 206);
  assert.equal(partial.headers.get("content-range"), "bytes 1-3/7");
  assert.equal(await partial.text(), "ack");
  delete value.body;
  const cached = await worker.fetch(new Request(url, { headers: { "If-None-Match": '"hash"' } }), binding);
  assert.equal(cached.status, 304);
});

test("R2 故障不泄露内部错误", async () => {
  const binding = env();
  binding.DOWNLOADS.get = async () => { throw new Error("private"); };
  const response = await worker.fetch(new Request("https://pad.wangp.org/api/preview.json"), binding);
  assert.equal(response.status, 503);
  assert.doesNotMatch(await response.text(), /private/);
});
