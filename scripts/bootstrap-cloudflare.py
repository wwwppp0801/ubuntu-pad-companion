"""幂等创建独立 bucket 并部署下载站；不转发可能含敏感信息的 API/CLI 输出。"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class BootstrapError(ValueError):
    pass


def api(method, path, payload=None):
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        raise BootstrapError("缺少 CLOUDFLARE_API_TOKEN secret")
    request = Request(
        "https://api.cloudflare.com/client/v4" + path,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        data=json.dumps(payload).encode() if payload is not None else None,
    )
    try:
        with urlopen(request, timeout=60) as response:
            data = json.load(response)
            return response.status, data
    except HTTPError as exc:
        try:
            data = json.load(exc)
        except (ValueError, OSError):
            data = {}
        return exc.code, data
    except (URLError, OSError, ValueError) as exc:
        raise BootstrapError(
            "Cloudflare API 网络失败或返回无效 JSON（原始响应已隐藏）"
        ) from exc


def ensure_bucket(account, bucket, request=api, create=False):
    path = f"/accounts/{account}/r2/buckets"
    status, data = request("GET", f"{path}/{bucket}")
    if (
        status == 200
        and data.get("success")
        and data.get("result", {}).get("name") == bucket
    ):
        print("已验证目标 R2 bucket 存在且可访问")
        return
    errors = {
        item.get("code") for item in data.get("errors", []) if isinstance(item, dict)
    }
    # Cloudflare R2 的 NoSuchBucket 使用 10006；不将任意 404 当作可创建。
    if status not in (400, 404) or 10006 not in errors:
        raise BootstrapError(
            f"无法确认 bucket 状态：HTTP {status}；权限/资源错误，未尝试创建，原始响应已隐藏"
        )
    if not create:
        raise BootstrapError(
            "bucket 不存在；请手动运行下载站 workflow 并勾选 bootstrap"
        )
    status, data = request("POST", path, {"name": bucket})
    if not 200 <= status < 300 or not data.get("success"):
        raise BootstrapError(f"创建 bucket 失败：HTTP {status}；原始响应已隐藏")
    status, data = request("GET", f"{path}/{bucket}")
    if (
        status != 200
        or not data.get("success")
        or data.get("result", {}).get("name") != bucket
    ):
        raise BootstrapError("创建后无法重新验证 bucket，停止部署")
    print("已创建并重新验证独立 R2 bucket")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", default="ubuntu-pad-companion")
    parser.add_argument("--web-dir", type=Path, default=Path("web"))
    parser.add_argument(
        "--create-bucket", action="store_true", help="显式允许创建不存在的项目 bucket"
    )
    args = parser.parse_args()
    try:
        account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
        if not re.fullmatch(r"[a-fA-F0-9]{32}", account):
            raise BootstrapError("CLOUDFLARE_ACCOUNT_ID 缺失或格式无效（值已隐藏）")
        if args.bucket != "ubuntu-pad-companion":
            raise BootstrapError(
                "bootstrap 只允许创建本项目独立 bucket，修改名称须同步代码审阅"
            )
        ensure_bucket(account, args.bucket, create=args.create_bucket)
        result = subprocess.run(
            ["npm", "run", "deploy"],
            cwd=args.web_dir,
            capture_output=True,
            text=True,
            env={**os.environ, "WRANGLER_SEND_METRICS": "false"},
        )
        if result.returncode:
            raise BootstrapError(
                f"Worker 部署失败，退出码 {result.returncode}；原始输出已隐藏，请检查 Workers/DNS 权限和域名冲突"
            )
        print("下载 Worker 及 pad.wangp.org 自定义域名部署完成；请验证公开 URL")
    except (BootstrapError, OSError) as exc:
        parser.exit(2, f"初始化失败：{exc}\n")


if __name__ == "__main__":
    main()
