import httpx

from tests.seed.bitbucket_seed import commit_hash_from_src_response


def test_commit_hash_from_empty_src_response():
    response = httpx.Response(
        201,
        headers={
            "Location": (
                "https://api.bitbucket.org/2.0/repositories/ws/repo/commit/"
                "df4bde7477a4f9464d7d1f551e7ba2a5c3e56900"
            )
        },
    )
    assert (
        commit_hash_from_src_response(response)
        == "df4bde7477a4f9464d7d1f551e7ba2a5c3e56900"
    )


def test_commit_hash_from_json_body():
    response = httpx.Response(201, json={"hash": "abc123"})
    assert commit_hash_from_src_response(response) == "abc123"
