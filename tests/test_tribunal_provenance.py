import json

import pytest

from backend.tribunal_v11 import validate

TEXT = 'Revenue increased in the financial quarter.'
EVIDENCE = [{'id': 'p1', 'text': TEXT, 'status': 'official_host_page_verified',
             'url': 'https://www.nseindia.com/filing.pdf'}]


@pytest.mark.parametrize('source', ['https://evil.example/fake.pdf', 'http://www.nseindia.com/filing.pdf'])
def test_unsupported_source_url_is_rejected(source):
    raw = json.dumps({'claims': [{'evidence_id': 'p1', 'quote': TEXT, 'source_url': source}]})
    assert validate(raw, EVIDENCE)['status'] == 'abstained'


def test_interpretation_cannot_introduce_an_unsupplied_url():
    raw = json.dumps({'claims': [{'evidence_id': 'p1', 'quote': TEXT,
                                  'interpretation': 'See https://evil.example/filing for details.'}]})
    assert validate(raw, EVIDENCE)['rejected'] == 1


def test_source_url_matching_supplied_record_is_accepted():
    raw = json.dumps({'claims': [{'evidence_id': 'p1', 'quote': TEXT,
                                  'source_url': EVIDENCE[0]['url']}]})
    claim = validate(raw, EVIDENCE)['claims'][0]
    assert claim['quotation_verified']
    assert not claim['semantic_entailment_verified']
