from __future__ import annotations


def get_page_id_from_url(url: str) -> str:
    return url.strip().lower().partition("pages/")[2].split("/", 1)[0]


def page_view_url(base_url: str, page_id: str) -> str:
    return f"{base_url}/wiki/pages/viewpage.action?pageId={page_id}"


def storage_body_from_text(text: str) -> str:
    return f"<p>{text}</p>" if text else "<p></p>"


def draft_page_title(titulo: str) -> str:
    return f"[RASCUNHO] {titulo}"


def draft_page_body(body_storage: str) -> str:
    return (
        "<ac:structured-macro ac:name=\"info\">"
        "<ac:rich-text-body>"
        "<p>Rascunho da pipeline de documentação — aprove antes de publicar.</p>"
        "</ac:rich-text-body>"
        "</ac:structured-macro>"
        f"{body_storage}"
    )


def published_draft_title(titulo: str) -> str:
    return f"[PUBLISHED] {titulo}"
