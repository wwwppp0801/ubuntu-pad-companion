function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, url, className) {
  if (!/^\/downloads\/(releases|previews)\/[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/.test(url)) {
    throw new Error("下载地址格式无效");
  }
  const node = element("a", text, className);
  node.href = url;
  return node;
}

async function load(channel) {
  const card = document.getElementById(channel);
  const loading = card.querySelector(".loading");
  try {
    const response = await fetch(`/api/${channel}.json`, { cache: "no-store" });
    if (response.status === 404) {
      loading.textContent = "尚无通过验证的版本，请稍后再来。";
      return;
    }
    if (!response.ok) throw new Error("服务暂不可用");
    const data = await response.json();
    if (data.schema !== 1 || data.channel !== channel || !Array.isArray(data.files)) throw new Error("版本信息无效");
    const section = element("div");
    section.append(element("p", `v${data.version}`, "version"));
    section.append(element("p", `${data.commit.slice(0, 12)} · ${new Date(data.published_at).toLocaleString("zh-CN")}`, "meta"));
    const deb = data.files.find(file => file.kind === "deb");
    if (!deb) throw new Error("安装包信息无效");
    section.append(link(`下载 .deb · ${(deb.size / 1024).toFixed(1)} KB`, deb.url, "download"));
    const files = element("ul", null, "files");
    for (const file of data.files) {
      if (!/^[0-9a-f]{64}$/.test(file.sha256) || !Number.isSafeInteger(file.size) || file.size <= 0) throw new Error("校验信息无效");
      const item = element("li");
      item.append(link(file.name, file.url));
      item.append(element("span", ` · ${(file.size / 1024).toFixed(1)} KB`, "muted"));
      item.append(element("code", `SHA256 ${file.sha256}`, "hash"));
      files.append(item);
    }
    section.append(files);
    const metadata = element("p");
    metadata.append(link("SHA256SUMS", data.checksums_url), document.createTextNode(" · "), link("版本 manifest", data.manifest_url));
    section.append(metadata);
    card.append(section);
    loading.remove();
  } catch {
    loading.textContent = "暂时无法获取版本，请刷新重试，或前往 GitHub 查看构建状态。";
  }
}

load("stable");
load("preview");
