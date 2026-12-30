from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .feed_parser import FEED_REQUEST_HEADERS
from .url_guard import has_allowed_scheme, read_bounded_response, safe_urlopen

_TIMEOUT = 15
MAX_ARTICLE_BYTES = 5 * 1024 * 1024
ARTICLE_REQUEST_HEADERS = {
    **FEED_REQUEST_HEADERS,
    "Accept": "text/html, application/xhtml+xml;q=0.9, */*;q=0.1",
}


def article_image_url(source_url: str, src: str) -> str:
    """Resolve an image reference against the article that supplied it, including redirects."""
    if not src or not src.strip() or "\\" in src:
        return ""
    try:
        url = urljoin(source_url, src.strip())
        parts = urlsplit(url)
        if has_allowed_scheme(url) and parts.hostname and parts.username is None and parts.password is None:
            return url
    except ValueError:
        pass
    return ""


def scrape_article(url: str) -> dict:
    """Fetch an article page and extract hero image, caption, and body HTML.

    ``url`` originates from a remote feed's ``<link>`` element, so it is fetched
    through ``safe_urlopen`` (SSRF guard) rather than ``urlopen`` directly.
    """
    with safe_urlopen(url, timeout=_TIMEOUT, headers=ARTICLE_REQUEST_HEADERS) as resp:
        final_url = resp.geturl()
        source_url = final_url if isinstance(final_url, str) and final_url else url
        html = read_bounded_response(
            resp,
            max_bytes=MAX_ARTICLE_BYTES,
            label="News article",
        ).decode("utf-8", errors="replace")

    soup = BeautifulSoup(html, "html.parser")

    hero_image_url = ""
    hero_el = soup.select_one("article.node-news .field-name-field-news-hero-image img")
    if hero_el and hero_el.get("src"):
        hero_image_url = article_image_url(source_url, hero_el["src"])
    elif image_meta := soup.select_one('meta[property="og:image"][content]'):
        hero_image_url = article_image_url(source_url, image_meta["content"])

    hero_caption = ""
    caption_el = soup.select_one(".field-name-field-news-hero-caption .field-item")
    if caption_el:
        hero_caption = caption_el.get_text(strip=True)

    body_html = ""
    body_el = soup.select_one(".field-name-body .field-item") or soup.select_one('[itemprop="articleBody"]')
    if body_el:
        for image in body_el.select("img[src]"):
            if resolved := article_image_url(source_url, image["src"]):
                image["src"] = resolved
            else:
                del image["src"]
        body_html = str(body_el.decode_contents())

    return {
        "hero_image_url": hero_image_url,
        "hero_caption": hero_caption,
        "body_html": body_html,
    }
