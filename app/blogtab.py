"""블로그탭 HTML(네이버 검색 결과)에서 노출 카드를 순서대로 뽑는 파서.

표준 라이브러리 html.parser 만 쓴다(추가 설치 없이 동작해야 하므로).
브라우저 없이 HTTP로 받은 PC 검색 결과 HTML에서 블로그탭 목록을 그대로 읽는다.
"""
from __future__ import annotations

import html as html_mod
import re
from html.parser import HTMLParser

LIST_CLASS = "fds-ugc-single-intention-item-list-tab"
_BLOG_HREF_RE = re.compile(r"blog\.naver\.com/([A-Za-z0-9_.\-]+)/(\d+)")
_TAG_RE = re.compile(r"<[^>]+>")


def _text_of(chunk: str) -> str:
    s = _TAG_RE.sub(" ", chunk or "")
    s = html_mod.unescape(s)
    return re.sub(r"\s+", " ", s).replace("새 창 열림", "").strip()


class _CardParser(HTMLParser):
    """한 카드(div 서브트리)에서 제목·작성자·요약·링크를 뽑는다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.buf: list[list[str]] = []      # 열린 요소별 글자 모음
        self.fields: dict[str, str] = {}
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        self.stack.append({"tag": tag, "class": cls})
        self.buf.append([])
        if tag == "a":
            href = a.get("href") or ""
            if href:
                self.hrefs.append(href)

    def handle_endtag(self, tag):
        if not self.stack:
            return
        node = self.stack.pop()
        text = "".join(self.buf.pop()) if self.buf else ""
        cls = node.get("class") or ""
        if cls:
            t = _text_of(text)
            if t:
                for key, name in (("sds-comps-text-type-headline1", "title"),
                                  ("fds-ugc-ellipsis2", "title2"),
                                  ("sds-comps-profile-info-title-text", "author"),
                                  ("fds-ugc-ellipsis3", "snippet"),
                                  ("sds-comps-text-type-body1", "snippet2")):
                    if key in cls and len(t) > len(self.fields.get(name, "")):
                        self.fields[name] = t
        # 부모 요소에도 자식의 글자를 그대로 이어 붙인다(테두리 mark 태그 안 글자가 사라지지 않도록)
        if self.buf:
            self.buf[-1].append(text)

    def handle_data(self, data):
        if self.buf:
            self.buf[-1].append(data)


def _card_spans(html_text: str) -> list[str]:
    """목록 컨테이너의 직계 자식 div 들을 잘라 돌려준다."""
    m = re.search(r'class="[^"]*' + re.escape(LIST_CLASS) + r'[^"]*"', html_text)
    if not m:
        return []
    start = html_text.rfind("<div", 0, m.start())
    if start < 0:
        return []
    spans: list[str] = []
    depth = 0
    pos = start
    child_start = -1
    for tok in re.finditer(r"<(/?)div\b", html_text[start:]):
        closing = tok.group(1) == "/"
        idx = start + tok.start()
        if not closing:
            if depth == 1 and child_start < 0:
                child_start = idx
            depth += 1
        else:
            depth -= 1
            if depth == 1 and child_start >= 0:
                spans.append(html_text[child_start:idx])
                child_start = -1
            if depth <= 0:
                break
        pos = idx
    return spans


def parse_blog_tab_html(html_text: str, limit: int = 20) -> list[dict]:
    """검색 결과 HTML → [{rank, title, snippet, author, blog_id, post_id, url}]"""
    items: list[dict] = []
    rank = 0
    for card in _card_spans(html_text):
        m = _BLOG_HREF_RE.search(card)
        if not m:
            continue
        p = _CardParser()
        try:
            p.feed(card)
        except Exception:
            pass
        title = p.fields.get("title") or p.fields.get("title2") or ""
        author = p.fields.get("author") or ""
        snippet = max(p.fields.get("snippet") or "", p.fields.get("snippet2") or "", key=len)
        if not snippet:
            snippet = _text_of(card)[:300]
        href = "https://" + m.group(0)
        rank += 1
        items.append({"rank": rank, "title": title, "snippet": snippet, "author": author,
                      "blog_id": m.group(1), "post_id": m.group(2), "url": href})
        if len(items) >= limit:
            break
    return items


def page_blocked(html_text: str) -> bool:
    head = (html_text or "")[:6000]
    return bool(re.search(r"이용이 제한|자동 검색을 방지|보안 절차", head))
