"""Jira Cloud REST API 호출 (설계 5단계 6장, M7 PR 3). Atlassian MCP 대신 코드가 직접 부른다 (M7 결정).

인증은 이메일과 API 토큰의 Basic 인증이다. 값은 저장소에 없다.
- 클라우드 작업 환경: 환경의 네트워크 시크릿(사이트 호스트)에 등록한다. 프록시가 요청에 인증을 넣으므로 코드는 자리표시 값을 보낸다
- 그 밖의 환경: 환경 변수 JSM_EMAIL, JSM_API_TOKEN을 읽는다
"""

import os

import httpx

PLACEHOLDER = ("placeholder", "placeholder")


class JiraError(Exception):
    """Jira 호출이 실패했다."""


def site_host(site: str) -> str:
    """사이트 주소를 호스트 이름으로. 앞의 https://와 끝의 /는 뗀다."""
    host = site.strip().removeprefix("https://").removeprefix("http://").strip("/").lower()
    if not host or "/" in host:
        raise JiraError(f"사이트 주소가 호스트 이름이 아니다: {site!r} (예: 이름.atlassian.net)")
    return host


class JiraClient:
    def __init__(self, site: str, *, http: httpx.Client | None = None, env=None):
        env = os.environ if env is None else env
        host = site_host(site)
        email, token = env.get("JSM_EMAIL"), env.get("JSM_API_TOKEN")
        auth = (email, token) if email and token else PLACEHOLDER
        self.http = http or httpx.Client(base_url=f"https://{host}", auth=auth, timeout=30)

    def _call(self, method: str, path: str, **kwargs):
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise JiraError(f"Jira에 닿지 못했다 ({method} {path}): {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise JiraError(f"Jira가 거부했다 ({method} {path}): {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    def search(self, jql: str, fields: list[str]) -> list[dict]:
        """JQL에 맞는 티켓을 모두 돌려준다. 새 조회 주소(search/jql)는 쪽마다 nextPageToken으로 잇는다."""
        issues, token = [], None
        while True:
            body = {"jql": jql, "fields": fields, "maxResults": 50} | ({"nextPageToken": token} if token else {})
            page = self._call("POST", "/rest/api/3/search/jql", json=body)
            issues += page.get("issues") or []
            token = page.get("nextPageToken")
            if not token:
                return issues

    def add_comment(self, key: str, body: dict) -> None:
        self._call("POST", f"/rest/api/3/issue/{key}/comment", json={"body": body})

    def add_labels(self, key: str, labels: list[str]) -> None:
        self._call("PUT", f"/rest/api/3/issue/{key}", json={"update": {"labels": [{"add": label} for label in labels]}})
