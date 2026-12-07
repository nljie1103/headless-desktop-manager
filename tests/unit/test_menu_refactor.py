"""Prevent duplicated production definitions and verify the public menu split."""
import ast
import collections
import pathlib
import re
root=pathlib.Path(__file__).resolve().parents[2]
for directory in ('core','modules','ui','scripts'):
    for path in (root/directory).rglob('*.sh'):
        names=re.findall(r'^([a-zA-Z_]\w*)\(\)\s*\{',path.read_text(),re.M)
        assert len(names)==len(set(names)), (path,collections.Counter(names))
    for path in (root/directory).rglob('*.py'):
        names=[n.name for n in ast.parse(path.read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
        assert len(names)==len(set(names)), (path,collections.Counter(names))
rows=[x.split('|') for x in (root/'ui/menus.tsv').read_text().splitlines() if x and not x.startswith('#')]
routes=dict(x.split('|') for x in (root/'ui/menu-targets.tsv').read_text().splitlines() if x and not x.startswith('#'))
assert sum(x[2]=='权限灰色 / 授权诊断' for x in rows)==1
assert all(k.startswith('7.') for k,v in routes.items() if v.startswith('new:server-'))
assert all(k.startswith('6.11.') for k,v in routes.items() if v.startswith('new:permission-'))
assert len([x for x in rows if x[0]=='6.11'])==14
assert routes['8.4']=='new:script-update'
assert len(rows)==100 and len(routes)==88
suite=[x for x in (root/'tests/run.sh').read_text().splitlines() if '/tests/unit/' in x]
assert len(suite)==len(set(suite))
progress=(root/'core/terminal_progress.py').read_text()
assert progress.count('command[pos:pos] =')==1
assert progress.count('rows, width, xp, yp = struct.unpack')==2
print('PASS independent client/server menu, direct permissions, unique function definitions')
