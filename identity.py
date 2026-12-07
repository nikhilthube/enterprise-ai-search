"""Optional RS256 access-token verification for a configured identity provider.

Default is local bearer tokens. In OIDC mode there is no local-token fallback.
The operator must supply an independently trusted RSA public key and claim map.
No browser login flow or automatic key discovery is implied.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from functools import lru_cache

def auth_mode():
    mode=os.getenv("SEARCH_AUTH_MODE","local")
    if mode not in ("local","oidc"):
        raise PermissionError("Authentication configuration invalid")
    return mode

@lru_cache(maxsize=4)
def config(issuer,audience,keyfile,groupmap):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    uri=urlsplit(issuer)
    if uri.scheme!="https" or not uri.hostname or uri.username or uri.password or uri.query or uri.fragment:
        raise ValueError("Trusted HTTPS issuer required")
    if not audience or not keyfile:
        raise ValueError("Audience and key are required")
    key=serialization.load_pem_public_key(Path(keyfile).read_bytes())
    if not isinstance(key,RSAPublicKey) or key.key_size<2048:
        raise ValueError("RSA public key of at least 2048 bits required")
    mapping=json.loads(groupmap)
    if not isinstance(mapping,dict) or not mapping or not all(isinstance(k,str) and k and isinstance(v,str) and v for k,v in mapping.items()):
        raise ValueError("Explicit group mapping required")
    return issuer,audience,key,mapping

def external_groups(token):
    import jwt
    try:
        issuer,audience,key,mapping=config(
            os.getenv("SEARCH_OIDC_ISSUER",""),os.getenv("SEARCH_OIDC_AUDIENCE",""),
            os.getenv("SEARCH_OIDC_PUBLIC_KEY_FILE",""),os.getenv("SEARCH_OIDC_GROUP_MAP",""))
        if len(token)>16384:
            raise ValueError("Token too long")
        header=jwt.get_unverified_header(token)
        if str(header.get("typ","")).lower() not in ("at+jwt","application/at+jwt"):
            raise ValueError("RFC 9068 access token type required")
        claims=jwt.decode(token,key,algorithms=["RS256"],issuer=issuer,audience=audience,
            options={"require":["exp","iat","sub","iss","aud"]})
        if not isinstance(claims["sub"],str) or not claims["sub"].strip():
            raise ValueError("Invalid subject")
        if type(claims["iat"]) is not int or type(claims["exp"]) is not int or not 0<claims["exp"]-claims["iat"]<=900:
            raise ValueError("Only short-lived access tokens are accepted")
        groups=claims.get("groups")
        if not isinstance(groups,list) or not all(isinstance(g,str) for g in groups):
            raise ValueError("Invalid groups claim")
        authorized=sorted({mapping[g] for g in groups if g in mapping})
        if not authorized:
            raise ValueError("No mapped group")
        return authorized
    except (jwt.PyJWTError,ValueError,TypeError,OSError,KeyError) as exc:
        raise PermissionError("Invalid access token") from exc
