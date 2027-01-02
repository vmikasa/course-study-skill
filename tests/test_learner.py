"""Personal study packages and later handoffs, using a fictional learner."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_exam import fixture
from course import read, write
from export import create, load_course
from test_flexibility import database
import synthesis


class Learner(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'课堂'
        self.folder=self.root/'00_课程档案'
        self.external=self.root.parent/'旧包/个人学习'
        synthesis.publish(self.root,fixture(self.root))
        self.state=load_course(self.root)[-1]
        self.state['handoffs']={'统计':'PRIVATE-先独立列式'}
        write(self.folder/'进度.json',self.state)
        write(self.folder/'我的学习档案.md','PRIVATE-目标 85 分')
        write(self.folder/'我的补充需求.md','PRIVATE-先出题再讲解')

    def contents(self,out):
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIsNone(z.testzip())
            return {f:z.read(f) for f in z.namelist()}

    def test_all_sizes_keep_the_agreement_without_copying_local_material(self):
        write(self.folder/'聊天记录.md','LOCAL-ONLY')
        write(self.folder/'配置.txt',r'X:\LOCAL-ONLY')
        for size in 'ABC':
            out=create(self.root,package=size,formats='zip,html')
            files=self.contents(out)
            self.assertIn('个人版',next(out.glob('*.zip')).name)
            for name in ('我的学习档案.md','我的补充需求.md','进度.json'):
                path='个人学习/'+name
                self.assertIn(path,files['START_HERE.md'].decode())
                self.assertIn(b'PRIVATE-',files[path])
            self.assertNotIn(b'LOCAL-ONLY',b''.join(files.values()))
            self.assertNotIn('目标 85',next(out.glob('*.html')).read_text('utf8'))

    def test_new_agreement_alone_generates_new_package(self):
        old=create(self.root,formats='zip,html')
        write(self.folder/'我的补充需求.md','只问选择依据')
        new=create(self.root,formats='zip,html')
        self.assertNotEqual(old,new)
        self.assertTrue(synthesis.status(self.root)['current'])
        self.assertEqual(new,create(self.root,formats='zip,html'))
        self.assertIn('先出题',self.contents(old)['个人学习/我的补充需求.md'].decode())
        self.assertEqual(self.contents(new)['个人学习/我的补充需求.md'].decode(),'只问选择依据')
        self.assertEqual(database(old)['cards'],database(new)['cards'])

    def test_selected_directory_is_authoritative(self):
        write(self.external/'我的学习档案.md','新学习者')
        out=create(self.root,learner_dir=self.external,formats='zip,html')
        self.assertNotIn(b'PRIVATE-',b''.join(self.contents(out).values()))
        self.assertNotIn('handoffs',database(out)['progress'])
        new=dict(self.state,handoffs={'统计':'继续下一题'})
        write(self.external/'进度.json',new)
        files=self.contents(create(self.root,learner_dir=self.external))
        self.assertEqual(json.loads(files['个人学习/进度.json']),new)
        self.assertEqual(read(self.folder/'进度.json'),self.state)
        write(self.external/'进度.json',dict(new,course='wrong'))
        with self.assertRaises(ValueError):
            create(self.root,learner_dir=self.external)
        with self.assertRaises(ValueError):
            create(self.root,learner_dir=self.external,progress=self.folder/'进度.json')

    def test_share_and_conflicting_parameters(self):
        shared=create(self.root,no_progress=True,formats='zip,html')
        files=self.contents(shared)
        self.assertIn('分享版',next(shared.glob('*.zip')).name)
        self.assertFalse(any(n.startswith('个人学习/') for n in files))
        self.assertTrue(database(shared)['shared'])
        self.assertNotIn(b'PRIVATE-',b''.join(files.values()))
        self.assertNotIn(b'PRIVATE-',next(shared.glob('*.html')).read_bytes())
        for arg in ('learner_dir','prompt','progress'):
            with self.assertRaisesRegex(ValueError,'分享版'):
                create(self.root,no_progress=True,**{arg:self.folder})
        self.assertEqual(read(self.folder/'进度.json'),self.state)

    def test_local_paths_require_portable_copy(self):
        for value in (r'C:\Users\student\课件.pdf','D:/notes/习题.png',r'\\server\share\file','file:///D:/book.pdf'):
            write(self.folder/'我的学习档案.md','先看 '+value)
            with self.assertRaisesRegex(ValueError,'本机路径'):
                create(self.root)
        write(self.folder/'我的学习档案.md','[原页](../课件/例题.pdf) 第 2 页')
        with self.assertRaisesRegex(ValueError,'例题.pdf 缺文件'):
            create(self.root)
        write(self.root/'02_课件与教材/带学课件/例题.pdf',b'sample deck')
        draft=Path(synthesis.prepare(self.root)['draft'])
        write(draft,dict(read(draft),review_chapters=[]))
        synthesis.publish(self.root,draft)
        self.state['handoffs']['统计']=r'先讲 \frac{x}{2}，再看 \sqrt{3}'
        write(self.folder/'进度.json',self.state)
        create(self.root)
        self.state['handoffs']['统计']=r'参考 C:\notes\重点.md'
        write(self.folder/'进度.json',self.state)
        with self.assertRaisesRegex(ValueError,'进度.json'):
            create(self.root)
        create(self.root,no_progress=True)
