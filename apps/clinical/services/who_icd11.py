import html
import re
import hashlib

import requests
from django.conf import settings
from django.core.cache import cache


TOKEN_URL = "https://icdaccessmanagement.who.int/connect/token"
API_BASE = "https://id.who.int/icd"


class WHOICD11Error(Exception):
    """Safe, user-facing WHO ICD API failure."""


def _clean_text(value):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]*>", "", value)
    return html.unescape(value).strip()



def _get_access_token():
    client_id = settings.WHO_ICD_CLIENT_ID
    client_secret = settings.WHO_ICD_CLIENT_SECRET

    if not client_id or not client_secret:
        raise WHOICD11Error("WHO ICD-11 API credentials are not configured.")

    cache_key = "who_icd11_access_token"
    token = cache.get(cache_key)
    if token:
        return token

    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "scope": "icdapi_access",
            },
            auth=(client_id, client_secret),
            timeout=(5, 15),
        )
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, dict):
            raise WHOICD11Error("WHO authentication returned an invalid response.")

        token = payload.get("access_token")
        expires_in = payload.get("expires_in", 3600)

        if not isinstance(token, str) or not token.strip():
            raise WHOICD11Error("WHO authentication did not return an access token.")

        if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)):
            raise WHOICD11Error("WHO authentication returned an invalid token expiry.")

        expires_in = int(expires_in)
        if expires_in <= 0:
            raise WHOICD11Error("WHO authentication returned an invalid token expiry.")

        token = token.strip()
        cache.set(cache_key, token, max(60, expires_in - 60))
        return token

    except WHOICD11Error:
        raise
    except (requests.RequestException, ValueError, TypeError, OverflowError):
        raise WHOICD11Error("WHO ICD-11 authentication is temporarily unavailable.")



def get_who_icd11_entity(uri):
    """Fetch and normalize one exact entity in the configured MMS release."""
    from urllib.parse import urlsplit

    release = settings.WHO_ICD_RELEASE
    language = settings.WHO_ICD_LANGUAGE or "en"

    if not isinstance(uri, str) or not uri:
        raise WHOICD11Error("A WHO ICD-11 entity URI is required.")

    try:
        parsed = urlsplit(uri)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise WHOICD11Error("The WHO ICD-11 entity URI is invalid for this release.")

    expected_prefix = f"/icd/release/11/{release}/mms/"

    if (
        hostname != "id.who.int"
        or not parsed.path.startswith(expected_prefix)
        or parsed.scheme not in ("http", "https")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or port not in (None, 443, 80)
    ):
        raise WHOICD11Error("The WHO ICD-11 entity URI is invalid for this release.")

    entity_path = parsed.path[len(expected_prefix):]
    entity_parts = entity_path.split("/")

    if (
        len(entity_parts) not in (1, 2)
        or not entity_parts[0].isdigit()
        or (
            len(entity_parts) == 2
            and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._~-]*", entity_parts[1])
        )
    ):
        raise WHOICD11Error("The WHO ICD-11 entity URI is invalid.")

    cache_key = "who_icd11_entity:" + hashlib.sha256(
        f"{release}|{language}|{uri}".encode("utf-8")
    ).hexdigest()

    cached_entity = cache.get(cache_key)
    if cached_entity is not None:
        return cached_entity

    endpoint = f"https://id.who.int{parsed.path}"
    token = _get_access_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "API-Version": "v2",
        "Accept": "application/json",
        "Accept-Language": language,
    }

    try:
        response = requests.get(
            endpoint,
            headers=headers,
            timeout=(5, 20),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise WHOICD11Error("WHO ICD-11 entity verification is temporarily unavailable.")

    if not isinstance(payload, dict):
        raise WHOICD11Error("WHO returned an invalid ICD-11 entity response.")

    title_value = payload.get("title", "")
    if isinstance(title_value, dict):
        title_value = title_value.get("@value", "")

    if not isinstance(title_value, str):
        raise WHOICD11Error("WHO returned incomplete ICD-11 entity information.")

    code_value = payload.get("code", "")
    returned_uri = payload.get("@id", "")

    if not isinstance(code_value, str) or not isinstance(returned_uri, str):
        raise WHOICD11Error("WHO returned incomplete ICD-11 entity information.")

    code = _clean_text(code_value)
    title = _clean_text(title_value)

    if not code or not title or not returned_uri:
        raise WHOICD11Error("WHO returned incomplete ICD-11 entity information.")

    if returned_uri.rstrip("/") != uri.rstrip("/"):
        raise WHOICD11Error("WHO returned an unexpected ICD-11 entity URI.")

    result = {
        "code": code,
        "title": title,
        "uri": returned_uri,
    }

    cache.set(cache_key, result, 3600)
    return result


def search_who_icd11(query):
    release = settings.WHO_ICD_RELEASE
    language = settings.WHO_ICD_LANGUAGE or "en"
    normalized_query = " ".join(str(query).split()).casefold()

    if not normalized_query:
        return []

    cache_key = "who_icd11_search:" + hashlib.sha256(
        f"{release}|{language}|{normalized_query}".encode("utf-8")
    ).hexdigest()

    cached_results = cache.get(cache_key)
    if cached_results is not None:
        return cached_results

    token = _get_access_token()

    url = f"{API_BASE}/release/11/{release}/mms/search"
    headers = {
        "Authorization": f"Bearer {token}",
        "API-Version": "v2",
        "Accept": "application/json",
        "Accept-Language": language,
    }

    try:
        response = requests.get(
            url,
            headers=headers,
            params={"q": normalized_query},
            timeout=(5, 20),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise WHOICD11Error("WHO ICD-11 search is temporarily unavailable.")

    if not isinstance(payload, dict):
        raise WHOICD11Error("WHO returned an invalid ICD-11 search response.")

    entities = payload.get("destinationEntities", [])

    if not isinstance(entities, list):
        raise WHOICD11Error("WHO returned an invalid ICD-11 search result list.")

    results = []

    for entity in entities[:20]:
        if not isinstance(entity, dict):
            continue

        code_value = entity.get("theCode", "")
        title_value = entity.get("title", "")
        uri = entity.get("id", "")

        if not isinstance(code_value, str) or not isinstance(title_value, str):
            continue

        code = _clean_text(code_value)
        title = _clean_text(title_value)

        if not code or not title or not isinstance(uri, str) or not uri:
            continue

        results.append({
            "code": code,
            "title": title,
            "uri": uri,
            "is_leaf": bool(entity.get("isLeaf", False)),
        })

    cache.set(cache_key, results, 300)
    return results
