"""Local course archive. All content decisions belong to the desktop agent."""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

PROFILE = '00_课程档案/course.json'
NOTES = '00_课程档案/用户的补充.md'
NOTES_HEADER = '# 用户的补充\n'
LESSONS = '05_备考证据与复核'
OUT = '07_综合复习资料'
GROUPS = {
    '01_原始录像': 'mp4 mov mkv webm flv ts avi m4v wav mp3 flac aac m4a ogg wma opus',
    '02_课件与教材': 'ppt pptx pdf jpg jpeg png webp bmp epub',
    '03_补充资料与考试通知': 'md txt doc docx xls xlsx csv html zip srt vtt ass tsv',
}
DEFAULT = dict(output_goal='A', source='audio', local='off', align='off', listen='B',
               primary='GPT-6.3 Astra', reviewer='Gemini', review='exam',
               visuals=True, interaction='live', budget=None, depth='B', package='B')
def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def write(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, (str, bytes)):
        data = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data if isinstance(data, bytes) else data.encode('utf-8'))
    try:
        os.replace(f.name, p)
    finally:
        Path(f.name).unlink(missing_ok=True)

def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def inside(base, name):
    p = (base / name).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ValueError(f'路径不在课程内 {name}')
    return p

def ident(value):
    if not isinstance(value,str) or not re.fullmatch(r'[\w-]{1,80}', value):
        raise ValueError(f'无效编号 {value!r}')
    return value

def notes_path(root):
    """New and existing courses use the same private, user-editable file."""
    path = inside(root, NOTES)
    if not path.exists():
        try:
            with path.open('x', encoding='utf-8') as stream:
                stream.write(NOTES_HEADER)
        except FileExistsError:
            pass
    return path

def notes(root, add=None, folder=None, chapter=None):
    cfg = read(root/PROFILE)
    path = notes_path(root)
    if folder is not None:
        # Register only a directory specified by the user. Never interpret paths in prose.
        folder = (root/folder).resolve()
        if root.resolve().is_relative_to(folder) or folder.is_file():
            raise ValueError('请指定单独的补充资料目录，可以是尚未创建的子目录')
        folders = cfg.setdefault('supplement_dirs', {})
        key = str(folder)
        folders[key] = list(dict.fromkeys(folders.get(key, []) + (chapter or [])))
        write(root/PROFILE, cfg)
    elif chapter:
        raise ValueError('--chapter 用于指定 --folder 对应的章节')
    if add and add.strip():
        with path.open('a', encoding='utf-8') as stream:
            stream.write('\n' + add.strip() + '\n')
    return path

def init(root, name, goal='A'):
    if goal not in ('A','B','C'):
        raise ValueError('交付目标须为 A、B 或 C')
    if (root/PROFILE).exists() or not name.strip():
        raise ValueError('课程已存在或缺少名称')
    inside(root,LESSONS).mkdir(parents=True,exist_ok=True)
    write(root/PROFILE,dict(id=uuid.uuid4().hex,name=name,settings=dict(DEFAULT,output_goal=goal),profile={},
                           inventory=[],sources=[],notices=[],outline='',limitations=[]))
    notes_path(root)
    return root/PROFILE

def probe(path):
    result = subprocess.run(['ffprobe','-v','error','-show_entries',
        'stream=codec_type,duration:format=duration','-of','json',str(path.resolve())],
        capture_output=True,check=True)
    info=json.loads(result.stdout)
    kinds=[x['codec_type'] for x in info['streams']]
    return dict(ms=round(float(info['format']['duration'])*1000),audio=kinds.count('audio'),video=kinds.count('video'))

def scan(source, skip=None):
    for item in sorted(source.rglob('*') if source.is_dir() else [source]):
        if item.name==Path(NOTES).name:
            continue
        if not item.is_file() or item.is_symlink() or (skip and item.resolve().is_relative_to(skip.resolve())):
            continue
        if any(part.startswith('.') for part in item.relative_to(source.parent if source.is_file() else source).parts):
            continue
        ext=item.suffix.lower()[1:]
        group=next((k for k,v in GROUPS.items() if ext in v.split()), None)
        if not group:
            continue
        row=dict(path=str(item.resolve()),group=group,bytes=item.stat().st_size)
        if group.startswith('01'):
            try:
                row.update(probe(item))
            except (OSError,ValueError,KeyError,subprocess.SubprocessError):
                row['warning']='未能核实媒体轨道'
        yield row

