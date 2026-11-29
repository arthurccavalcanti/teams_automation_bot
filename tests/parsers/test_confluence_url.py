from documentation_pipeline.utils.utils_confluence import get_page_id_from_url


def test_get_page_id_from_wiki_pages_url():
    url = (
        "https://example.atlassian.net/wiki/spaces/MOCK1/pages/"
        "4587433855/Mapeamento+de+Servicos+-+MOCK1"
    )
    assert get_page_id_from_url(url) == "4587433855"
