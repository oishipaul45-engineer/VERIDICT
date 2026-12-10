import pytest

from backend.tribunal import perspectives


@pytest.mark.parametrize(('relative', 'probability', 'bull_count', 'bear_count'), [
    (2, .7, 2, 1),
    (-2, .3, 0, 3),
    (0, .5, 1, 2),
])
def test_perspectives_retain_direction_and_volatility_disclosure(relative, probability, bull_count, bear_count):
    bull, bear, forensic = perspectives(relative, probability, 30, 20)
    assert len(bull) == bull_count and len(bear) == bear_count
    assert bear[-1]['evidence'] == ['E03']
    assert 'risk, not direction' in bear[-1]['text']
    assert len(forensic) == 3 and 'not independent' in forensic[1]['text']


def test_volatility_below_benchmark_does_not_create_bear_vote():
    bull, bear, _ = perspectives(1, .6, 10, 20)
    assert len(bull) == 2 and bear == []
