import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/worker.js";

function env(object = null) {
  const keys = [];
  return {
    keys,
    DOWNLOADS: {
      async get(key, options) {
        keys.push([key, options]);
        if (options?.range && object) {
          const { offset, length } = options.range;
          return { ...object, body: object.body.slice(offset, offset + length), range: options.range };
        }
        return object;
      },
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
  const value = object("package", { offset: 0, length: 7 });
  const binding = env(value);
  const partial = await worker.fetch(new Request(url, { headers: { Range: "bytes=1-3" } }), binding);
  assert.equal(partial.status, 206);
  assert.equal(partial.headers.get("content-range"), "bytes 1-3/7");
  assert.equal(await partial.text(), "ack");
  assert.deepEqual(binding.keys[1][1], { range: { offset: 1, length: 3 } });
  delete value.body;
  const cached = await worker.fetch(new Request(url, { headers: { "If-None-Match": '"hash"' } }), binding);
  assert.equal(cached.status, 304);
});

test("真实 R2 全量 range 字段不能把普通 GET 或频道条件请求变成 206", async () => {
  for (const path of ["/api/preview.json", "/downloads/releases/0.1.0/manifest.json"]) {
    for (const headers of [{}, { "If-None-Match": '"different"' }]) {
      const response = await worker.fetch(new Request(`https://pad.wangp.org${path}`, { headers }), env(object("payload", { offset: 0, length: 7 })));
      assert.equal(response.status, 200);
      assert.equal(response.headers.get("content-range"), null);
      assert.equal(response.headers.get("content-length"), "7");
      assert.equal(await response.text(), "payload");
    }
  }
  for (const method of ["GET", "HEAD"]) {
    const binding = env(object("payload", { offset: 0, length: 7 }));
    const response = await worker.fetch(new Request("https://pad.wangp.org/api/preview.json", {
      method, headers: { "If-None-Match": '"hash"', Range: "bytes=1-2" },
    }), binding);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get("cache-control"), "no-store");
    assert.equal(response.headers.get("content-range"), null);
    assert.equal(binding.keys.length, 1);
    assert.equal(binding.keys[0][1], undefined);
  }
});

test("范围语义：后缀、开放终点和超长终点裁剪", async () => {
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  for (const [range, contentRange, body] of [
    ["bytes=-3", "bytes 4-6/7", "age"],
    ["bytes=4-", "bytes 4-6/7", "age"],
    ["bytes=4-999", "bytes 4-6/7", "age"],
    ["bytes=-999", "bytes 0-6/7", "package"],
  ]) {
    const response = await worker.fetch(new Request(url, { headers: { Range: range } }), env(object("package", { offset: 0, length: 7 })));
    assert.equal(response.status, 206);
    assert.equal(response.headers.get("content-range"), contentRange);
    assert.equal(await response.text(), body);
  }
});

test("无效、反向、多段和越界 Range 明确返回 416，不读取对象体", async () => {
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  for (const range of ["bytes=7-", "bytes=100-200", "bytes=4-2", "bytes=-0", "bytes=-", "bytes=0-1,3-4", "items=1-2", "bytes=9007199254740992-"]) {
    const binding = env(object("package"));
    const response = await worker.fetch(new Request(url, { headers: { Range: range } }), binding);
    assert.equal(response.status, 416, range);
    assert.equal(response.headers.get("content-range"), "bytes */7");
    assert.equal(binding.keys.length, 1);
  }
});

test("HEAD 忽略 Range；下载条件 GET/HEAD 支持弱 ETag、列表和星号", async () => {
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  const head = await worker.fetch(new Request(url, { method: "HEAD", headers: { Range: "bytes=900-" } }), env(object("package")));
  assert.equal(head.status, 200);
  assert.equal(head.headers.get("content-length"), "7");
  assert.equal(head.headers.get("content-range"), null);
  for (const method of ["GET", "HEAD"]) {
    for (const etag of ['W/"hash"', '"other", "hash"', "*"]) {
      const binding = env(object("package"));
      const response = await worker.fetch(new Request(url, { method, headers: { "If-None-Match": etag, Range: "bytes=900-" } }), binding);
      assert.equal(response.status, 304);
      assert.equal(await response.text(), "");
      assert.equal(binding.keys.length, 1);
    }
  }
});

test("If-Range 仅强 ETag 匹配时应用 Range，不匹配返回全量 200", async () => {
  const url = "https://pad.wangp.org/downloads/releases/0.1.0/test.deb";
  for (const etag of ['"other"', 'W/"hash"', "Wed, 01 Jan 2025 00:00:00 GMT"]) {
    const response = await worker.fetch(new Request(url, { headers: { Range: "bytes=1-2", "If-Range": etag } }), env(object("package", { offset: 0, length: 7 })));
    assert.equal(response.status, 200);
    assert.equal(await response.text(), "package");
  }
});

test("R2 故障不泄露内部错误", async () => {
  const binding = env();
  binding.DOWNLOADS.get = async () => { throw new Error("private"); };
  const response = await worker.fetch(new Request("https://pad.wangp.org/api/preview.json"), binding);
  assert.equal(response.status, 503);
  assert.doesNotMatch(await response.text(), /private/);
});
