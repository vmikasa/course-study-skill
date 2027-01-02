"""Portable checks for exam updates, reliable practice and preserving prior work."""
from pathlib import Path
import tempfile
import unittest
import zipfile

from test_exam import fixture
from test_flexibility import database
from course import LESSONS, read, write
from export import create
from items import revision
import synthesis as syn


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=fixture(self.root)
        self.plan=read(self.path)
        self.plan['chapters'][0]['coverage']='已整理'
        self.topic=self.plan['topics'][0]
        self.cards=self.topic['cards']

    def publish(self):
        write(self.path,self.plan)
        return syn.publish(self.root,self.path)

    def test_material_index_and_replacement(self):
        f=self.root/'02_课件与教材/带学课件/复习大纲.md'
        self.publish()
        write(f,'读图和手绘')
        report=syn.prepare(self.root)
        self.assertIn('复习大纲.md',str(read(Path(report['sources']))['course']))
        self.path=Path(report['draft'])
        self.plan=read(self.path)
        self.assertEqual(self.plan['review_chapters'],['统计'])
        self.plan['review_chapters']=[]
        self.publish()
        self.assertTrue(syn.status(self.root)['current'])
        write(f,'只考判读')
        self.assertFalse(syn.status(self.root)['current'])
        self.assertIn(f.name,str(syn.status(self.root)['changes']['changed']))
        with self.assertRaisesRegex(ValueError,'来源已变化'):
            create(self.root)
        f.unlink()
        self.assertIn(f.name,str(syn.status(self.root)['changes']['removed']))

    def test_other_chapter_does_not_dismiss_an_earlier_correction(self):
        self.publish()
        path=self.root/LESSONS/'L.json'
        write(path,dict(read(path),content='更正，平均数不考。'))
        write(path.with_name('L2.json'),dict(id='L2',title='比例',chapter='比例',content='百分比'))
        self.path=Path(syn.prepare(self.root,chapter='比例')['draft'])
        self.plan=read(self.path)
        self.plan['chapters'][1].update(priority='先学',reason='作业',focus='换算',coverage='已整理')
        self.plan['topics'].append(dict(id='ratio',title='百分比',chapters=['比例'],sources=['L2'],
             cards=[dict(id='R',kind='资料',title='换算',content='先统一单位。')]))
        self.assertEqual(self.publish()['待复核章节'],['统计'])
        self.assertFalse(syn.status(self.root)['current'])
        with self.assertRaisesRegex(ValueError,'待复核章节'):
            create(self.root)
        nxt=read(Path(syn.prepare(self.root)['draft']))
        self.assertEqual(nxt['review_chapters'],['统计'])

    def test_unknown_question_vs_unknown_exam(self):
        self.cards[0].update(pending='题设缺少条件',answer='有疑问的答案')
        self.cards[1].update(pending='是否还考待确认',pending_scope='考试')
        self.assertEqual(self.publish()['exam']['各档']['S']['题数'],0)
        out=create(self.root,formats='zip,html')
        rows={c['id']:c for c in database(out)['cards']}
        self.assertEqual(rows['KS']['kind'],'待查问题')
        self.assertNotIn('answer',rows['KS'])
        self.assertEqual(rows['KA']['kind'],'练习')
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertNotIn('QKS',z.read('章节/01/会话接力.md').decode())
            self.assertNotIn('有疑问的答案',z.read('练习/题库.md').decode())
            self.assertIn('QKA',z.read('练习/题库.md').decode())

    def test_prerequisite_and_quick_answer(self):
        self.plan['exam_info']='只考判读，不考手绘。'
        self.cards.append(dict(id='P',title='准备',kind='资料',content='先看单位',detail='只用有效观测值作分母'))
        self.publish()
        out=create(self.root,depth='A',formats='md,html,zip')
        sab=next(out.glob('*.md')).read_text('utf8')
        self.assertIn(self.plan['exam_info'],sab)
        self.assertIn('参考答案',sab)
        self.assertIn(self.cards[0]['answer'],sab)
        self.assertNotIn('先看单位',sab)
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIn('只用有效观测值作分母',z.read('章节/01/教学资料.md').decode())

    def test_shared_question_has_one_home_and_an_exact_reference(self):
        self.plan['chapters'].append(dict(self.plan['chapters'][0],title='应用'))
        self.topic['chapters'].append('应用')
        self.cards[1]['chapters']=['应用','统计']
        self.publish()
        with zipfile.ZipFile(next(create(self.root).glob('*.zip'))) as z:
            a,b=(z.read('章节/0'+i+'/教学资料.md').decode() for i in '12')
            self.assertIn('跨章同题　QKS',b)
            self.assertIn('跨章同题　QKA',a)
            self.assertIn(self.cards[0]['question'],a)
            self.assertNotIn(self.cards[0]['question'],b)

    def test_rank_and_answer_change_separately(self):
        self.publish()
        x=next(v for v in database(create(self.root,formats='zip,html'))['cards'] if v['id']=='KS')
        self.assertIn(revision(dict(x,level='A+'),legacy=True),x['legacy_revisions'])
        self.assertEqual(revision(dict(x,basis='新通知',level='A+')),x['revision'])
        for field in ('goal','question','answer','points','images'):
            self.assertNotEqual(revision(dict(x,**{field:['变化']})),x['revision'])
