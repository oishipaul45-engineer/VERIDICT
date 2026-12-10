from backend import advanced


def test_expanded_company_news_lookup(monkeypatch):
    expanded = sorted(
        symbol for symbol in advanced.UNIVERSE
        if symbol.endswith(".NS")
        and symbol.removesuffix(".NS") not in advanced.NAMES
    )
    assert expanded, "Expanded company universe is missing"

    symbol = expanded[0]
    queries = []

    def fake_search(query):
        queries.append(query)
        return []

    monkeypatch.setattr(advanced, "rss_search", fake_search)

    result = advanced.news(symbol)

    assert result is not None
    assert queries
    assert any(
        symbol.removesuffix(".NS") in query
        for query in queries
    )
