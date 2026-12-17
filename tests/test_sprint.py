"""Regression tests for tiered practice, source prompts and portable chapter rounds."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_exam import fixture
from test_flexibility import database
from course import read, write
from items import classify, revision
from export import create, validate_progress
import synthesis


class Sprint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = fixture(self.root)
        self.plan = read(self.path)
        self.cards = self.plan['topics'][0]['cards']
        self.task = self.cards[1]
        self.task.update(level='A+',sprint=dict(minutes=7, brief_minutes=2, brief='2 + 4 = 6', value='多点'))

    def test_round_trip(self):
        write(self.path, self.plan)
        stats = synthesis.preflight(self.root,self.path)
        self.assertEqual(stats['各档']['A+']['精简分钟'],2)
        self.assertEqual(stats['各档']['A+']['题数'],1)
        synthesis.publish(self.root,self.path)
        out = create(self.root,formats='zip,md,html')
        db = database(out)
        self.assertEqual([c['level'] for c in db['cards']],['S','A+','B'])
        self.assertEqual(db['cards'][1]['sprint'],self.task['sprint'])
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            ref=json.loads(z.read('知识点索引.json'))[1]
            self.assertEqual(ref['level'],'A+')
            self.assertEqual(ref['revision'],db['cards'][1]['revision'])
            self.assertIn(ref['revision'],z.read('章节/01/会话接力.md').decode())
            for f in ('复习/SAB考前答题手册.md','章节/01/教学资料.md','练习/题库.md'):
                t=z.read(f).decode()
                self.assertIn(self.task['sprint']['brief'],t)
                self.assertIn(self.task['answer'],t)
            self.assertNotIn(self.task['sprint']['brief'],z.read('练习/闭卷抽查.md').decode())
            self.assertEqual(z.read('复习/SAB考前答题手册.md').decode(),next(out.glob('*.md')).read_text('utf8'))

    def test_invalid_sprint(self):
        for x in [dict(minutes=0), dict(minutes=True), dict(minutes=3,brief_minutes=2),
                  dict(minutes=3,brief='x',brief_minutes=3),dict(minutes=2,value='必得10分')]:
            with self.assertRaises(ValueError):
                classify(dict(self.task,sprint=x))
        with self.assertRaises(ValueError):
            classify(dict(self.task,exam='本届明确不考',evidence=['通知']))

    def test_grade_never_depends_on_time(self):
        card=dict(self.task,kind='练习')
        sig=revision(card)
        card['sprint']['minutes']=120
        self.assertEqual(classify(card),('练习','A+'))
        self.assertEqual(revision(card),sig)
        card['sprint']['brief']='错解'
        self.assertNotEqual(revision(card),sig)

    def test_delta_is_not_a_snapshot(self):
        with self.assertRaises(ValueError):
            validate_progress(dict(version=1,course='K',delta=True,items={}),'K')

    def test_missing_minutes_do_not_depend_on_phrasing(self):
        from sprint import estimate
        self.assertEqual(estimate(dict(type='概念',question='什么是抽样？')),
                         estimate(dict(type='计算',answer='重复' * 900)))
        self.assertTrue(estimate({})['estimated'])
