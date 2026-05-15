"""ERP 로그인/로그아웃 클라이언트.

requests.Session으로 쿠키를 유지하고, 로그인 페이지의 <form>을 파싱해
필드 이름과 hidden 값(CSRF 등)을 자동으로 채워 POST 한다.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

log = logging.getLogger("erp")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)


@dataclass
class ErpConfig:
    base_url: str
    login_path: str = "/"
    logout_path: str = "/logout"
    username: str = ""
    password: str = ""
    username_field: str = ""
    password_field: str = ""
    extra_fields: dict[str, str] = field(default_factory=dict)
    success_text: str = ""
    fail_text: str = ""
    timeout: int = 15

    @classmethod
    def from_env(cls) -> "ErpConfig":
        extra_raw = os.environ.get("ERP_EXTRA_FIELDS", "").strip()
        extra: dict[str, str] = {}
        if extra_raw:
            try:
                extra = {str(k): str(v) for k, v in json.loads(extra_raw).items()}
            except json.JSONDecodeError as exc:
                raise SystemExit(f"ERP_EXTRA_FIELDS JSON 파싱 실패: {exc}") from exc

        cfg = cls(
            base_url=os.environ.get("ERP_BASE_URL", "https://erp.checkmal.com").rstrip("/"),
            login_path=os.environ.get("ERP_LOGIN_PATH", "/"),
            logout_path=os.environ.get("ERP_LOGOUT_PATH", "/logout"),
            username=os.environ.get("ERP_USERNAME", ""),
            password=os.environ.get("ERP_PASSWORD", ""),
            username_field=os.environ.get("ERP_USERNAME_FIELD", ""),
            password_field=os.environ.get("ERP_PASSWORD_FIELD", ""),
            extra_fields=extra,
            success_text=os.environ.get("ERP_LOGIN_SUCCESS_TEXT", ""),
            fail_text=os.environ.get("ERP_LOGIN_FAIL_TEXT", ""),
        )
        if not cfg.username or not cfg.password:
            raise SystemExit("ERP_USERNAME / ERP_PASSWORD 가 .env 에 설정되어 있어야 합니다.")
        return cfg


class ErpClient:
    def __init__(self, cfg: ErpConfig) -> None:
        self.cfg = cfg
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_UA,
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            }
        )

    def _abs(self, path: str) -> str:
        return urljoin(self.cfg.base_url + "/", path.lstrip("/"))

    def probe(self) -> dict[str, Any]:
        """로그인 페이지를 가져와 폼 구조를 분석해서 반환."""
        url = self._abs(self.cfg.login_path)
        resp = self.session.get(url, timeout=self.cfg.timeout)
        resp.raise_for_status()
        return self._parse_login_form(resp.text, base=resp.url)

    def _parse_login_form(self, html: str, base: str) -> dict[str, Any]:
        soup = BeautifulSoup(html, "html.parser")

        forms = soup.find_all("form")
        chosen = None
        for form in forms:
            if form.find("input", attrs={"type": "password"}):
                chosen = form
                break
        if chosen is None and forms:
            chosen = forms[0]
        if chosen is None:
            raise RuntimeError("로그인 페이지에서 <form>을 찾지 못했습니다. JS 기반일 가능성.")

        action = chosen.get("action") or base
        method = (chosen.get("method") or "post").lower()
        inputs: dict[str, str] = {}
        username_field = self.cfg.username_field
        password_field = self.cfg.password_field

        for inp in chosen.find_all(["input", "select", "textarea"]):
            name = inp.get("name")
            if not name:
                continue
            itype = (inp.get("type") or "").lower()
            value = inp.get("value", "")
            inputs[name] = value
            if itype == "password" and not password_field:
                password_field = name
            elif itype in ("text", "email", "tel", "") and not username_field:
                # 첫 번째 텍스트성 input을 사용자 ID 필드로 추정
                if name.lower() in {"id", "userid", "user_id", "username", "loginid",
                                    "login_id", "memberid", "member_id", "email"} or not username_field:
                    username_field = name

        return {
            "action": urljoin(base, action),
            "method": method,
            "inputs": inputs,
            "username_field": username_field,
            "password_field": password_field,
        }

    def login(self) -> bool:
        form = self.probe()
        if not form["password_field"]:
            raise RuntimeError("password 필드를 찾지 못했습니다.")
        if not form["username_field"]:
            raise RuntimeError("username 필드를 찾지 못했습니다. ERP_USERNAME_FIELD 로 지정하세요.")

        payload = dict(form["inputs"])
        payload[form["username_field"]] = self.cfg.username
        payload[form["password_field"]] = self.cfg.password
        payload.update(self.cfg.extra_fields)

        log.info("로그인 POST -> %s (user_field=%s)", form["action"], form["username_field"])
        resp = self.session.request(
            form["method"].upper(),
            form["action"],
            data=payload,
            timeout=self.cfg.timeout,
            allow_redirects=True,
        )
        return self._check_login_success(resp)

    def _check_login_success(self, resp: requests.Response) -> bool:
        body = resp.text
        if self.cfg.fail_text and self.cfg.fail_text in body:
            log.warning("로그인 실패 텍스트 감지: %s", self.cfg.fail_text)
            return False
        if self.cfg.success_text:
            ok = self.cfg.success_text in body
            log.info("성공 텍스트 매칭: %s", ok)
            return ok
        # 휴리스틱: 200 OK + 세션 쿠키 발급 + 응답에 password input 이 없으면 성공으로 본다.
        if resp.status_code != 200:
            return False
        if not self.session.cookies:
            return False
        soup = BeautifulSoup(body, "html.parser")
        still_login_page = soup.find("input", attrs={"type": "password"}) is not None
        return not still_login_page

    def logout(self) -> bool:
        url = self._abs(self.cfg.logout_path)
        log.info("로그아웃 GET -> %s", url)
        resp = self.session.get(url, timeout=self.cfg.timeout, allow_redirects=True)
        return resp.status_code in (200, 302)
