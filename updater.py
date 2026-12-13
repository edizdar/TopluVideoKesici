"""
GitHub Releases update checker and downloader for Toplu Video Kesici.
Handles offline/unreachable endpoints gracefully without blocking the application.
"""
import json
import re
import urllib.request
import urllib.error
from typing import Callable, Dict, Optional, Tuple

from version import APP_VERSION, GITHUB_REPO, GITHUB_RELEASES_API, GITHUB_RELEASES_URL


def parse_semver(version_str: str) -> Tuple[int, int, int]:
    """Parse semantic version string like 'v1.2.3' or '1.2.3-beta' into (1, 2, 3)."""
    if not version_str:
        return (0, 0, 0)
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(version_str).strip())
    if not match:
        return (0, 0, 0)
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Return True if latest semver is strictly greater than current semver."""
    return parse_semver(latest) > parse_semver(current)


def _check_via_web_redirect(releases_url: str, timeout: int) -> Optional[Dict[str, Optional[str]]]:
    """Fallback using GitHub web /releases/latest redirect (no API rate limit)."""
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(
            releases_url,
            method=method,
            headers={"User-Agent": f"TopluVideoKesici/{APP_VERSION}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final_url = resp.geturl()
            match = re.search(r"/releases/tag/[vV]?([^/?#]+)", final_url)
            if not match:
                continue
            tag = match.group(1).strip()
            asset_url = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag}/TopluVideoKesici.exe"
            if is_newer_version(tag, APP_VERSION):
                return {
                    "status": "update_available",
                    "latest_version": tag,
                    "release_notes": "",
                    "download_url": final_url,
                    "asset_exe_url": asset_url,
                    "error": None,
                }
            return {
                "status": "up_to_date",
                "latest_version": tag or APP_VERSION,
                "release_notes": "",
                "download_url": final_url,
                "asset_exe_url": asset_url,
                "error": None,
            }
        except Exception:
            continue
    return None


def check_for_updates(api_url: str = GITHUB_RELEASES_API, timeout: int = 5) -> Dict[str, Optional[str]]:
    """
    Query GitHub Releases API for the latest release.
    Never raises; returns a structured dict with status:
      'update_available' | 'up_to_date' | 'error'
    """
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"TopluVideoKesici/{APP_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        tag = str(data.get("tag_name") or "").lstrip("vV").strip()
        notes = str(data.get("body") or "").strip()
        html_url = str(data.get("html_url") or GITHUB_RELEASES_URL)

        asset_exe_url = None
        for asset in data.get("assets") or []:
            name = str(asset.get("name") or "").lower()
            if name.endswith(".exe"):
                asset_exe_url = asset.get("browser_download_url")
                break

        if tag and is_newer_version(tag, APP_VERSION):
            return {
                "status": "update_available",
                "latest_version": tag,
                "release_notes": notes,
                "download_url": html_url,
                "asset_exe_url": asset_exe_url,
                "error": None,
            }
        return {
            "status": "up_to_date",
            "latest_version": tag or APP_VERSION,
            "release_notes": notes,
            "download_url": html_url,
            "asset_exe_url": asset_exe_url,
            "error": None,
        }
    except urllib.error.HTTPError as e:
        if api_url == GITHUB_RELEASES_API and e.code in (403, 429):
            fallback = _check_via_web_redirect(GITHUB_RELEASES_URL, timeout)
            if fallback is not None:
                return fallback
        return {
            "status": "error",
            "latest_version": None,
            "release_notes": None,
            "download_url": GITHUB_RELEASES_URL,
            "asset_exe_url": None,
            "error": f"HTTP {e.code}",
        }
    except Exception as e:
        return {
            "status": "error",
            "latest_version": None,
            "release_notes": None,
            "download_url": GITHUB_RELEASES_URL,
            "asset_exe_url": None,
            "error": str(e),
        }


def download_update_exe(
    url: str,
    dest_path: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    timeout: int = 30,
) -> Tuple[bool, str]:
    """Download a release .exe asset to dest_path."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"TopluVideoKesici/{APP_VERSION}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(dest_path, "wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total)
        return True, dest_path
    except Exception as e:
        return False, str(e)
