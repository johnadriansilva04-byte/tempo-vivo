"""Browser and Web Tools for Winny (Section 7.3, Section 7.4 & Phase 2/4).

Tools:
- open_url (open_url_default_browser): Open any URL, website, or query in the default browser.
- web_search: Search Google, YouTube, Bing, or DuckDuckGo.
- fetch_page: Read clean text from a web page.
"""

import os
import re
import urllib.parse
import webbrowser
from typing import Any, Dict, Optional
import httpx
from pydantic import BaseModel, Field
import structlog

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.browser")

# Well-known domain aliases
POPULAR_SITES = {
    "youtube": "https://www.youtube.com",
    "yt": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "reddit": "https://www.reddit.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv",
    "wikipedia": "https://www.wikipedia.org",
    "amazon": "https://www.amazon.com",
    "chatgpt": "https://chatgpt.com",
    "gmail": "https://mail.google.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "google search": "https://www.google.com",
}


def normalize_target_url(raw: str) -> str:
    """Intelligently normalize website names, search intents, and raw URLs."""
    target = raw.strip()
    target_lower = target.lower()

    # 1. Direct popular site match
    if target_lower in POPULAR_SITES:
        return POPULAR_SITES[target_lower]

    # 2. YouTube search patterns: "youtube lofi beats", "youtube: coldplay", "youtube search ..."
    yt_prefix_match = re.match(r"^(?:youtube|yt)[:\s]+(?:search[:\s]+)?(.+)$", target_lower)
    if yt_prefix_match:
        query = yt_prefix_match.group(1).strip()
        encoded = urllib.parse.quote_plus(query)
        return f"https://www.youtube.com/results?search_query={encoded}"

    # 3. Google search patterns: "google search ...", "search: ...", "google: ..."
    search_prefix_match = re.match(r"^(?:google[:\s]+(?:search[:\s]+)?|search[:\s]+)(.+)$", target_lower)
    if search_prefix_match:
        query = search_prefix_match.group(1).strip()
        encoded = urllib.parse.quote_plus(query)
        return f"https://www.google.com/search?q={encoded}"

    # 4. If already an HTTP/HTTPS URL
    if target_lower.startswith(("http://", "https://")):
        return target

    # 5. Domain-like strings: e.g. "youtube.com", "news.ycombinator.com", "localhost:3000"
    if ("." in target and " " not in target) or target.startswith("localhost:"):
        return f"https://{target}"

    # 6. Fallback: treat multi-word or non-domain text as Google Search query
    encoded = urllib.parse.quote_plus(target)
    return f"https://www.google.com/search?q={encoded}"


def launch_in_browser(url: str) -> bool:
    """Launch URL using Windows default browser with fallback strategies."""
    try:
        # Standard Windows ShellExecute - reliably opens default browser
        os.startfile(url)
        return True
    except Exception:
        pass

    try:
        # Fallback to Python webbrowser module
        return webbrowser.open(url)
    except Exception as e:
        logger.error("browser_open_failed", url=url, error=str(e))
        return False


# ============================================================================
# 1. open_url / open_url_default_browser
# ============================================================================


class OpenUrlInput(BaseModel):
    url: str = Field(
        description=(
            "The URL or website to open in the user's default browser. "
            "Accepts full URLs (e.g. 'https://youtube.com', 'https://github.com/trending'), "
            "domain names (e.g. 'youtube.com', 'reddit.com'), "
            "site keywords (e.g. 'youtube', 'google', 'spotify', 'github', 'netflix'), "
            "or site searches (e.g. 'youtube lofi hip hop', 'google weather in Tokyo')."
        )
    )


class OpenUrlTool(BaseTool):
    name = "open_url"
    description = (
        "Open any website, URL, or web service in the user's default web browser. "
        "Supports YouTube, Google, GitHub, Reddit, news, web apps, and online searches."
    )
    tier = "T1"
    input_model = OpenUrlInput

    async def run(self, url: str) -> Dict[str, Any]:
        try:
            if not url or not url.strip():
                return {"ok": False, "data": None, "error": "URL or website name cannot be empty."}

            resolved_url = normalize_target_url(url)
            success = launch_in_browser(resolved_url)

            if success:
                return {
                    "ok": True,
                    "data": {
                        "input": url,
                        "resolved_url": resolved_url,
                        "status": "opened_in_default_browser",
                    },
                    "error": None,
                }
            else:
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Failed to open '{resolved_url}' in the web browser.",
                }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Error opening URL '{url}': {str(e)}"}


# Alias for explicit spec compliance
class OpenUrlDefaultBrowserTool(OpenUrlTool):
    name = "open_url_default_browser"
    description = "Open a URL in the user's default browser (Section 7.3 / 7.4)."


# ============================================================================
# 2. web_search
# ============================================================================


class WebSearchInput(BaseModel):
    query: str = Field(description="Search terms or question to look up on the web.")
    engine: str = Field(
        default="google",
        description="Search engine to use: 'google', 'youtube', 'bing', or 'duckduckgo'.",
    )


class WebSearchTool(BaseTool):
    name = "web_search"
    description = (
        "Search the web or YouTube for information, videos, or answers, "
        "and display the results in the user's web browser."
    )
    tier = "T1"
    input_model = WebSearchInput

    SEARCH_ENGINES = {
        "google": "https://www.google.com/search?q={q}",
        "youtube": "https://www.youtube.com/results?search_query={q}",
        "bing": "https://www.bing.com/search?q={q}",
        "duckduckgo": "https://duckduckgo.com/?q={q}",
    }

    async def run(self, query: str, engine: str = "google") -> Dict[str, Any]:
        try:
            q_clean = query.strip()
            if not q_clean:
                return {"ok": False, "data": None, "error": "Search query cannot be empty."}

            eng = engine.lower().strip()
            template = self.SEARCH_ENGINES.get(eng, self.SEARCH_ENGINES["google"])
            encoded_query = urllib.parse.quote_plus(q_clean)
            target_url = template.format(q=encoded_query)

            success = launch_in_browser(target_url)

            return {
                "ok": success,
                "data": {
                    "query": q_clean,
                    "engine": eng,
                    "url": target_url,
                    "status": "opened_search_results" if success else "failed_to_launch",
                },
                "error": None if success else f"Failed to launch browser for search on {eng}.",
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Web search failed: {str(e)}"}


# ============================================================================
# 3. fetch_page
# ============================================================================


class FetchPageInput(BaseModel):
    url: str = Field(description="Web page URL to fetch and read.")
    max_chars: int = Field(default=3500, description="Maximum characters of text content to extract.")


class FetchPageTool(BaseTool):
    name = "fetch_page"
    description = "Fetch readable text content from a web page URL for analysis without opening a browser window."
    tier = "T0"
    input_model = FetchPageInput

    async def run(self, url: str, max_chars: int = 3500) -> Dict[str, Any]:
        try:
            target = url.strip()
            if not target.startswith(("http://", "https://")):
                target = f"https://{target}"

            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36 Winny/1.0"
                )
            }

            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(target, headers=headers)
                if resp.status_code >= 400:
                    return {
                        "ok": False,
                        "data": None,
                        "error": f"HTTP {resp.status_code} error loading {target}",
                    }

                html = resp.text

            # Clean HTML tags and scripts to extract readable text
            text = re.sub(r"<script.*?</script>", " ", html, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<style.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()

            truncated = text[:max_chars]

            return {
                "ok": True,
                "data": {
                    "url": target,
                    "length": len(truncated),
                    "total_chars": len(text),
                    "content": truncated,
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to fetch page '{url}': {str(e)}"}
