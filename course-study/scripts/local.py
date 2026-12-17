"""Optional local engines. No transcription engine is opened by the align-only route."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from course import read, write, digest
from media import clip

def narrow_arg(text):
    """qwen3-asr.cpp Windows v0.1.11 uses main(char**) and expects UTF-8."""
    if os.name!='nt': return text
    for ending in ('','。','，'):
        b=(text+ending).encode('utf8')
        try:
            converted=b.decode('mbcs')
            if converted.encode('mbcs')==b: return converted
        except UnicodeError:
            continue
    raise ValueError('系统代码页无法无损传参，请拆短、去标点，或用原生 UTF-8 版对齐程序')

def cpu_command(engine, mode, env):
    env.update(CUDA_VISIBLE_DEVICES='-1',HIP_VISIBLE_DEVICES='-1',
               GGML_VK_VISIBLE_DEVICES='-1',VK_DRIVER_FILES=os.devnull,VK_ICD_FILENAMES=os.devnull)
    if mode=='whisper':
        return ['-ng']
    if (re.search('vulkan|cuda|rocm|sycl|gpu',engine.parent.name,re.I)
            or any(re.search('vulkan|cuda|rocm|sycl|hip|opencl',f.name,re.I)
                   for f in engine.parent.glob('*.dll'))):
        raise ValueError('CPU 模式需要独立的 Qwen CPU 版，不能使用 GPU 后端目录')
    return []

def execute(d,index,conf,mode,text=None,device='cpu'):
    c=read(conf)
    w=clip(d,index)
    paths={'qwen':['qwen','model','aligner'],'whisper':['whisper','whisper_model'],'align':['qwen','aligner']}
    if device not in ('cpu','gpu'): raise ValueError(device)
    if device=='cpu' and mode!='whisper':
        if not c.get('qwen_cpu'):
            raise ValueError('请用 qwen_cpu 指定已核实的纯 CPU 版程序')
        c['qwen']=c['qwen_cpu']
    files={k:(conf.parent/c[k]).resolve(strict=True) for k in paths[mode]}
    if mode=='align' and not text: raise ValueError('缺少对齐文本')
    ref=text.read_text('utf-8-sig').strip() if mode=='align' else ''
    if mode=='align' and not 0<len(ref)<6000: raise ValueError('请提供短片对应原话')
    keys={k:[str(p),p.stat().st_size,p.stat().st_mtime_ns] for k,p in files.items()}
    key=hashlib.sha256(json.dumps([keys,w['sha'],ref,c.get('language'),mode,device,
                               c.get('whisper_language'),c.get('legacy_argv')]).encode()).hexdigest()[:16]
    out=d/(w['id']+'-'+mode+'-'+key+'.srt')
    if mode=='align':
        from media import parse, srt
        from timing import context, norm, save
        _,spoken,duration,signature=context(d,index)
        if norm(ref)!=norm(spoken): raise ValueError('待对齐文本与已核听稿不符')
        def validate(raw):
            obj=save(d,index,parse(raw),'GGUF',signature,device)
            if obj['state']!='ok':
                raise ValueError('请复核时间异常 '+obj['signature'])
            return srt(obj['data']['rows'],duration)
    if out.exists():
        if mode=='align':
            validate(out.read_text('utf-8-sig'))
        return out
    env=os.environ.copy()
    extra=cpu_command(files[paths[mode][0]],mode,env) if device=='cpu' else []
    if c.get('qwen_vulkan_disable_coopmat2',True): env['GGML_VK_DISABLE_COOPMAT2']='1'
    with tempfile.TemporaryDirectory(dir=d) as folder:
        work=Path(folder)
        shutil.copyfile(w['file'],work/'input.wav')
        cwd=files[paths[mode][1]].parent
        def rel(f):
            return os.path.relpath(f,cwd) if f.drive==cwd.drive else str(f)
        if not all(rel(f).isascii() for f in [work,*list(files.values())[1:]]):
            cwd=work
        def model(k):
            f=files[k]
            if rel(f).isascii(): return rel(f)
            name=k+f.suffix
            try:
                os.link(f,work/name)
                return name
            except OSError:
                if str(f).isascii(): return str(f)
                raise ValueError('请将模型放在同一卷或纯英文路径，避免复制大文件')
        if mode=='whisper':
            cmd=[files['whisper'],'-m',model('whisper_model'),'-f','input.wav','-of','result',
                 '-osrt','-l',c.get('whisper_language') or 'zh','-bs','8','-bo','8','-mc','0']
        else:
            cmd=[files['qwen'],'-f','input.wav','--output-srt','-o','result.srt']
            if mode=='align':
                arg=narrow_arg(ref) if c.get('legacy_argv',True) else ref
                cmd+=['-m',model('aligner'),'--align','--text',arg]
            else: cmd+=['-m',model('model'),'--aligner-model',model('aligner'),'--transcribe-align']
            if c.get('language'): cmd+=['-l',c['language']]
        for arg in ('-f','-o' if mode!='whisper' else '-of'):
            i=cmd.index(arg)+1
            cmd[i]=rel(work/cmd[i])
        p=subprocess.run(cmd+extra,cwd=cwd,env=env,capture_output=True,timeout=2700)
        res=work/'result.srt'
        if p.returncode or not res.exists() or not res.stat().st_size:
            raise RuntimeError((p.stdout+p.stderr).decode('utf8','replace')[-1000:] or '模型没有返回文本')
        raw=res.read_text('utf-8-sig')
        if mode=='align':
            raw=validate(raw)
        write(out,raw)
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('d',type=Path)
    p.add_argument('index',type=int)
    p.add_argument('conf',type=Path)
    p.add_argument('mode',choices=['qwen','whisper','align'])
    p.add_argument('--text',type=Path)
    p.add_argument('--device',choices=['cpu','gpu'],default='cpu')
    print(execute(**vars(p.parse_args())))
