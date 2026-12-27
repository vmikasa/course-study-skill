"""Check common local references in a finished study ZIP, without extracting it."""
import argparse
import json
import posixpath
import re
import shutil
import subprocess
import warnings
import zipfile
from urllib.parse import unquote


# Inline Markdown links/images, reference definitions and HTML images.
LINK = re.compile(r'''\]\(\s*(<[^>]+>|(?:[^()\n]|\([^()\n]*\))+)\)|^ {0,3}\[[^\]\n]+\]:\s*(.+)$|<img\b[^>]*?\bsrc=["']([^"']+)["']''', re.I | re.M)


# Keep newlines so diagnostics still point to the original Markdown.
MATH = re.compile(r'(?<![\\$])\$\$.*?(?<!\\)\$\$|\\\[.*?\\\]|\\\(.*?\\\)|'
                  r'(?<![\\$])\$(?![\s$])[^$\n]+(?<![\\\s])\$(?![$\d])',re.S)
# Bare notes may juxtapose a fraction and a factor. Keep [A/B](1-notes) as a link.
PRODUCT = re.compile(r'(?<!!)\[\w+/\(\w+\)\]\(\d+\s*[-+−]\s*[a-zA-Zα-ωΑ-Ω]+\)')


def prose(text):
    fence = None
    for line in text.splitlines():
        mark = re.match(r'^\s*(`{3,}|~{3,})', line)
        if mark:
            if not fence:
                fence = mark[1]
            elif mark[1].startswith(fence):
                fence = None
        yield '' if fence or mark else re.sub(r'`+[^`]*`+', ' ', line)


def references(text):
    text = MATH.sub(lambda m: ' ' + '\n' * m[0].count('\n'), '\n'.join(prose(text)))
    for number, line in enumerate(text.splitlines(), 1):
        line = PRODUCT.sub(' ', line)
        for match in LINK.finditer(line):
            link = next(x for x in match.groups() if x).strip()
            link = re.sub(r'''\s+["'][^"']*["']$''', '', link).strip('<>')
            if link and not link.startswith('#') and not re.match(r'(?i)^(https?:|mailto:|data:)',link):
                yield number, link


def progress_text(value):
    if isinstance(value,str):
        yield value
    elif isinstance(value,(list,dict)):
        for item in value.values() if isinstance(value,dict) else value:
            yield from progress_text(item)


def check(z):
    if z.testzip():
        raise ValueError('ZIP 校验失败')
    names, errors, pages = set(z.namelist()), [], {}
    for name in sorted(names):
        if name.lower().endswith('.md'):
            text = z.read(name).decode('utf-8-sig')
        elif name == '个人学习/进度.json':
            text = '\n'.join(progress_text(json.loads(z.read(name))))
        else:
            continue
        for line, ref in references(text):
            path, _, fragment = ref.partition('#')
            path = unquote(path.split('?',1)[0]).replace('\\','/')
            dest = posixpath.normpath(posixpath.join(posixpath.dirname(name),path))
            where = f'{name} 第 {line} 行 → {ref}'
            if dest not in names:
                errors.append(where+' 缺文件')
                continue
            page = re.match(r'page=(\d+)\b',fragment,re.I)
            if page and dest.lower().endswith('.pdf'):
                if dest not in pages:
                    pages[dest] = page_count(z,dest)
                if pages[dest] is not None and not 1 <= int(page[1]) <= pages[dest]:
                    errors.append(where+f' 共 {pages[dest]} 页')
    if errors:
        raise ValueError('请修复学习包引用或说明缺口后改为文字定位\n'+'\n'.join(errors))


def page_count(z,name):
    tool = shutil.which('pdfinfo')
    if tool:
        try:
            out = subprocess.run([tool,'-'], input=z.read(name), capture_output=True, timeout=30)
            match = re.search(rb'^Pages:\s*(\d+)',out.stdout,re.M)
            if not out.returncode and match:
                return int(match[1])
        except (OSError,subprocess.TimeoutExpired):
            pass
    warnings.warn(f'{name} 未自动核到页数，请打开原件核对页码')


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('package')
    with zipfile.ZipFile(cli.parse_args().package) as archive:
        check(archive)
    print('ZIP 结构及已识别的本地链接通过。请核对实际题目、题图和页码。')
