"""Behavioral regressions for resuming a learner's own work."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_exam import fixture
from course import write
import export
import package_check
import synthesis


class Handoff(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.root=self.home/'课程'
        synthesis.publish(self.root,fixture(self.root))
        self.old=self.home/'交付副本/个人学习'
        self.state=export.load_course(self.root)[-1]

    def package(self, **kwargs):
        out=export.create(self.root,**kwargs)
        return next(out.glob('*.zip'))

    def test_keeps_personal_structure_and_rechecks_assets(self):
        write(self.old/'错题 1.md','[未交的小测](小测/练习.md)')
        write(self.old/'小测/练习.md','![题图](../图/原%20图(2).png)')
        write(self.old/'小测/答案.txt','交卷后核对')
        write(self.old/'图/原 图(2).png',b'figure')
        write(self.old/'观察.json',{'review':'只验证过第一步'})
        write(self.old/'进度.json',dict(self.state,handoff='[从这里继续](错题%201.md)'))
        first=self.package(learner_dir=self.old)
        with zipfile.ZipFile(first) as z:
            self.assertIn('错题 1.md',z.read('START_HERE.md').decode())
            for f in self.old.rglob('*'):
                if f.is_file() and f.name!='进度.json':
                    self.assertEqual(z.read(f.relative_to(self.old.parent).as_posix()),f.read_bytes())
        write(self.old/'图/原 图(2).png',b'new figure')
        self.assertNotEqual(first,self.package(learner_dir=self.old))
        self.assertEqual((self.old/'小测/答案.txt').read_text('utf8'),'交卷后核对')

    def test_missing_target_does_not_publish_partial_bundle(self):
        write(self.old/'错题.md','[题目](未带.md)'+'\n'+'![题图](图.png)')
        write(self.old/'进度.json',dict(self.state,handoff='[下一题](试卷.md)',
                                       items={'KS':{'note':'[待验](旧笔记.md)'}}))
        with self.assertRaisesRegex(ValueError,'缺文件') as ctx:
            self.package(learner_dir=self.old)
        for target in ('未带.md','图.png','试卷.md','旧笔记.md'):
            self.assertIn(target,str(ctx.exception))
        self.assertFalse(list(self.root.rglob('*.zip')))
        self.assertFalse(list(self.root.rglob('*.html')))

    def test_same_course_is_not_proof_of_same_student(self):
        write(self.root/'00_课程档案/我的学习档案.md','甲')
        external=self.old/'进度.json'
        write(external,dict(self.state,handoff='另一目录'))
        with self.assertRaisesRegex(ValueError,'同一学习者'):
            self.package(progress=external)
        with zipfile.ZipFile(self.package(learner_dir=self.old)) as z:
            self.assertNotIn('个人学习/我的学习档案.md',z.namelist())
        with zipfile.ZipFile(self.package(progress=external,same_learner=True)) as z:
            self.assertEqual(z.read('个人学习/我的学习档案.md').decode(),'甲')
        write(external,dict(self.state,course='other'))
        with self.assertRaisesRegex(ValueError,'不匹配'):
            self.package(progress=external,same_learner=True)

    def test_legacy_instructions_do_not_replace_the_new_entrypoint(self):
        write(self.old/'AGENTS.md','旧入口')
        write(self.old/'观察.md','学生自述')
        write(self.old/'自测/AGENTS.override.md','旧入口')
        with self.assertWarnsRegex(UserWarning,'提取'):
            package=self.package(learner_dir=self.old)
        with zipfile.ZipFile(package) as z:
            self.assertNotIn('个人学习/AGENTS.md',z.namelist())
            self.assertNotIn('个人学习/自测/AGENTS.override.md',z.namelist())
            self.assertIn('START_HERE.md',z.read('AGENTS.md').decode())
        with zipfile.ZipFile(self.package(no_progress=True)) as z:
            self.assertFalse(any(k.startswith('个人学习/') for k in z.namelist()))

    def test_check_links_offline(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:
            z.writestr('课件/题 图.png',b'image')
            z.writestr('笔记/课堂.md','\n'.join([
                '[文字](../课件/题%20图.png#示例)','![示例](<../课件/题 图.png>)',
                '[原件][图]','[图]: ../课件/题%20图.png','[网站](https://example.org)',
                '[位置](#heading)','`[代码](忽略.md)`','~~~','[代码](样例.md)','~~~'
            ]))
        with zipfile.ZipFile(f) as z:
            package_check.check(z)
        with zipfile.ZipFile(f,'a') as z:
            z.writestr('课堂原话/L01.md','<img src="../错图.png">\n[另一个链接](../../文件.md)')
        with zipfile.ZipFile(f) as z,self.assertRaises(ValueError) as ctx:
            package_check.check(z)
        self.assertIn('错图',str(ctx.exception))
        self.assertIn('文件.md',str(ctx.exception))

    def test_explicit_pdf_page(self):
        write(self.old/'讲义.pdf',b'mock')
        with patch.object(package_check,'page_count',return_value=2):
            write(self.old/'导读.md','[原页](讲义.pdf#page=2)')
            self.package(learner_dir=self.old)
            write(self.old/'导读.md','[原页](讲义.pdf#page=3)')
            with self.assertRaisesRegex(ValueError,'共 2 页'):
                self.package(learner_dir=self.old)
