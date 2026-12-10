"""Builds the lesson for the web: dist/ holds what a browser loads, and nothing else, made smaller.

    python3 tools/build.py            # makes dist/ (Vercel runs this on every deploy, see vercel.json)

- index.html, src/ (the code) and assets/ (pictures and voice) are copied; tools, docs and the local server are not
- the stylesheets become one file, src/styles/lesson.css, in the order index.html lists them (the cascade is unchanged)
- comments, indentation and blank lines come out of the JavaScript, the CSS and the page. Strings, template text and
  regular expressions are kept exactly as written, and every line break in the code is kept, so the code means the
  same thing (nothing is renamed or rewritten)
- then every file the page, the code and the stylesheets name is looked for in dist/: a missing one stops the build

Only the Python standard library: no packages to install.
"""
import gzip
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist'
PAGE = 'index.html'
CODE = ['src']                         # folders of JavaScript modules (and stylesheets), copied made smaller
COPY = ['assets']                      # folders (or files) copied as they are
BUNDLE = 'src/styles/lesson.css'       # the page's stylesheets, joined (None: each stays its own file)


# ------------------------------------------------------------------ JavaScript
# words after which a / starts a regular expression, not a division
REGEX_AFTER = {'return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void', 'throw', 'case', 'do', 'else',
               'yield', 'await'}


def is_word(c):
    return c.isalnum() or c in '_$' or ord(c) > 127


def min_js(s):
    """the code without its comments and indentation; strings, templates and regular expressions untouched"""
    out = []
    n = len(s)
    i = 0
    gap = ''          # the white space (or comment) since the last token: '', ' ' or '\n'
    last = ''         # the last token: a word, a punctuation mark, or 'x' for a value (string, number, regex)
    braces = []       # for each ${ open in a template: how many { are open inside it

    def put(tok, kind):
        nonlocal gap, last
        if out:
            prev = out[-1][-1]
            if gap == '\n':
                out.append('\n')
            elif gap == ' ' and (
                (is_word(prev) and is_word(tok[0]))
                or (prev in '+-' and tok[0] == prev)          # a + +b, a - -b
                or (prev == '/' and tok[0] in '/*')):
                out.append(' ')
        out.append(tok)
        gap = ''
        last = kind

    def template(j):
        """from just after a backtick to the end of the template's text (its closing backtick or a ${)"""
        while j < n:
            c = s[j]
            if c == '\\':
                j += 2
            elif c == '`':
                return j + 1, True
            elif c == '$' and j + 1 < n and s[j + 1] == '{':
                return j + 2, False
            else:
                j += 1
        raise SyntaxError('unclosed template')

    while i < n:
        c = s[i]
        if c in ' \t\r\n':
            j = i
            while j < n and s[j] in ' \t\r\n':
                j += 1
            ws = s[i:j]
            if '\n' in ws:
                gap = '\n'
            elif gap != '\n':
                gap = ' '
            i = j
        elif s.startswith('//', i):
            j = s.find('\n', i)
            i = n if j < 0 else j
            if gap != '\n':
                gap = ' '
        elif s.startswith('/*', i):
            j = s.find('*/', i + 2)
            if j < 0:
                raise SyntaxError('unclosed comment')
            gap = '\n' if '\n' in s[i:j] or gap == '\n' else ' '
            i = j + 2
        elif c in '\'"':
            j = i + 1
            while s[j] != c:
                if s[j] == '\n':
                    raise SyntaxError('line break in a string')
                j += 2 if s[j] == '\\' else 1
            put(s[i:j + 1], 'x')
            i = j + 1
        elif c == '`':
            j, closed = template(i + 1)
            put(s[i:j], 'x' if closed else '{')
            if not closed:
                braces.append(0)
            i = j
        elif c == '}' and braces and braces[-1] == 0:
            braces.pop()                                  # the end of a ${ ... }: back in the template's text
            j, closed = template(i + 1)
            put(s[i:j], 'x' if closed else '{')
            if not closed:
                braces.append(0)
            i = j
        elif c == '/' and (last == '' or (last not in ('x', ')', ']', '}') and not (is_word(last[0]) and last not in REGEX_AFTER))):
            j = i + 1
            cls = False
            while True:                                   # a regular expression: up to its closing / and its flags
                d = s[j]
                if d == '\\':
                    j += 2
                    continue
                if d == '\n':
                    raise SyntaxError('line break in a regular expression')
                if d == '[':
                    cls = True
                elif d == ']':
                    cls = False
                elif d == '/' and not cls:
                    break
                j += 1
            j += 1
            while j < n and is_word(s[j]):
                j += 1
            put(s[i:j], 'x')
            i = j
        elif is_word(c):
            j = i
            while j < n and is_word(s[j]):
                j += 1
            word = s[i:j]
            put(word, 'x' if word[0].isdigit() else word)
            i = j
        else:
            if braces:
                if c == '{':
                    braces[-1] += 1
                elif c == '}':
                    braces[-1] -= 1
            put(c, c)
            i += 1
    if braces:
        raise SyntaxError('unclosed template expression')
    return ''.join(out).strip() + '\n'


