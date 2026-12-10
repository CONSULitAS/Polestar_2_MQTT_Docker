import base64
import hashlib
from datetime import datetime, timedelta

import pytest

import auth
from auth import AuthError, PolestarAuthClient, TokenError

#####################################
# fixtures


@pytest.fixture
def auth_client():
    return PolestarAuthClient(
        "https://polestarid.example.com/as",
        "https://www.polestar.com/sign-in-callback",
        "client-id",
        "Europe/Berlin",
    )

#####################################
# tests for auth flow helpers


def test_generate_code_verifier_and_challenge_returns_matching_pair():
    code_verifier, code_challenge = PolestarAuthClient._generate_code_verifier_and_challenge()

    expected_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode("utf-8")).digest()
    ).rstrip(b"=").decode("utf-8")

    assert code_verifier
    assert "=" not in code_verifier
    assert code_challenge == expected_challenge


def test_get_path_token_extracts_values(auth_client, monkeypatch, make_response):
    captured = {}

    def fake_get(url, allow_redirects=False):
        captured["url"] = url
        captured["allow_redirects"] = allow_redirects
        return make_response(
            status_code=200,
            headers={"Set-Cookie": "sessionid=abc123; Path=/; HttpOnly"},
            text="prefix action:/resume/path-token-42/continue suffix",
        )

    monkeypatch.setattr(
        auth_client,
        "_generate_code_verifier_and_challenge",
        lambda: ("fixed-verifier", "fixed-challenge"),
    )
    monkeypatch.setattr(auth.requests, "get", fake_get)

    path_token, cookie, code_verifier = auth_client.get_path_token()

    assert path_token == "path-token-42"
    assert cookie == "sessionid=abc123"
    assert code_verifier == "fixed-verifier"
    assert captured["allow_redirects"] is False
    assert "code_challenge=fixed-challenge" in captured["url"]


def test_get_path_token_raises_when_cookie_missing(auth_client, monkeypatch, make_response):
    monkeypatch.setattr(
        auth.requests,
        "get",
        lambda url, allow_redirects=False: make_response(status_code=200, headers={}, text="ok"),
    )

    with pytest.raises(AuthError, match="missing Set-Cookie"):
        auth_client.get_path_token()


def test_get_path_token_raises_when_action_marker_missing(auth_client, monkeypatch, make_response):
    monkeypatch.setattr(
        auth.requests,
        "get",
        lambda url, allow_redirects=False: make_response(
            status_code=200,
            headers={"Set-Cookie": "sessionid=abc123; Path=/; HttpOnly"},
            text="no-action-here",
        ),
    )

    with pytest.raises(AuthError, match="does not contain action marker"):
        auth_client.get_path_token()

#####################################
# tests for credential login flow


def test_perform_login_returns_code_from_redirect(auth_client, monkeypatch, make_response):
    def fake_post(url, headers=None, data=None, allow_redirects=False):
        return make_response(
            status_code=302,
            headers={
                "Location": "https://www.polestar.com/sign-in-callback?code=auth-code-123",
                "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            },
        )

    monkeypatch.setattr(auth.requests, "post", fake_post)

    code = auth_client.perform_login("user@example.com", "secret", "path-token", "cookie=value")

    assert code == "auth-code-123"


def test_perform_login_raises_when_location_header_missing(auth_client, monkeypatch, make_response):
    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None, allow_redirects=False: make_response(
            status_code=302,
            headers={},
        ),
    )

    with pytest.raises(AuthError, match="missing Location header"):
        auth_client.perform_login("user@example.com", "secret", "path-token", "cookie=value")


def test_perform_login_retries_when_uid_is_returned_first(auth_client, monkeypatch, make_response):
    responses = iter(
        [
            make_response(
                status_code=302,
                headers={"Location": "https://redirect.example/callback?uid=user-123"},
            ),
            make_response(
                status_code=302,
                headers={"Location": "https://redirect.example/callback?code=follow-up-code"},
            ),
        ]
    )

    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None, allow_redirects=False: next(responses),
    )

    code = auth_client.perform_login("user@example.com", "secret", "path-token", "cookie=value")

    assert code == "follow-up-code"


