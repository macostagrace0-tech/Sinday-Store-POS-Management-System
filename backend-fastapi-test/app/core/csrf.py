from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

FRONTEND_ORIGIN = "http://localhost"


def _is_trusted_referer(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "http"
            and parsed.netloc == "localhost"
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def require_same_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    referers = request.headers.getlist("referer")
    fetch_sites = request.headers.getlist("sec-fetch-site")

    origin_is_trusted = (
        len(origins) == 1 and origins[0] == FRONTEND_ORIGIN
        if origins
        else len(referers) == 1 and _is_trusted_referer(referers[0])
    )
    referer_is_trusted = not referers or (
        len(referers) == 1 and _is_trusted_referer(referers[0])
    )
    fetch_site_is_trusted = not fetch_sites or (
        len(fetch_sites) == 1
        and fetch_sites[0] in {"same-origin", "same-site"}
    )

    if not origin_is_trusted or not referer_is_trusted or not fetch_site_is_trusted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-site request rejected.",
        )