# ------------------------------------------------------------------ CSS
def min_css(s):
    """the stylesheet without comments and needless spaces; strings and url()s untouched"""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if s.startswith('/*', i):
            j = s.find('*/', i + 2)
            i = n if j < 0 else j + 2
            out.append(' ')
        elif c in '\'"':
            j = i + 1
            while s[j] != c:
                j += 2 if s[j] == '\\' else 1
            out.append(s[i:j + 1])
            i = j + 1
        elif s.startswith('url(', i) and s[i + 4:i + 5] not in ('"', "'"):
            j = s.index(')', i)
            out.append(s[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    css = ''.join(out)
    # outside strings, white space becomes one space, and goes round { } ; and after ,
    parts = re.split(r'("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|url\([^)]*\))', css)
    for k in range(0, len(parts), 2):
        p = re.sub(r'\s+', ' ', parts[k])
        p = re.sub(r'\s*([{};])\s*', r'\1', p)
        p = re.sub(r',\s+', ',', p)
        p = p.replace(';}', '}')
        parts[k] = p
    return ''.join(parts).strip() + '\n'


# ------------------------------------------------------------------ the page
def min_html(html):
    """the page without comments and indentation; its inline scripts made smaller as the modules are"""
    html = re.sub(r'<script>(.*?)</script>', lambda m: '<script>' + min_js(m.group(1)).strip() + '</script>', html, flags=re.S)
    html = re.sub(r'<!--(?!\[).*?-->', '', html, flags=re.S)
    return '\n'.join(line.strip() for line in html.splitlines() if line.strip()) + '\n'


# ------------------------------------------------------------------ build
def size(p):
    b = p.read_bytes()
    return len(b), len(gzip.compress(b, 9))


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    before = after = (0, 0)
    add = lambda a, b: (a[0] + b[0], a[1] + b[1])

    page = (ROOT / PAGE).read_text()
    sheets = re.findall(r'<link rel="stylesheet" href="((?!https?:)[^"]+\.css)"\s*/?>', page)
    for folder in CODE:
        for f in sorted((ROOT / folder).rglob('*')):
            if f.is_dir() or f.name.startswith('.'):
                continue
            rel = f.relative_to(ROOT).as_posix()
            if f.suffix == '.css' and BUNDLE and rel in sheets:
                continue                                    # goes into the bundle
            dst = OUT / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            before = add(before, size(f))
            if f.suffix == '.js':
                try:
                    dst.write_text(min_js(f.read_text()))
                except SyntaxError as e:
                    sys.exit(f'build: {rel}: {e}')
            elif f.suffix == '.css':
                dst.write_text(min_css(f.read_text()))
            else:
                shutil.copy2(f, dst)
            after = add(after, size(dst))

    if BUNDLE and sheets:
        css = ''
        for rel in sheets:
            f = ROOT / rel
            if Path(rel).parent != Path(BUNDLE).parent:
                sys.exit(f'build: {rel} is not beside {BUNDLE}: its url()s would point elsewhere')
            before = add(before, size(f))
            css += min_css(f.read_text())
        dst = OUT / BUNDLE
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(css)
        after = add(after, size(dst))
        links = re.findall(r'[ \t]*<link rel="stylesheet" href="(?!https?:)[^"]+\.css"\s*/?>\n?', page)
        page = page.replace(links[0], f'  <link rel="stylesheet" href="{BUNDLE}" />\n', 1)
        for l in links[1:]:
            page = page.replace(l, '', 1)

    before = add(before, size(ROOT / PAGE))
    (OUT / PAGE).write_text(min_html(page))
    after = add(after, size(OUT / PAGE))

    for name in COPY:
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, OUT / name, ignore=shutil.ignore_patterns('.*'))
        else:
            shutil.copy2(ROOT / name, OUT / name)

    check()
    kb = lambda b: f'{b / 1024:.0f} KB'
    print(f'build: dist/ ready. Code and styles {kb(before[0])} -> {kb(after[0])} '
          f'(sent compressed: {kb(before[1])} -> {kb(after[1])})')


def check():
    """every file the page, the code and the stylesheets name is in dist/"""
    missing = []

    def need(base, ref, where):
        ref = ref.split('#')[0].split('?')[0]
        if not ref or re.match(r'^(https?:|data:|blob:|mailto:|//)', ref) or ref.startswith('three'):
            return
        if '${' in ref:                                   # built at run time: its folder must be there
            p = (base / ref.split('${')[0]).parent
        else:
            p = base / ref
        if not p.resolve().exists():
            missing.append(f'{where}: {ref}')

    page = (OUT / PAGE).read_text()
    for ref in re.findall(r'(?:src|href)="([^"]+)"', page):
        need(OUT, ref, PAGE)
    for f in OUT.rglob('*'):
        rel = f.relative_to(OUT).as_posix()
        if f.suffix == '.js':
            js = f.read_text()
            for ref in re.findall(r'(?:\bfrom|\bimport)\s*\(?\s*[\'"](\.[^\'"]+)[\'"]', js):
                need(f.parent, ref, rel)
            for ref in re.findall(r'[\'"`](assets/[^\'"`]+)[\'"`]', js):   # pictures, voice: from the page
                need(OUT, ref, rel)
        elif f.suffix == '.css':
            for ref in re.findall(r'url\(\s*[\'"]?([^\'")]+)', f.read_text()):
                need(f.parent, ref, rel)
    if missing:
        sys.exit('build: missing in dist/:\n  ' + '\n  '.join(sorted(set(missing))))


if __name__ == '__main__':
    build()