def test_perform_login_raises_when_follow_up_location_missing(
    auth_client,
    monkeypatch,
    make_response,
):
    responses = iter(
        [
            make_response(
                status_code=302,
                headers={"Location": "https://redirect.example/callback?uid=user-123"},
            ),
            make_response(status_code=302, headers={}),
        ]
    )

    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None, allow_redirects=False: next(responses),
    )

    with pytest.raises(AuthError, match="follow-up redirect missing Location header"):
        auth_client.perform_login("user@example.com", "secret", "path-token", "cookie=value")

#####################################
# tests for token endpoints


def test_get_api_token_returns_tokens_and_expiry(auth_client, monkeypatch, make_response):
    before_call = datetime.now()

    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None: make_response(
            status_code=200,
            json_data={
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "expires_in": 300,
            },
        ),
    )

    access_token, expiry_time, refresh_token = auth_client.get_api_token("code-123", "verifier-123")

    assert access_token == "access-token"
    assert refresh_token == "refresh-token"
    assert (
        before_call + timedelta(seconds=295)
        <= expiry_time
        <= before_call + timedelta(seconds=305)
    )


def test_get_api_token_raises_for_error_payload(auth_client, monkeypatch, make_response):
    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None: make_response(
            status_code=400,
            json_data={"errors": [{"message": "invalid_grant"}]},
        ),
    )

    with pytest.raises(TokenError, match="token exchange failed"):
        auth_client.get_api_token("bad-code", "verifier")

#####################################
# tests for token lifecycle handling


def test_ensure_valid_token_returns_existing_token_when_not_expiring(auth_client):
    expiry_time = datetime.now() + timedelta(minutes=10)

    result = auth_client.ensure_valid_token(
        "current-token", expiry_time, "refresh-token", "user@example.com", "secret"
    )

    assert result == ("current-token", expiry_time, "refresh-token")


def test_ensure_valid_token_uses_refresh_token_first(auth_client, monkeypatch):
    refreshed = ("new-token", datetime.now() + timedelta(minutes=30), "new-refresh")
    monkeypatch.setattr(auth_client, "refresh_access_token", lambda refresh_token: refreshed)

    result = auth_client.ensure_valid_token(
        "expired-token",
        datetime.now() + timedelta(seconds=10),
        "refresh-token",
        "user@example.com",
        "secret",
    )

    assert result == refreshed


def test_ensure_valid_token_falls_back_to_full_login_when_refresh_fails(auth_client, monkeypatch):
    fresh_login = ("fresh-token", datetime.now() + timedelta(minutes=30), "fresh-refresh")

    def fail_refresh(refresh_token):
        raise TokenError("refresh failed")

    monkeypatch.setattr(auth_client, "refresh_access_token", fail_refresh)
    monkeypatch.setattr(auth_client, "get_token", lambda email, password: fresh_login)

    result = auth_client.ensure_valid_token(
        "expired-token",
        datetime.now() + timedelta(seconds=10),
        "refresh-token",
        "user@example.com",
        "secret",
    )

    assert result == fresh_login

#####################################
# tests for Keycloak login flow


class FakeSession:
    def __init__(self, responses):
        self._responses = iter(responses)
        self.headers = {}
        self.cookies = auth.requests.cookies.RequestsCookieJar()
        self.calls = []

    def get(self, url, allow_redirects=False, headers=None):
        self.calls.append(("GET", url, headers, None))
        response = next(self._responses)
        response.url = url
        return response

    def post(self, url, headers=None, data=None, allow_redirects=False):
        self.calls.append(("POST", url, headers, data))
        response = next(self._responses)
        response.url = url
        return response


def test_parse_keycloak_page_extracts_login_action_and_message():
    html = """
    <script>
      const kcContext = {
        \"pageId\": \"login\",
        \"loginAction\": \"https://auth.polestar.com/realms/polestar/login-actions/authenticate?session_code=abc&amp;execution=123\",
        \"message\": { \"type\": \"error\", \"summary\": \"Invalid username or password.\" }
      };
    </script>
    """

    page = PolestarAuthClient._parse_keycloak_page(html)

    assert page["pageId"] == "login"
    assert page["loginAction"] == (
        "https://auth.polestar.com/realms/polestar/login-actions/authenticate?session_code=abc&execution=123"
    )
    assert page["messageType"] == "error"
    assert page["messageSummary"] == "Invalid username or password."


