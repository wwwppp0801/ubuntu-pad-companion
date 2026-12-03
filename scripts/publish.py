"""校验分发包，上传不可变对象，最后更新 R2 中的单对象频道指针。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from datetime import datetime, timezone


class PublishError(ValueError):
    pass


def json_bytes(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def release_plan(directory, version, sha, ref, run_number, run_id):
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise PublishError("提交必须是 40 位小写 SHA")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?", version):
        raise PublishError("版本必须为三段数字，可选 -alpha.N / -beta.N / -rc.N")
    if run_number <= 0 or not re.fullmatch(r"\d+", run_id):
        raise PublishError("无效的 CI 运行编号")
    stable = ref == f"refs/tags/v{version}" and "-" not in version
    if ref != "refs/heads/main" and ref != f"refs/tags/v{version}":
        raise PublishError("只允许 main 或与包版本完全相同的 v* 标签发布")
    channel = "stable" if stable else "preview"
    prefix = f"releases/{version}" if stable else f"previews/{sha}"
    python_version = re.sub(
        r"-(alpha|beta|rc)\.(\d+)$",
        lambda match: {"alpha": "a", "beta": "b", "rc": "rc"}[match[1]] + match[2],
        version,
    )
    expected = {
        f"ubuntu-pad-companion_{version}_all.deb": "deb",
        f"ubuntu_pad_companion-{python_version}-py3-none-any.whl": "wheel",
        f"ubuntu_pad_companion-{python_version}.tar.gz": "sdist",
    }
    files = []
    for name, kind in expected.items():
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise PublishError(f"缺失或无效的分发包：{name}")
        payload = path.read_bytes()
        files.append(
            {
                "name": name,
                "kind": kind,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "url": f"/downloads/{prefix}/{name}",
            }
        )
    manifest = {
        "schema": 1,
        "project": "ubuntu-pad-companion",
        "channel": channel,
        "version": version,
        "commit": sha,
        "ref": ref,
        "run_number": run_number,
        "run_id": run_id,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "prefix": prefix,
        "files": files,
        "dependencies": [
            "python3 (>= 3.11)",
            "python3-evdev (>= 1.6)",
            "python3-gi",
            "gir1.2-gtk-4.0",
            "gir1.2-adw-1",
            "udev",
            "systemd",
        ],
        "platforms": ["Ubuntu 24.04", "Ubuntu 26.04"],
        "checksums_url": f"/downloads/{prefix}/SHA256SUMS",
        "manifest_url": f"/downloads/{prefix}/manifest.json",
    }
    return manifest


class WranglerStore:
    """通过既有 Cloudflare API token 写 R2，无需将 token 转换为长期 S3 密钥。"""

    def __init__(self, bucket, web_dir):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
            raise PublishError("R2 bucket 名称无效")
        self.bucket = bucket
        self.web_dir = web_dir

    def command(self, *args):
        result = subprocess.run(
            ["npx", "--no-install", "wrangler", "r2", "object", *args],
            cwd=self.web_dir,
            capture_output=True,
            text=True,
        )
        return result

    def get(self, key):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "object"
            result = self.command(
                "get", f"{self.bucket}/{key}", "--remote", "--file", str(path)
            )
            if result.returncode:
                text = result.stdout + result.stderr
                if (
                    "10007" in text
                    or "NoSuchKey" in text
                    or "The specified key does not exist." in text
                ):
                    return None
                # 不转发工具输出，避免上游错误意外包含鉴权细节。
                raise PublishError(f"R2 读取失败：{key}（退出码 {result.returncode}）")
            return path.read_bytes()

    def put(self, key, payload, content_type, immutable=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "object"
            path.write_bytes(payload)
            result = self.command(
                "put",
                f"{self.bucket}/{key}",
                "--remote",
                "--file",
                str(path),
                "--content-type",
                content_type,
                "--cache-control",
                "public, max-age=31536000, immutable" if immutable else "no-store",
            )
            if result.returncode:
                raise PublishError(f"R2 写入失败：{key}（退出码 {result.returncode}）")


def publish(store, directory, manifest):
    prefix = manifest["prefix"]
    existing_bytes = store.get(f"{prefix}/manifest.json")
    if existing_bytes is not None:
        existing = json.loads(existing_bytes)
        if any(
            existing.get(key) != manifest[key]
            for key in ("commit", "version", "files", "channel")
        ):
            raise PublishError(
                "该版本或提交已发布但内容不同；禁止覆盖，请使用新版本/提交"
            )
        # 同内容重试复用原 manifest，保持不可变地址的缓存一致。
        manifest = existing
    else:
        for file in manifest["files"]:
            content_type = {
                "deb": "application/vnd.debian.binary-package",
                "wheel": "application/zip",
                "sdist": "application/gzip",
            }[file["kind"]]
            store.put(
                f"{prefix}/{file['name']}",
                (directory / file["name"]).read_bytes(),
                content_type,
                True,
            )
        checksums = "".join(
            f"{file['sha256']}  {file['name']}\n" for file in manifest["files"]
        ).encode()
        store.put(f"{prefix}/SHA256SUMS", checksums, "text/plain; charset=utf-8", True)
        store.put(
            f"{prefix}/manifest.json", json_bytes(manifest), "application/json", True
        )
    # CI 所有上传共用不可取消的 concurrency 锁；R2 单对象 PUT 原子可见。
    # 先完成全部包，再推进指针，读者不会看到半个版本。
    latest_key = f"channels/{manifest['channel']}.json"
    latest_bytes = store.get(latest_key)
    if latest_bytes is not None:
        latest = json.loads(latest_bytes)
        if latest["run_number"] > manifest["run_number"]:
            print("已保留较新运行的频道指针；历史版本上传完成")
            return manifest
        if manifest["channel"] == "stable":

            def version_tuple(value):
                return tuple(int(part) for part in value.split("."))

            if version_tuple(latest["version"]) > version_tuple(manifest["version"]):
                print("已保留更高稳定版本的频道指针；历史版本上传完成")
                return manifest
    store.put(latest_key, json_bytes(manifest), "application/json")
    print(f"已发布 {manifest['channel']}：{prefix}，频道指针已更新")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--web-dir", type=Path, default=Path("web"))
    parser.add_argument("--bucket", default=os.environ.get("R2_BUCKET"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--ref", default=os.environ.get("GITHUB_REF", ""))
    parser.add_argument(
        "--run-number", type=int, default=int(os.environ.get("GITHUB_RUN_NUMBER", "0"))
    )
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument(
        "--dry-run", action="store_true", help="仅校验并输出无敏感信息的 manifest"
    )
    args = parser.parse_args()
    try:
        manifest = release_plan(
            args.dist, args.version, args.sha, args.ref, args.run_number, args.run_id
        )
        if args.dry_run:
            print(json_bytes(manifest).decode(), end="")
        else:
            if (
                not args.bucket
                or not os.environ.get("CLOUDFLARE_API_TOKEN")
                or not os.environ.get("CLOUDFLARE_ACCOUNT_ID")
            ):
                raise PublishError(
                    "需要 R2_BUCKET、CLOUDFLARE_ACCOUNT_ID、CLOUDFLARE_API_TOKEN"
                )
            publish(WranglerStore(args.bucket, args.web_dir), args.dist, manifest)
    except (PublishError, OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"发布失败：{exc}\n")


if __name__ == "__main__":
    main()
