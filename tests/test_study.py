import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave
import zipfile
from pathlib import Path
from urllib.parse import quote
from sample import sample
from delivery import issue
from course import read,write,init,archive,PROFILE,LESSONS,digest
from export import create,load_course
from media import prepare,record,clip,status,window,publish,srt,parse,flag,map_ms
from local import cpu_command
from gemini import decode,listen

class Workspace(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)/'课程'

    def test_privacy_and_path(self):
        out=sample(self.root)
        self.assertTrue(next(out.glob('*.html')).is_file())
        cfg=read(self.root/PROFILE)
        cfg['profile']['x']='PRIVATE-CANARY'
        write(self.root/PROFILE,cfg)
        write(self.root/'01_原始录像/secret.wav',b'PRIVATE-CANARY')
        again=create(self.root)
        with zipfile.ZipFile(next(again.glob('*.zip'))) as z:
            self.assertIn('START_HERE.md',z.namelist())
            for name in z.namelist():
                self.assertNotIn(b'PRIVATE-CANARY',z.read(name))
                self.assertNotIn('..',name)
                self.assertFalse(name.endswith('.wav'))
            self.assertIn('白鹭 17',z.read('章节/01/教学资料.md').decode())
            self.assertTrue(any(k.startswith('图片/') for k in z.namelist()))
        with self.assertRaises(ValueError): create(self.root,package='C',extras=['../outside.pdf'])

    def test_courseware_delivery(self):
        sample(self.root)
        folder=self.root/'02_课件与教材/带学课件'
        deck=folder/'第二讲 (补充) #1.PDF'
        index=deck.with_suffix('.检索.md')
        write(deck,b'slide-deck')
        write(index,'## 第 2 页\n蓝框中的观测值')
        write(folder/'动画.pptx',b'steps')
        for p in [folder.parent/'教材.pdf',folder/'~$动画.pptx',folder/'私记.md',
                  folder/'原片.mp4',folder/'草稿/旧版.pdf',folder/'.旧版.pdf']:
            write(p,b'PRIVATE-CANARY')
        out=create(self.root,formats='zip,html')
        self.assertEqual(out,create(self.root,formats='zip,html'))
        self.assertNotIn('蓝框中的观测值',next(out.glob('*.html')).read_text('utf8'))
        for path in [out,create(self.root,package='C',extras=[deck])]:
            with zipfile.ZipFile(next(path.glob('*.zip'))) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.read('课件/'+deck.name),deck.read_bytes())
                self.assertEqual(z.read('课件/'+index.name),index.read_bytes())
                self.assertEqual(z.read('课件/动画.pptx'),b'steps')
                self.assertIn(quote('课件/'+deck.name),z.read('课程总览.md').decode())
                self.assertNotIn('附录/'+deck.name,z.namelist())
                for name in z.namelist(): self.assertNotIn(b'PRIVATE-CANARY',z.read(name))
        for path in [create(self.root,package='A'),create(self.root,no_courseware=True)]:
            with zipfile.ZipFile(next(path.glob('*.zip'))) as z:
                self.assertFalse(any(n.startswith('课件/') for n in z.namelist()))
                self.assertTrue(any(n.startswith('图片/') for n in z.namelist()))
        write(deck,b'revised')
        revised=create(self.root)
        self.assertNotEqual(out,revised)
        write(index,'订正')
        self.assertNotEqual(revised,create(self.root))

    def test_courseware_gaps(self):
        sample(self.root)
        src=self.root.parent/'外部资料.pdf'
        write(src,b'NOT-FOR-EXPORT')
        archive(self.root,src,'reference')
        with self.assertWarnsRegex(UserWarning,'带学课件目录为空'):
            out=create(self.root)
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertFalse(any(n.startswith('课件/') for n in z.namelist()))
        write(self.root/'02_课件与教材/带学课件/未完成.检索.md','文字')
        with self.assertRaisesRegex(ValueError,'检索稿缺少同名课件'): create(self.root)

    def test_readable_slide_text(self):
        sample(self.root)
        src=self.root/LESSONS/'02.json'
        record=read(src)
        text='读图摘记　第四根柱最高，单位未标明。'
        record['cards'][0]['images'][0]['text']=text
        write(src,record)
        out=create(self.root,formats='zip,html')
        self.assertIn(text,next(out.glob('*.html')).read_text('utf8'))
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIn(text,z.read('章节/02/教学资料.md').decode('utf8'))
            self.assertTrue(any(n.startswith('图片/') for n in z.namelist()))

    def test_revised_question(self):
        out=sample(self.root)
        c,_,cards,_,p=load_course(self.root)
        p['items']['K1']=dict(state='掌握',revision=cards['K1']['revision'],note='保留')
        write(self.root/'00_课程档案/进度.json',p)
        f=self.root/LESSONS/'01.json'
        doc=read(f)
        doc['cards'][0]['answer']='修订答案 </script><script>alert(1)</script>'
        write(f,doc)
        revised=create(self.root,personal=True,formats='zip,html')
        self.assertNotEqual(out,revised)
        self.assertNotEqual(cards['K1']['revision'],load_course(self.root)[2]['K1']['revision'])
        html=next(revised.glob('*.html')).read_text('utf8')
        self.assertIn('保留',html)
        self.assertNotIn('<script>alert',html)
        p['course']='other'
        write(self.root/'00_课程档案/进度.json',p)
        with self.assertRaises(ValueError): create(self.root)

    def test_unresolved(self):
        sample(self.root)
        f=self.root/LESSONS/'02.json'
        doc=read(f)
        doc['cards'][-1]['level']='D'
        write(f,doc)
        with self.assertRaises(ValueError): create(self.root)
        del doc['cards'][-1]['pending']
        write(f,doc)
        with self.assertRaises(ValueError): create(self.root)

    def test_archive(self):
        init(self.root,'A')
        f=self.root.parent/'notes.md'
        write(f,'v1')
        archive(self.root,f,'reference')
        self.assertTrue(f.exists())
        archive(self.root,f,'copy')
        write(f,'v2')
        archive(self.root,f,'copy')
        self.assertEqual(len(list(self.root.glob('03_*/*.md'))),2)

    def test_time(self):
        rows=[[0,300,'不会考'],[301,500,'可能不考']]
        self.assertEqual(parse(srt(rows,500)),rows)
        for item in ([300,300,'a'],[299,400,'a'],[400,600,'a'],[320,490,' ']):
            with self.assertRaises(ValueError): srt([rows[0],item],500)
        self.assertEqual(list(flag(rows,10500)),[[500,10500,'尾部待查','']])
        self.assertEqual(map_ms(50,[[0,0],[100,120]]),60)
        with self.assertRaises(ValueError): map_ms(150,[[0,0],[100,120]])

    def test_cpu_only(self):
        env={}
        self.assertEqual(cpu_command(Path('whisper-cli.exe'),'whisper',env),['-ng'])
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'-1')
        with self.assertRaises(ValueError): cpu_command(Path('qwen-vulkan/qwen.exe'),'qwen',{})
        self.assertEqual(cpu_command(self.root/'cpu/qwen.exe','align',{}),[])

    def test_gemini(self):
        with self.assertRaises(ValueError): listen(None,None,None,None)
        outer={'status':'SUCCESS','response':json.dumps(dict(audio_code='011234',text='甲',cues=[]))}
        self.assertEqual(decode(json.dumps(outer),'011234')['text'],'甲')
        with self.assertRaises(ValueError): decode(json.dumps(outer),'011235')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_recover_clip_and_release(self):
        init(self.root,'测试')
        src=self.root/'测试.wav'
        with wave.open(str(src),'wb') as w:
            w.setparams((1,2,16000,0,'NONE',''))
            w.writeframes(bytes(64000))
        d=prepare(self.root,'L1',src,1000,100,adaptive=False)
        info=dict(heard=True,model='fixture',kind='课间',text='模拟')
        with self.assertRaises(ValueError): record(d,0,info)
        with self.assertRaises(ValueError): record(d,0,dict(info,sha=clip(d,0)['sha']))
        def submit(i):
            with patch('delivery.challenge',return_value=('012345',b'fixture')):
                ticket=issue(d,i,self.root)
            record(d,i,dict(info,sha=ticket['sha'],attempt=ticket['attempt'],audio_code='012345'))
        submit(0)
        self.assertEqual(prepare(self.root,'L1',src,1000,100,adaptive=False),d)
        self.assertEqual(status(d)['pending'],[[1,1000,2000]])
        review=dict(source='模拟',review_notes='模拟测试',sync_checked=True,gaps_checked=True,
                    timing='测试',rows=[[10,870,'模拟']])
        with self.assertRaises(ValueError): publish(d,review)
        submit(1)
        with self.assertRaisesRegex(ValueError,'接缝'): publish(d,review)
        review['seams']={'0-1':'两窗重叠部分同为模拟，只保留一次'}
        dest=publish(d,review)
        self.assertEqual(parse(dest.read_text('utf8')),review['rows'])
        review['rows'][0][2]='修订'
        with self.assertRaises(ValueError): publish(d,review)
        review['supersedes']=digest(dest)
        publish(d,review)
        self.assertIn('修订',dest.read_text('utf8'))
        picture=self.root/'PPT.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=320x180:d=3',
                        '-c:v','libx264',str(picture)],check=True)
        from course import probe
        v=probe(window(d,0,1950,picture,[[0,0],[1000,1200],[2000,2100]]))
        self.assertEqual((v['video'],v['audio']),(1,1))
        write(d/'w0000000000.wav',b'corruption')
        self.assertEqual(status(d)['heard_ms'],1000)
        write(src,b'changed')
        with self.assertRaises(ValueError): publish(d,review)