def test_get_authorization_code_supports_keycloak_redirect_flow(
    auth_client, monkeypatch, make_response
):
    keycloak_page = """
    <html><script>
      const kcContext = {
        \"pageId\": \"login\",
        \"loginAction\": \"https://auth.polestar.com/realms/polestar/login-actions/authenticate?session_code=abc\"
      };
    </script></html>
    """
    session = FakeSession(
        [
            make_response(
                status_code=302,
                headers={"Location": "https://auth.polestar.com/realms/polestar/protocol/openid-connect/auth?client_id=l3oopkc_10"},
            ),
            make_response(status_code=200, text=keycloak_page),
            make_response(
                status_code=302,
                headers={"Location": "https://polestarid.eu.polestar.com/as/abc/resume/as/authorization.ping"},
            ),
            make_response(
                status_code=302,
                headers={"Location": "https://www.polestar.com/sign-in-callback?code=kc-code-123&state=ea5aa2860f894a9287a4819dd5ada85c"},
            ),
        ]
    )

    monkeypatch.setattr(auth.requests, "Session", lambda: session)
    monkeypatch.setattr(
        auth_client,
        "_generate_code_verifier_and_challenge",
        lambda: ("fixed-verifier", "fixed-challenge"),
    )

    code, code_verifier = auth_client.get_authorization_code("user@example.com", "secret")

    assert code == "kc-code-123"
    assert code_verifier == "fixed-verifier"
    post_calls = [call for call in session.calls if call[0] == "POST"]
    assert post_calls[0][1].startswith("https://auth.polestar.com/realms/polestar/login-actions/authenticate")
    assert post_calls[0][3]["username"] == "user@example.com"
    assert post_calls[0][3]["password"] == "secret"


#####################################
# tests for secret masking in log output


def test_mask_secret_hides_value_but_keeps_fingerprint():
    masked = auth._mask_secret("super-secret-token")

    assert "super-secret-token" not in masked
    assert "18 chars" in masked
    assert masked == auth._mask_secret("super-secret-token")
    assert masked != auth._mask_secret("other-token")
    assert auth._mask_secret(None) == "NONE"


def test_get_api_token_does_not_log_secrets(auth_client, monkeypatch, make_response, capsys):
    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None: make_response(
            status_code=200,
            json_data={
                "access_token": "access-token-plain",
                "refresh_token": "refresh-token-plain",
                "expires_in": 300,
            },
        ),
    )

    auth_client.get_api_token("code-123", "verifier-123")

    output = capsys.readouterr().out
    assert "access-token-plain" not in output
    assert "refresh-token-plain" not in output
    assert "sha256:" in output


def test_refresh_access_token_does_not_log_secrets(
    auth_client, monkeypatch, make_response, capsys
):
    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None: make_response(
            status_code=200,
            json_data={
                "access_token": "refreshed-access-plain",
                "refresh_token": "rotated-refresh-plain",
                "expires_in": 300,
            },
        ),
    )

    auth_client.refresh_access_token("old-refresh-plain")

    output = capsys.readouterr().out
    assert "refreshed-access-plain" not in output
    assert "rotated-refresh-plain" not in output
    assert "old-refresh-plain" not in output


def test_login_flow_does_not_log_session_material(auth_client, monkeypatch, make_response, capsys):
    monkeypatch.setattr(
        auth_client,
        "_generate_code_verifier_and_challenge",
        lambda: ("verifier-plain", "challenge-plain"),
    )
    monkeypatch.setattr(
        auth.requests,
        "get",
        lambda url, allow_redirects=False: make_response(
            status_code=200,
            headers={"Set-Cookie": "sessionid=cookie-plain; Path=/; HttpOnly"},
            text="prefix action:/resume/path-token-plain/continue suffix",
        ),
    )
    monkeypatch.setattr(
        auth.requests,
        "post",
        lambda url, headers=None, data=None, allow_redirects=False: make_response(
            status_code=302,
            headers={
                "Location": "https://www.polestar.com/sign-in-callback?code=auth-code-plain",
                "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            },
        ),
    )

    path_token, cookie, _verifier = auth_client.get_path_token()
    auth_client.perform_login("user@example.com", "secret", path_token, cookie)

    output = capsys.readouterr().out
    assert "verifier-plain" not in output
    assert "cookie-plain" not in output
    assert "path-token-plain" not in output
    assert "auth-code-plain" not in output
