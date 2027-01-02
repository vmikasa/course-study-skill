"""Generate synthetic browser cases in a new private working folder."""
from pathlib import Path
import sys

from sample import sample
from course import LESSONS, PROFILE, init, read, write
from export import create


def build(base):
    base.mkdir(parents=True,exist_ok=False)
    (base/'shots').mkdir()
    root=base/'fixture'
    original=sample(root)
    f=root/LESSONS/'01.json'
    doc=read(f)
    doc['cards'][1].update(pending='题型未确认',exam='课堂举例')
    doc['cards'].append(dict(id='Hint',title='未完成的练习',question='图上第三处叫什么？',
                             pending='资料不全，缺原图',level='A'))
    write(f,doc)
    partial=create(root,formats='zip,md,html')
    notices=base/'notice'
    init(notices,'考试通知')
    cfg=read(notices/PROFILE)
    cfg['notices']=['考试可带直尺']
    write(notices/PROFILE,cfg)
    return original,base/'shots',partial,create(notices,formats='zip,html')


if __name__=='__main__':
    for item in build(Path(sys.argv[1])): print(item.resolve())
