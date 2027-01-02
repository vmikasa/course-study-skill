"""A tutor can work from the source even if nobody made a worksheet."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from sample import png
from course import LESSONS, init, read, write
from export import create
import synthesis


class Tutor(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        init(self.root,'示例')
        write(self.root/LESSONS/'L.json',dict(id='L',title='第一课',chapter='读图',exam_text='先看坐标。'))
        draft=Path(synthesis.prepare(self.root)['draft'])
        plan=read(draft)
        plan['chapters'][0].update(priority='重点',reason='复习课示范',focus='解释坐标')
        plan.update(overview='制作方推测',teaching='可选路线',topics=[
            dict(id='T',title='读图',sources=['L'],chapters=['读图'],level='A+',summary='解释刻度，见 L 开头。')])
        write(draft,plan)
        synthesis.publish(self.root,draft)
        self.folder=self.root/'02_课件与教材/随包原件'

    def test_sources_before_analysis_without_question_bank(self):
        write(self.folder/'两次/整图.png',png())
        write(self.folder/'索引.md','[原件](两次/整图.png)')
        write(self.folder.parent/'不相干.txt','外部')
        out=create(self.root)
        self.assertFalse(list(out.glob('*.html')))
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertFalse(any(n.startswith(('练习/','复习/')) or n.endswith('会话接力.md') for n in z.namelist()))
            self.assertEqual(z.read('原件/两次/整图.png'),png())
            self.assertFalse(any(n.endswith('不相干.txt') for n in z.namelist()))
            index=z.read('课程资料.md').decode()
            for term in ('索引.md','整图.png','L.md'): self.assertIn(term,index)
            for term in ('可选路线','制作方推测','A+'): self.assertNotIn(term,index)
            self.assertIn('先看坐标',z.read('课堂原话/L.md').decode())
            self.assertIn('可选路线',z.read('本课带学建议.md').decode())
            self.assertIn('制作方推测',z.read('课程总览.md').decode())
            self.assertIn('A+',z.read('章节/01/教学资料.md').decode())
            self.assertEqual(json.loads(z.read('知识点索引.json'))[0]['kind'],'资料')

    def test_separate_versions_and_scopes(self):
        old=create(self.root)
        write(self.folder/'甲/原题.txt','第一场')
        write(self.folder/'乙/原题.txt','第二场')
        fresh=create(self.root)
        self.assertNotEqual(old,fresh)
        for size in 'BC':
            with zipfile.ZipFile(next(create(self.root,package=size,no_progress=True).glob('*.zip'))) as z:
                self.assertEqual(z.read('原件/甲/原题.txt').decode(),'第一场')
                self.assertEqual(z.read('原件/乙/原题.txt').decode(),'第二场')
        with zipfile.ZipFile(next(create(self.root,package='A').glob('*.zip'))) as z:
            self.assertFalse(any(n.startswith('原件/') for n in z.namelist()))
        (self.folder/'甲/原题.txt').write_text('原题补录',encoding='utf8')
        self.assertNotEqual(fresh,create(self.root))

    def test_check_the_delivered_originals(self):
        f=self.folder/'说明.md'
        write(f,'[查看原页](漏页.png)')
        with self.assertRaisesRegex(ValueError,'漏页'): create(self.root)
        f.write_text('D:/私人/原件.png',encoding='utf8')
        with self.assertRaises(ValueError): create(self.root)
        f.write_text('已修正',encoding='utf8')
        write(self.folder/'AGENTS.md','未审核')
        with self.assertRaisesRegex(ValueError,'随包原件'): create(self.root)