def archive(root, source, mode):
    p=root/PROFILE
    cfg=read(p)
    if root.resolve()==source.resolve():
        raise ValueError('请选择原始资料目录或单文件')
    for row in scan(source,root if root.resolve().is_relative_to(source.resolve()) else None):
        f=Path(row['path'])
        row['sha256']=digest(f)
        if any(prev['path']==str(f) and prev['sha256']==row['sha256'] and
               (prev['mode']==mode or mode=='reference') for prev in cfg['inventory']):
            continue
        if mode=='copy':
            dest=inside(root,Path(row['group'])/f.name)
            dest.parent.mkdir(exist_ok=True,parents=True)
            if dest.exists() and digest(dest)!=row['sha256']:
                dest=dest.with_name(f.stem+'_'+row['sha256'][:12]+f.suffix)
            if not dest.exists():
                with f.open('rb') as src, dest.open('xb') as dst:
                    shutil.copyfileobj(src,dst)
            if digest(dest)!=row['sha256']:
                raise ValueError(f'复制核验失败 {dest}')
            row['copy']=dest.relative_to(root.resolve()).as_posix()
        row['mode']=mode
        cfg['inventory'].append(row)
        write(p,cfg)
    return len(cfg['inventory'])

def doctor(path,workspace=None):
    base=(workspace or Path.cwd()).resolve()
    while not base.exists(): base=base.parent
    def disk(p):
        return dict(location=str(p),free_GiB=round(shutil.disk_usage(p).free/2**30,2))

    d=dict(system=platform.platform(),cpu=os.cpu_count(),disk_GiB=shutil.disk_usage(base).free//2**30,
           tools={k:shutil.which(k) for k in ('ffmpeg','ffprobe','qwen3-asr-cli','whisper-cli','agy')})
    d['disks']=dict(workspace=disk(base),temp=disk(Path(tempfile.gettempdir())),home=disk(Path.home()))
    if os.name=='nt':
        import ctypes
        stats=(ctypes.c_uint64*8)()
        stats[0]=64
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)):
            d['ram_GiB']=round(stats[1]/2**30,1)
    if shutil.which('nvidia-smi'):
        r=subprocess.run(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv'],capture_output=True,timeout=12)
        d['gpu']=r.stdout.decode(errors='replace').strip()
    if path:
        conf=read(path)
        d['available']={k:(path.parent/conf[k]).is_file() for k in
                        ('qwen_cpu','qwen','model','aligner','whisper','whisper_model','vad_model') if conf.get(k)}
        if conf.get('aligner_dir'):
            loc=(path.parent/conf['aligner_dir']).resolve()
            d['available']['aligner_dir']=(loc/'config.json').is_file() and any(loc.glob('*.safetensors'))
            if loc.exists(): d['disks']['aligner']=disk(loc)
        available=d['available']
        d['cpu_files']=dict(qwen=all(available.get(x,False) for x in ('qwen_cpu','model','aligner')),
            whisper=all(available.get(x,False) for x in ('whisper','whisper_model')),
            align_gguf=all(available.get(x,False) for x in ('qwen_cpu','aligner')),
            align_safetensors=available.get('aligner_dir',False))
    return d

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    s=cli.add_subparsers(dest='cmd',required=True)
    p=s.add_parser('init')
    p.add_argument('root',type=Path)
    p.add_argument('name')
    p.add_argument('--goal',choices=list('ABC'),default='A')
    p=s.add_parser('notes',help='查看或追加本地补充，登记补拍目录')
    p.add_argument('root',type=Path)
    p.add_argument('--add')
    p.add_argument('--folder',type=Path)
    p.add_argument('--chapter',action='append')
    p=s.add_parser('scan')
    p.add_argument('source',type=Path)
    p=s.add_parser('archive')
    p.add_argument('root',type=Path)
    p.add_argument('source',type=Path)
    p.add_argument('--mode',choices=['copy','reference'],required=True)
    check=s.add_parser('doctor')
    check.add_argument('--config',type=Path)
    check.add_argument('--workspace',type=Path)
    a=cli.parse_args()
    if a.cmd=='init': print(init(a.root,a.name,a.goal))
    if a.cmd=='notes':
        path=notes(a.root,a.add,a.folder,a.chapter)
        print(path)
        print(path.read_text('utf-8-sig'))
    if a.cmd=='archive': print(archive(a.root,a.source,a.mode))
    if a.cmd=='scan': print(json.dumps(list(scan(a.source)),ensure_ascii=False,indent=2))
    if a.cmd=='doctor': print(json.dumps(doctor(a.config,a.workspace),ensure_ascii=False,indent=2))
