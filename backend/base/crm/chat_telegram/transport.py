import httpx

_PROXY_SCHEMES = {"http", "https", "socks5", "socks5h"}


def parse_proxy_url(value: str | None) -> httpx.URL | None:
    if not value or not value.strip():
        return None

    try:
        url = httpx.URL(value.strip())
    except (httpx.InvalidURL, ValueError):
        raise ValueError("Invalid Telegram proxy URL") from None
    if (
        url.scheme not in _PROXY_SCHEMES
        or not url.host
        or url.raw_path not in (b"", b"/")
        or url.fragment
    ):
        raise ValueError("Invalid Telegram proxy URL")
    return url
