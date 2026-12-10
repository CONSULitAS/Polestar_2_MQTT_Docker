#!/usr/bin/python3

import base64
import hashlib
import json
import os
import re
import urllib.parse
from datetime import datetime, timedelta

import requests

#####################################
# custom exceptions


class AuthError(Exception):
    """Raised when the full login flow fails."""


class TokenError(Exception):
    """Raised when token exchange or refresh fails."""


def _mask_secret(value):
    # Log only a fingerprint: rotation stays visible, the value stays secret.
    if not value:
        return "NONE"
    text = str(value)
    fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return f"<{len(text)} chars, sha256:{fingerprint}>"


class PolestarAuthClient:
    #####################################
    # setup

    def __init__(self, id_uri, redirect_uri, client_id, tz):
        self.id_uri = id_uri
        self.redirect_uri = redirect_uri
        self.client_id = client_id
        self.tz = tz

    #####################################
    # internal helper methods

    @staticmethod
    def _generate_code_verifier_and_challenge():
        # PKCE pair used for authorization code flow.
        code_verifier = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode("utf-8")
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode("utf-8")).digest()
        ).rstrip(b"=").decode("utf-8")
        return code_verifier, code_challenge

    @staticmethod
    def _extract_query_param_from_location(location, param_name):
        # Extract the first query parameter value from a redirect location.
        if not location:
            return None

        parsed = urllib.parse.urlparse(location)
        values = urllib.parse.parse_qs(parsed.query).get(param_name, [])
        return values[0] if values else None

    @staticmethod
    def _extract_path_token(response_body):
        # Parse the temporary path token from the authorization HTML response.
        marker = "action:"
        if marker not in response_body:
            raise AuthError("get_path_token(): response body does not contain action marker")

        action_value = response_body.split(marker, 1)[1].strip().split()[0]
        # expected format contains '/<path_token>/' where path token is segment 2
        segments = action_value.split("/")
        if len(segments) < 3 or not segments[2]:
            raise AuthError("get_path_token(): could not extract path token from response body")

        return segments[2]

    @staticmethod
    def _unescape_js_string(value):
        return value.replace("\\u0026", "&").replace("\\/", "/").replace("&amp;", "&")

    @classmethod
    def _parse_keycloak_page(cls, html):
        # Read Keycloak login metadata from kcContext in the HTML page.
        if not isinstance(html, str):
            return None

        login_action_match = re.search(r'"loginAction"\s*:\s*"([^"]+)"', html)
        if not login_action_match and "kcContext" not in html:
            return None

        message_block_match = re.search(r'"message"\s*:\s*\{([^}]*)\}', html)
        message_block = message_block_match.group(1) if message_block_match else ""
        message_type = re.search(r'"type"\s*:\s*"([^"]+)"', message_block)
        message_summary = re.search(r'"summary"\s*:\s*"([^"]+)"', message_block)
        page_id = re.search(r'"pageId"\s*:\s*"([^"]+)"', html)

        return {
            "loginAction": (
                cls._unescape_js_string(login_action_match.group(1))
                if login_action_match
                else None
            ),
            "pageId": page_id.group(1) if page_id else None,
            "messageType": message_type.group(1) if message_type else None,
            "messageSummary": message_summary.group(1) if message_summary else None,
        }

    def _follow_redirects(self, session, response, current_url, expected_state, max_hops=20):
        # Follow redirects manually so cookies are preserved across hosts.
        for _ in range(max_hops):
            if response.status_code < 300 or response.status_code >= 400:
                return {"response": response, "url": current_url}

            location = response.headers.get("Location")
            if not location:
                return {"response": response, "url": current_url}

            next_url = urllib.parse.urljoin(current_url, location)
            if next_url.startswith(self.redirect_uri):
                error = self._extract_query_param_from_location(next_url, "error")
                if error:
                    error_description = self._extract_query_param_from_location(
                        next_url,
                        "error_description",
                    )
                    message = f"perform_login(): authorization error: {error}"
                    if error_description:
                        message += f" ({error_description})"
                    raise AuthError(message)

                state = self._extract_query_param_from_location(next_url, "state")
                if state and state != expected_state:
                    raise AuthError("perform_login(): state mismatch in callback")

                code = self._extract_query_param_from_location(next_url, "code")
                return {"code": code, "url": next_url}

            current_url = next_url
            response = session.get(
                current_url,
                allow_redirects=False,
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
                },
            )

        raise AuthError("perform_login(): too many redirects during login flow")

    def _perform_pingfederate_login(self, session, email, password, path_token):
        # Legacy PingFederate login form flow (kept as fallback).
        url = f"{self.id_uri}/{path_token}/resume/as/authorization.ping?client_id={self.client_id}"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        data = (
            f"pf.username={urllib.parse.quote(email, safe='')}"
            f"&pf.pass={urllib.parse.quote(password, safe='')}"
        )

        response = session.post(url, headers=headers, data=data, allow_redirects=False)
        if response.status_code not in (302, 303):
            raise AuthError(
                f"perform_login(): status={response.status_code}, expected redirect after login"
            )

        location = response.headers.get("Location")
        if not location:
            raise AuthError("perform_login(): redirect response missing Location header")

        uid = self._extract_query_param_from_location(location, "uid")
        code = self._extract_query_param_from_location(location, "code")
        if code is None and uid:
            # Some responses first return uid and require a follow-up submit.
            follow_up = session.post(
                url,
                headers=headers,
                data={"pf.submit": True, "subject": uid},
                allow_redirects=False,
            )
            if follow_up.status_code not in (302, 303):
                raise AuthError(
                    "perform_login(): follow-up request did not return redirect "
                    f"(status={follow_up.status_code})"
                )
            return follow_up, url

        return response, url

    #####################################
    # auth/token flow

    def get_login_flow(self, session):
        # Start the auth flow and return the first login page/redirect result.
        code_verifier, code_challenge = self._generate_code_verifier_and_challenge()
        state = "ea5aa2860f894a9287a4819dd5ada85c"

        params = urllib.parse.urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "scope": "openid profile email customer:attributes",
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        url = f"{self.id_uri}/authorization.oauth2?{params}"
        response = session.get(
            url,
            allow_redirects=False,
            headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
        )

        if response.status_code not in (302, 303, 200):
            raise AuthError(
                f"get_path_token(): status={response.status_code}, expected one of 200/302/303"
            )

        step = self._follow_redirects(session, response, url, state)
        return step, code_verifier, state

    def get_path_token(self):
        # Start the auth flow and collect cookie + path token for login submission.
        code_verifier, code_challenge = self._generate_code_verifier_and_challenge()

        params = urllib.parse.urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "scope": "openid profile email customer:attributes",
                "state": "ea5aa2860f894a9287a4819dd5ada85c",
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        url = f"{self.id_uri}/authorization.oauth2?{params}"
        response = requests.get(url, allow_redirects=False)

        if response.status_code not in (302, 303, 200):
            raise AuthError(
                f"get_path_token(): status={response.status_code}, expected one of 200/302/303"
            )

        cookies = response.headers.get("Set-Cookie")
        if not cookies:
            raise AuthError("get_path_token(): missing Set-Cookie in response")
        cookie = cookies.split(";")[0]

        path_token = self._extract_path_token(response.text)

        print(f"  code_verifier  = {_mask_secret(code_verifier)}")
        print(f"  code_challenge = {code_challenge}")
        print(f"  cookies        = {_mask_secret(cookies)}")
        print(f"  cookie         = {_mask_secret(cookie)}")
        print(f"  path_token     = {_mask_secret(path_token)}")

        return path_token, cookie, code_verifier

    def perform_login(self, email, password, path_token, cookie):
        # Submit credentials and extract authorization code from redirect.
        url = f"{self.id_uri}/{path_token}/resume/as/authorization.ping?client_id={self.client_id}"
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Cookie": cookie}
        data = (
            f"pf.username={urllib.parse.quote(email, safe='')}"
            f"&pf.pass={urllib.parse.quote(password, safe='')}"
        )

        response = requests.post(url, headers=headers, data=data, allow_redirects=False)
        if response.status_code not in (302, 303):
            raise AuthError(
                f"perform_login(): status={response.status_code}, expected redirect after login"
            )

        max_age = response.headers.get("Strict-Transport-Security", "")
        if "max-age=" in max_age:
            max_age = max_age.split("max-age=")[1].split(";")[0]
        print(f"  max_age    = {max_age}")

        location = response.headers.get("Location")
        if not location:
            raise AuthError("perform_login(): redirect response missing Location header")

        uid = self._extract_query_param_from_location(location, "uid")
        code = self._extract_query_param_from_location(location, "code")
        print(f"  uid        = {uid if uid else 'NONE'}")
        print(f"  code       = {_mask_secret(code)}")

        if code is None and uid:
            # Some responses first return uid and require a follow-up submit.
            print("   handle missing code")
            follow_up_data = {"pf.submit": True, "subject": uid}
            follow_up = requests.post(
                url,
                headers=headers,
                data=follow_up_data,
                allow_redirects=False,
            )

            if follow_up.status_code not in (302, 303):
                raise AuthError(
                    "perform_login(): follow-up request did not return redirect "
                    f"(status={follow_up.status_code})"
                )

            follow_up_location = follow_up.headers.get("Location")
            if not follow_up_location:
                raise AuthError("perform_login(): follow-up redirect missing Location header")

            code = self._extract_query_param_from_location(follow_up_location, "code")
            print(f"   code = {_mask_secret(code)}")

        if code is None:
            raise AuthError(
                "perform_login(): no authorization code received; verify credentials and T&C state"
            )

        return code

    def get_authorization_code(self, email, password):
        # Perform the full browser-like login flow and return an authorization code.
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36",
                "Accept-Language": "de-DE,de;q=0.9",
            }
        )

        step, code_verifier, state = self.get_login_flow(session)
        if step.get("code"):
            return step["code"], code_verifier

        response = step.get("response")
        if response is None:
            raise AuthError("perform_login(): no login page received")

        html = response.text if isinstance(response.text, str) else ""
        path_token = None
        marker = "action:"
        if marker in html:
            try:
                path_token = self._extract_path_token(html)
            except AuthError:
                path_token = None

        if path_token:
            login_response, login_url = self._perform_pingfederate_login(
                session,
                email,
                password,
                path_token,
            )
            step = self._follow_redirects(session, login_response, login_url, state)
            if step.get("code"):
                return step["code"], code_verifier
            response = step.get("response")
            html = response.text if response is not None and isinstance(response.text, str) else ""

        page = self._parse_keycloak_page(html)
        if not page or not page.get("loginAction"):
            status = response.status_code if response is not None else "unknown"
            raise AuthError(f"perform_login(): unsupported login page (status={status})")

        login_response = session.post(
            page["loginAction"],
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={"username": email, "password": password, "credentialId": ""},
            allow_redirects=False,
        )
        step = self._follow_redirects(session, login_response, page["loginAction"], state)

        for _ in range(3):
            if step.get("code"):
                return step["code"], code_verifier

            response = step.get("response")
            html = response.text if response is not None and isinstance(response.text, str) else ""
            page = self._parse_keycloak_page(html)
            if not page:
                status = response.status_code if response is not None else "unknown"
                raise AuthError(
                    f"perform_login(): unexpected response after login (status={status})"
                )

            if page.get("pageId") in {"login", "login-password", "login-username"}:
                message = page.get("messageSummary") or "check credentials"
                raise AuthError(f"perform_login(): login rejected ({message})")

            if page.get("pageId") == "terms" and page.get("loginAction"):
                terms_response = session.post(
                    page["loginAction"],
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    data={"accept": ""},
                    allow_redirects=False,
                )
                step = self._follow_redirects(session, terms_response, page["loginAction"], state)
                continue

            page_id = page.get("pageId") or "unknown"
            message = page.get("messageSummary")
            detail = f" ({message})" if message else ""
            raise AuthError(
                "perform_login(): additional login step required "
                f'"{page_id}"{detail}. Please complete login once in a browser.'
            )

        raise AuthError("perform_login(): no authorization code received")

    def get_api_token(self, token_request_code, code_verifier):
        # Exchange authorization code for access/refresh token pair.
        url = f"{self.id_uri}/token.oauth2"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        payload = {
            "grant_type": "authorization_code",
            "code": token_request_code,
            "code_verifier": code_verifier,
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
        }
        response = requests.post(url, headers=headers, data=payload)

        try:
            response_json = response.json()
        except ValueError:
            response_json = {"raw_response": response.text}

        if response.status_code != 200 or "errors" in response_json:
            raise TokenError(
                "get_api_token(): token exchange failed\n"
                f"status={response.status_code}\n"
                f"{json.dumps(response_json, indent=2)}"
            )

        access_token = response_json["access_token"]
        refresh_token = response_json["refresh_token"]
        expires_in = response_json["expires_in"]
        expiry_time = datetime.now() + timedelta(seconds=expires_in)

        print(f"  access_token  = {_mask_secret(access_token)}")
        print(f"  refresh_token = {_mask_secret(refresh_token)}")
        print(f"  expires_in    = {expires_in} (seconds)")
        print("  expiry_time   = " + expiry_time.isoformat())

        return access_token, expiry_time, refresh_token

    def get_token(self, email, password):
        # Full login flow: browser-like login (Keycloak or PingFederate) -> token exchange.
        print(" get_authorization_code()")
        auth_code, code_verifier = self.get_authorization_code(email, password)
        print(" get_api_token()")
        return self.get_api_token(auth_code, code_verifier)

    def refresh_access_token(self, refresh_token):
        # Refresh access token using the current refresh token.
        url = f"{self.id_uri}/token.oauth2"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.client_id,
        }
        response = requests.post(url, headers=headers, data=payload)

        try:
            response_json = response.json()
        except ValueError:
            response_json = {"raw_response": response.text}

        if response.status_code != 200 or "errors" in response_json:
            raise TokenError(
                "refresh_access_token(): refresh failed\n"
                f"status={response.status_code}\n"
                f"{json.dumps(response_json, indent=2)}"
            )

        access_token = response_json["access_token"]
        new_refresh_token = response_json["refresh_token"]
        expires_in = response_json["expires_in"]
        expiry_time = datetime.now() + timedelta(seconds=expires_in)

        print(f"  access_token  = {_mask_secret(access_token)}")
        print(f"  refresh_token = {_mask_secret(new_refresh_token)}")
        print(f"  expires_in    = {expires_in} seconds")
        print("  expiry_time   = " + expiry_time.isoformat())

        return access_token, expiry_time, new_refresh_token

    def ensure_valid_token(self, access_token, expiry_time, refresh_token, email, password):
        # Refresh shortly before expiry; otherwise keep current token.
        if expiry_time is None or datetime.now() >= expiry_time - timedelta(seconds=15):
            if refresh_token:
                print(" refresh_access_token()")
                try:
                    return self.refresh_access_token(refresh_token)
                except TokenError:
                    print(" get_token(), refresh_access_token() failed")
                    return self.get_token(email, password)
            print(" get_token(), no refresh token available")
            return self.get_token(email, password)

        return access_token, expiry_time, refresh_token
