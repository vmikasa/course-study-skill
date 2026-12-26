"""Single-window audio receipt. No plaintext code in metadata or command output."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time
import zlib
import wave
from course import write, read, digest


def canonical(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


@contextlib.contextmanager
def lock(path):
    """OS releases the lock on process failure. One writer per window."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def digits(directory):
    """Use a local Windows English voice. No downloads or external TTS."""
    directory.mkdir(parents=True, exist_ok=True)
    with lock(directory/'.synthesis.lock'):
        if all((directory/f'{n}.wav').exists() for n in range(10)):
            return
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            script = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$en = $s.GetInstalledVoices() | Where-Object {$_.Enabled -and $_.VoiceInfo.Culture.Name -like 'en-*'} | Select-Object -First 1
if (-not $en) {throw 'No local English speech voice. Supply --digits.'}
$s.SelectVoice($en.VoiceInfo.Name)
$s.Rate=1
foreach($i in 0..9) {
    $s.SetOutputToWaveFile((Join-Path (Get-Location) "$i.wav"))
    $s.Speak([string]$i)
    $s.SetOutputToNull()
}
$s.Dispose()
"""
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            "$ErrorActionPreference='Stop'\n"+script], cwd=tmp, check=True)
            for i in range(10):
                name = f'{i}.wav'
                subprocess.run(['ffmpeg','-nostdin','-v','error','-i',name,
                                '-af','silenceremove=start_periods=1:start_threshold=-55dB,areverse,'
                                'silenceremove=start_periods=1:start_threshold=-55dB,areverse',
                                '-ar','16000','-ac','1','-c:a','pcm_s16le','pcm'+name],
                               cwd=tmp, check=True)
                write(directory/name, (Path(tmp)/('pcm'+name)).read_bytes())


def pcm(path):
    with wave.open(str(path), 'rb') as f:
        if f.getparams()[:3] != (1,2,16000):
            raise ValueError('需要 16 kHz 单声道 PCM16')
        data = f.readframes(f.getnframes())
        if not data or len(data) != f.getnframes()*2:
            raise ValueError('WAV 为空或已截断')
        return data


def challenge(src, directory):
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setparams((1,2,16000,0,'NONE',''))
        out.writeframes(pcm(src))
        out.writeframes(bytes(32000))
        for n in code:
            audio = pcm(directory/(n+'.wav'))
            if not any(audio):
                raise ValueError('校验音为空')
            out.writeframes(audio)
            out.writeframes(bytes(6400))
    return code, buf.getvalue()


def files(d, w):
    return tuple(d/(w['id']+suffix) for suffix in
                 ('.receipt.json','.heard.json','.listen.wav','.lock'))


def archive(d, w, path):
    if path.is_file():
        write(d/'history'/w['id']/(digest(path)+path.suffix), path.read_bytes())


def issue(d, number, directory=None, redo=False, group=None):
    from media import clip
    from groups import allowed
    allowed(d,number,group)
    p = read(d/'plan.json')
    if not 0 <= number < len(p['windows']): raise ValueError('无效片段编号')
    if directory is None:
        directory = d.parent.parent/'digits'
        digits(directory)
    w = p['windows'][number]
    receipt, heard, play, mutex = files(d,w)
    with lock(mutex):
        meta = clip(d,number)
        if heard.exists() and not redo:
            raise ValueError('已有登记。确实要撤回并重听才用 --redo')
        code, audio = challenge(meta['file'],directory)
        attempt = secrets.token_hex(16)
        r = dict(plan=canonical(p),window=w['id'],sha=meta['sha'],attempt=attempt,
                 issued=time.time_ns(),state='issued',size=len(audio),
                 audio=hashlib.sha256(audio).hexdigest(),
                 check=canonical([attempt,code]))
        for old in (receipt,heard):
            archive(d,w,old)
        write(receipt,r)
        heard.unlink(missing_ok=True)
        write(play,audio)
        return dict(file=str(play.resolve()),bytes=len(audio),attempt=attempt,
                    sha=r['sha'],audio=r['audio'],crc=zlib.crc32(audio),core=w['core'])


def validate(info):
    def nonempty(name):
        x = info.get(name)
        return isinstance(x,str) and bool(x.strip())
    if info.get('heard') is not True or not nonempty('model'):
        raise ValueError('缺实际听音确认或模型')
    if info.get('kind') not in ('正课','课间','课前后','答疑','拓展','混合','静音','待定'):
        raise ValueError('缺少片段类型')
    if not isinstance(info.get('text',''),str) or not (nonempty('text') or nonempty('silence_reason')):
        raise ValueError('缺逐字文本或无语音理由')
    if not isinstance(info.get('cues',[]),list):
        raise ValueError('线索可省略，提供时须为列表')


def record(d,number,info):
    p = read(d/'plan.json')
    if not 0 <= number < len(p['windows']):
        raise ValueError('无效片段编号')
    w = p['windows'][number]
    receipt, heard, play, mutex = files(d,w)
    with lock(mutex):
        if not receipt.exists():
            raise ValueError('缺少试听回执，请先 present')
        r = read(receipt)
        if (r['state'] != 'issued' or r['plan'] != canonical(p) or r['window'] != w['id']
            or r['sha'] != info.get('sha') or r['attempt'] != info.get('attempt')):
            raise ValueError('计划、片段或尝试不匹配，不能复用已提交或已作废的回执')
        code = info.get('audio_code')
        if (not isinstance(code,str) or not re.fullmatch('[0-9]{6}',code)
                or canonical([r['attempt'],code]) != r['check']
                or not play.is_file() or digest(play) != r['audio']
                or digest(d/(w['id']+'.wav')) != r['sha']):
            write(receipt,dict(r,state='failed'))
            raise ValueError('收音校验失败，保留缺口并重新 present')
        # Persist successful tail verification separately from transcription.
        r.setdefault('received',time.time_ns())
        write(receipt,r)
        validate(info)
        if code in re.sub(r'\D','',info.get('text','')):
            raise ValueError('正文疑似含校验码，请去除尾部工具音后重交')
        result = {k:info[k] for k in ('sha','model','kind','heard','text','cues','notes','uncertain',
                  'silence_reason','attempt') if k in info}
        result.setdefault('text','')
        result.setdefault('cues',[])
        result.update(recorded=time.time_ns(),delivery=r['audio'])
        write(heard,result)
        write(receipt,dict(r,state='recorded',body=canonical(result)))
        play.unlink(missing_ok=True)


def verify(d,p,w,plan_hash=None):
    receipt, heard, _, _ = files(d,w)
    if not receipt.is_file():
        if heard.is_file(): return 'legacy'
        return 'generated' if (d/(w['id']+'.wav')).exists() else 'pending'
    try:
        r = read(receipt)
        if r['state'] in ('issued','failed'):
            return 'received' if r['state']=='issued' and r.get('received') else r['state']
        obj = read(heard)
        validate(obj)
        if (r['state']=='recorded' and r['window']==w['id'] and r.get('received')
                and r['plan']==(plan_hash or canonical(p)) and r['body']==canonical(obj)
                and r['attempt']==obj['attempt'] and obj['delivery']==r['audio']
                and r['sha']==obj['sha']==digest(d/(w['id']+'.wav'))):
            return 'recorded'
    except (KeyError,AttributeError,ValueError,TypeError,OSError):
        pass
    return 'invalid'


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description='生成离线校验音')
    parser.add_argument('directory', type=Path)
    digits(parser.parse_args().directory)
