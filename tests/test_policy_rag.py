"""Policy RAG — citations, versioning and abstention."""
from fintrust.evidence import policy_rag


def test_retrieval_returns_cited_passages():
    res = policy_rag.retrieve_policy(
        "unauthorized card payment unrecognized device geo mismatch "
        "authentication dispute routing"
    )
    assert not res.abstained
    assert res.citations, "expected at least one citation"
    top = res.citations[0]
    assert top.document.startswith("POL-")
    assert top.version
    assert top.section
    assert top.chunk_id.startswith(top.document)
    assert len(top.excerpt) > 20


def test_card_query_prefers_card_policy():
    res = policy_rag.retrieve_policy(
        "unauthorized card transaction dispute elevated risk routing"
    )
    docs = {c.document for c in res.citations}
    assert "POL-CARD-001" in docs


def test_abstains_on_out_of_scope_query():
    res = policy_rag.retrieve_policy(
        "zzz qqq xylophone quantum entanglement taxation treaty"
    )
    assert res.abstained
    assert "threshold" in (res.reason or "")


def test_abstains_when_index_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(policy_rag.config, "POLICY_DIR", tmp_path)
    policy_rag.reset_index()
    res = policy_rag.retrieve_policy("unauthorized card dispute")
    assert res.abstained
    assert "empty" in (res.reason or "")
