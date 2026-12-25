#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成个人 iOS IPA 软件源 apps.json（兼容 全能签 / 万能签 / Feather / AltStore）。

只用 Python 3 标准库。每天由 GitHub Actions 运行，抓取下面 APPS 里各个
GitHub 仓库最新 Release 中的 .ipa，写入 apps.json。

以后想加新软件：在 APPS 列表末尾照着抄一段，改 repo 即可（其他字段都可省略）。
"""

import io
import json
import os
import plistlib
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------------------
# 软件源信息
# ---------------------------------------------------------------------------
SOURCE_NAME = "我的开源软件源"
SOURCE_IDENTIFIER = "personal.ipa.source"
SOURCE_DESCRIPTION = "自动追踪 GitHub Releases 的个人 IPA 软件源，每天更新。"
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "apps.json")

# 每个软件的 versions 数组里最多保留几个历史版本（AltStore / Feather 用）
MAX_VERSIONS = 5
# 每个仓库最多查看多少个 Release
RELEASES_PER_REPO = 30

BEIJING = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# 要追踪的软件列表（想加新的就在这里加一段）
#
# 字段说明（除 repo 外都可省略）：
#   repo                GitHub 仓库，格式 "作者/仓库名"            【必填】
#   name                显示名称，默认用仓库名
#   bundleIdentifier    App 的 Bundle ID，默认自动从 .ipa 里读取
#   developerName       开发者名称，默认用仓库作者
#   assetRegex          用正则筛选 .ipa 文件名（一个 Release 有多个 ipa 时用）
#   includePrereleases  是否包含预发布版本（Pre-release），默认 False
#   versionFromIpa      True = 版本号从 .ipa 内部读取（标签名不是版本号时用，如 nightly）
#   iconURL             图标地址；也可以写仓库里的相对路径，如 "icons/xxx.png"
#   tintColor           主题色，6 位十六进制，不带 #
#   localizedDescription 软件介绍
# ---------------------------------------------------------------------------
APPS = [
    {
        "repo": "5151561/nodyssey",
        "name": "Nodyssey",
        "bundleIdentifier": "io.github.nodyssey",
        "assetRegex": r"^nodyssey-.*\.ipa$",
        "includePrereleases": False,  # 想要 dev 测试版就改成 True
        # Nodyssey 仓库里没有标准 PNG 图标，这里用从 ipa 里提取并转换好的图标
        "iconURL": "icons/nodyssey.png",
        # 本地运行、还不知道你的仓库地址时使用的备用图标（Nodyssey 的安卓启动图标，内容相同）
        "iconFallback": "https://raw.githubusercontent.com/5151561/nodyssey/main/app/src/main/res/mipmap-xxxhdpi/ic_launcher.webp",
        "tintColor": "1F1F1F",
    },
    {
        "repo": "Sle2p/AniCh",
        "name": "AniCh",
        "bundleIdentifier": "app.anich",
        "assetRegex": r"^anich-ios-.*\.ipa$",
        "includePrereleases": False,
        "iconURL": "https://raw.githubusercontent.com/Sle2p/AniCh/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024%401x.png",
        "tintColor": "3A8DFF",
    },
    {
        "repo": "copymuse/iReloc",
        "name": "iReloc",
        "bundleIdentifier": "com.ireloc.ios",
        "assetRegex": r"^iReloc-.*\.ipa$",
        "includePrereleases": False,
        "iconURL": "https://raw.githubusercontent.com/copymuse/iReloc/main/docs/icon.png",
        "tintColor": "4A90E2",
    },
    {
        "repo": "bggRGjQaUbCoE/PiliPlus",
        "name": "PiliPlus",
        "bundleIdentifier": "com.example.piliplus",
        # 每个 Release 只有一个 iOS 包，文件名形如 PiliPlus_ios_2.2.1+5655.ipa
        "assetRegex": r"^PiliPlus_ios_.*\.ipa$",
        "includePrereleases": False,
        "iconURL": "https://raw.githubusercontent.com/bggRGjQaUbCoE/PiliPlus/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024%401x.png",
        "tintColor": "FB7299",
    },
    {
        "repo": "Predidit/Kazumi",
        "name": "Kazumi",
        "bundleIdentifier": "com.example.kazumi",
        # 每个 Release 有多个平台的包，iOS 包文件名形如 Kazumi_ios_2.5.1_no_sign.ipa
        "assetRegex": r"^Kazumi_ios_.*\.ipa$",
        "includePrereleases": False,
        "iconURL": "https://raw.githubusercontent.com/Predidit/Kazumi/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024%401x.png",
        "tintColor": "4C9A6A",
    },
    {
        "repo": "Aidoku/Aidoku",
        "name": "Aidoku",
        "bundleIdentifier": "app.aidoku.Aidoku",
        # 每个 Release 只有一个 iOS 包，文件名固定为 Aidoku.ipa
        "assetRegex": r"^Aidoku\.ipa$",
        "includePrereleases": False,
        "iconURL": "https://raw.githubusercontent.com/Aidoku/Aidoku/main/Aidoku/App/Resources/Assets.xcassets/AppIcon.appiconset/Icon.png",
        "tintColor": "3478F6",
    },
]

USER_AGENT = "my-ipa-repo-generator"


def log(*args):
    print(*args, file=sys.stderr)


def http_get(url, accept=None, retries=3):
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (403, 429):
                log("  GitHub 接口被限流或拒绝 (%s): %s" % (e.code, url))
            if e.code == 404:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError("下载失败: %s (%s)" % (url, last_err))


def api_json(url):
    return json.loads(http_get(url, accept="application/vnd.github+json").decode("utf-8"))


def parse_time(s):
    if not s:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def beijing_iso(s):
    """GitHub 的 UTC 时间转成北京时间，如 2026-12-15T14:15:17+08:00"""
    if not s:
        return ""
    return parse_time(s).astimezone(BEIJING).isoformat(timespec="seconds")


def clean_version(tag):
    v = (tag or "").strip()
    v = re.sub(r"^[vV](?=\d)", "", v)
    return v


def looks_like_version(v):
    return bool(re.match(r"^\d+(\.\d+)*", v or ""))


def ipa_info(url):
    """下载 ipa，读取 Info.plist 里的版本号和 Bundle ID。"""
    data = http_get(url)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if re.match(r"^Payload/[^/]+\.app/Info\.plist$", n)]
        if not names:
            return {}
        p = plistlib.loads(z.read(names[0]))
        return {
            "version": str(p.get("CFBundleShortVersionString") or ""),
            "bundleIdentifier": str(p.get("CFBundleIdentifier") or ""),
        }


def pick_asset(release, pattern):
    for a in release.get("assets", []):
        name = a.get("name", "")
        if not name.lower().endswith(".ipa"):
            continue
        if pattern and not pattern.search(name):
            continue
        return a
    return None


def raw_base():
    """本仓库的 raw 地址，用于把 icons/xxx.png 这样的相对路径变成完整链接。"""
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    branch = os.environ.get("SOURCE_BRANCH", "").strip() or "main"
    if repo:
        return "https://raw.githubusercontent.com/%s/%s/" % (repo, branch)
    return ""


def resolve_icon(icon, avatar, fallback=None):
    if icon:
        if icon.startswith("http://") or icon.startswith("https://"):
            return icon
        base = raw_base()
        if base:
            return base + icon.lstrip("/")
        # 本地运行、还不知道仓库地址时，退回到 GitHub 头像
        if fallback:
            return fallback
        log("  提示: 相对路径图标 %s 需要 GITHUB_REPOSITORY，暂用作者头像" % icon)
    return avatar


def build_app(cfg, old_apps):
    repo = cfg["repo"]
    owner, repo_name = repo.split("/", 1)
    log("处理", repo)

    meta = api_json("https://api.github.com/repos/%s" % repo)
    releases = api_json(
        "https://api.github.com/repos/%s/releases?per_page=%d" % (repo, RELEASES_PER_REPO)
    )

    pattern = re.compile(cfg["assetRegex"]) if cfg.get("assetRegex") else None
    include_pre = bool(cfg.get("includePrereleases", False))

    candidates = []
    for rel in releases:
        if rel.get("draft"):
            continue
        if rel.get("prerelease") and not include_pre:
            continue
        asset = pick_asset(rel, pattern)
        if asset:
            candidates.append((rel, asset))
    candidates.sort(key=lambda x: parse_time(x[0].get("published_at")), reverse=True)

    if not candidates:
        raise RuntimeError("%s: 没有找到带 .ipa 的 Release" % repo)

    versions = []
    for rel, asset in candidates[:MAX_VERSIONS]:
        tag_version = clean_version(rel.get("tag_name"))
        version = tag_version
        bundle_from_ipa = ""
        if cfg.get("versionFromIpa") or not looks_like_version(tag_version):
            try:
                info = ipa_info(asset["browser_download_url"])
                if info.get("version"):
                    version = info["version"]
                bundle_from_ipa = info.get("bundleIdentifier", "")
            except Exception as e:  # 下载失败时退回标签名
                log("  读取 ipa 版本失败:", e)
        note = (rel.get("body") or "").strip()
        if rel.get("prerelease"):
            note = "[预发布 %s]\n%s" % (rel.get("tag_name"), note)
        versions.append({
            "version": version,
            "buildVersion": version,
            "date": beijing_iso(rel.get("published_at")),
            "localizedDescription": note[:4000],
            "downloadURL": asset["browser_download_url"],
            "size": int(asset.get("size") or 0),
            "minOSVersion": cfg.get("minOSVersion", ""),
            "_bundle": bundle_from_ipa,
            "_asset": asset.get("name"),
        })

    latest = versions[0]
    bundle_id = cfg.get("bundleIdentifier") or latest.get("_bundle")
    if not bundle_id:
        try:
            bundle_id = ipa_info(latest["downloadURL"]).get("bundleIdentifier", "")
        except Exception:
            bundle_id = ""
    if not bundle_id:
        bundle_id = "com.github.%s.%s" % (owner.lower(), repo_name.lower())

    avatar = (meta.get("owner") or {}).get("avatar_url", "")
    icon = resolve_icon(cfg.get("iconURL"), avatar, cfg.get("iconFallback"))

    for v in versions:
        v.pop("_bundle", None)
        v.pop("_asset", None)
        if not v["minOSVersion"]:
            v.pop("minOSVersion")

    desc = cfg.get("localizedDescription") or meta.get("description") or ""

    app = {
        "name": cfg.get("name") or meta.get("name") or repo_name,
        "bundleIdentifier": bundle_id,
        "developerName": cfg.get("developerName") or owner,
        "subtitle": desc[:80],
        "localizedDescription": desc,
        "iconURL": icon,
        "tintColor": cfg.get("tintColor", "2F6BFF"),
        # 顶层字段：全能签 / 万能签 读取这些
        "version": latest["version"],
        "versionDate": latest["date"],
        "versionDescription": latest["localizedDescription"],
        "downloadURL": latest["downloadURL"],
        "size": latest["size"],
        # versions 数组：AltStore / Feather 读取这个
        "versions": versions,
        "type": 0,
    }
    return app


def main():
    old = {}
    if os.path.exists(OUTPUT_FILE):
        try:
            with open(OUTPUT_FILE, encoding="utf-8") as f:
                for a in json.load(f).get("apps", []):
                    old[a.get("name")] = a
        except Exception:
            old = {}

    apps = []
    errors = []
    for cfg in APPS:
        try:
            apps.append(build_app(cfg, old))
        except Exception as e:
            errors.append("%s: %s" % (cfg.get("repo"), e))
            log("  失败:", e)
            # 抓取失败时保留上一次的数据，避免软件从源里消失
            prev = old.get(cfg.get("name"))
            if prev:
                log("  保留上一次生成的数据")
                apps.append(prev)

    if not apps:
        log("没有任何软件生成成功，不写入 apps.json")
        sys.exit(1)

    base = raw_base()
    source = {
        "name": SOURCE_NAME,
        "identifier": SOURCE_IDENTIFIER,
        "message": SOURCE_DESCRIPTION,
        "description": SOURCE_DESCRIPTION,
    }
    if base:
        source["sourceURL"] = base + "apps.json"
    source["apps"] = apps

    text = json.dumps(source, ensure_ascii=False, indent=2) + "\n"
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(text)

    for a in apps:
        log("  %-24s %-10s %s" % (a["name"], a["version"], a["downloadURL"]))
    if errors:
        log("有 %d 个仓库抓取失败:" % len(errors))
        for e in errors:
            log("  -", e)
        # 有失败但保留了旧数据时仍算成功；完全没有旧数据的失败会让数量对不上
        if len(apps) < len(APPS):
            sys.exit(1)


if __name__ == "__main__":
    main()
