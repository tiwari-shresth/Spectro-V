from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase, main
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import json

from app import Server
from engine import CASES, Mesh, seed_demo


class Reasoning(TestCase):
    def setUp(self):
        self.m = Mesh()

    def put(self, value='14 days', at='2026-11-01', context='Direct', source='Manual',
            confidence=.9, **kw):
        return self.m.ingest('Shop', 'returns', context, value, at, source, confidence, **kw)

    def get(self, at='2026-12-01', context='Direct'):
        return self.m.query('shop', 'Returns', context, at)

    def test_demo_scenarios(self):
        m = seed_demo()
        for name, *keys, status, answer in CASES:
            with self.subTest(name=name):
                r = m.query(*keys)
                self.assertEqual((r['status'], r['answer']), (status, answer))

    def test_revise_uses_exclusive_end(self):
        old = self.put()['id']
        decision = self.put('30 days','2026-11-21', replaces=old)
        self.assertEqual(decision['decision'], 'revised')
        self.assertEqual(self.get('2026-11-20')['answer'], '14 days')
        self.assertEqual(self.get('2026-11-21')['answer'], '30 days')
        self.assertEqual(self.get()['evidence'][0]['valid_until_exclusive'], '2026-11-21')

    def test_later_disagreement_does_not_silently_win(self):
        self.put()
        self.put('30 days','2026-11-21',source='Late claim',confidence=1)
        r = self.get()
        self.assertEqual(r['status'],'conflict')
        self.assertIsNone(r['answer'])
        self.assertEqual(len(r['evidence']),2)
        self.assertEqual(self.m.graph()['edges'][0]['relation'],'conflicts')

    def test_duplicate_is_idempotent_and_other_source_corroborates(self):
        old = self.put()['id']
        self.assertEqual(self.put(), {'decision':'duplicate','id':old})
        self.assertEqual(self.put(source='Independent')['decision'],'corroborated')
        self.assertEqual(len(self.m.claims),2)

    def test_context_isolated_and_future_not_current(self):
        self.put()
        self.put('21 days',context='Market')
        self.put('60 days','2030-01-01',source='Forecast')
        self.assertEqual(self.get()['answer'],'14 days')
        self.assertEqual(self.get(context='market')['answer'],'21 days')
        self.assertEqual(self.get(context='phone')['status'],'unknown')

    def test_dependency_becomes_invalid(self):
        old = self.put()['id']
        self.m.ingest('Shop','reminder','Direct','10 days','2026-11-02','SOP',.8,depends_on=old)
        self.put('30 days','2026-11-21',replaces=old)
        self.assertEqual(self.m.query('Shop','reminder','Direct','2026-11-05')['status'],'supported')
        self.assertEqual(self.m.query('Shop','reminder','Direct','2026-11-24')['status'],'dependency_gap')

    def test_invalid_revision_has_no_side_effect(self):
        old = self.put()['id']
        for bad in (
            {'at':'2026-10-01','replaces':old},
            {'at':'2026-11-02','context':'Market','replaces':old},
            {'at':'2026-11-02','replaces':old,'depends_on':old},
            {'at':'2026-02-30'},
            {'confidence':'nan'},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.put(**bad)
        self.assertEqual(len(self.m.claims),1)

    def test_revision_keeps_independent_conflict(self):
        old = self.put()['id']
        self.put('20 days','2026-11-20',source='Memo')
        ret = self.put('30 days','2026-11-21',source='Revision',replaces=old)
        self.assertEqual(ret['decision'],'conflict_after_revision')
        self.assertEqual(self.get()['status'],'conflict')


class LocalApp(TestCase):
    def test_local_home_query_graph_persist_and_invalid_request(self):
        with TemporaryDirectory() as temp:
            state = Path(temp) / 'state.json'
            with Server(('127.0.0.1',0),state) as server:
                worker = Thread(target=server.serve_forever,daemon=True)
                worker.start()
                base = f'http://127.0.0.1:{server.server_port}'
                try:
                    with urlopen(base,timeout=2) as home:
                        self.assertIn(b'MemoryMesh',home.read())
                    def get(path):
                        with urlopen(base+path,timeout=2) as response:
                            return json.load(response)
                    self.assertTrue(get('/api/graph')['edges'])
                    self.assertEqual(len(get('/api/cases')),3)
                    query = dict(entity='Test',attribute='name',context='Demo')
                    endpoint = '/api/query?' + urlencode(query)
                    self.assertEqual(get(endpoint)['status'],'unknown')
                    payload = query | dict(value='Lime', effective=date.today().isoformat(),
                                           source='Fixture',confidence=.7)
                    request = Request(base+'/api/claims',json.dumps(payload).encode(),
                                      {'Content-Type':'application/json'},method='POST')
                    with urlopen(request,timeout=2) as response:
                        self.assertEqual(response.status,201)
                    self.assertEqual(get(endpoint)['answer'],'Lime')
                    with self.assertRaises(HTTPError) as response:
                        get('/api/query?as_of=no')
                    self.assertEqual(response.exception.code,400)
                finally:
                    server.shutdown()
                    worker.join(timeout=2)
            with Server(('127.0.0.1',0),state) as restored:
                self.assertEqual(restored.mesh.query(**query)['answer'],'Lime')


if __name__ == '__main__':
    main()
