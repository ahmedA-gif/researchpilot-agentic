"""Assemble two isolated deployment roots. Only copy allowlisted project files."""
from pathlib import Path
from shutil import copy2,copytree,rmtree,ignore_patterns
import tomllib

root=Path(__file__).resolve().parents[1]
api=root/'tmp/deploy/api'
web=root/'tmp/deploy/web'
for dest in [api,web]:
    dest.mkdir(parents=True,exist_ok=True)
    copy2(root/'deploy'/f'{dest.name}.json',dest/'vercel.json')
for name,dest in [('backend',api),('src',web)]:
    if (dest/name).exists(): rmtree(dest/name)
    copytree(root/name,dest/name,ignore=ignore_patterns('__pycache__','*.pyc','.DS_Store'))
for name in ['index.html','package.json','package-lock.json','tsconfig.json','vite.config.ts']:
    copy2(root/name,web/name)
(api/'api').mkdir(exist_ok=True)
copy2(root/'deploy/index.py',api/'api/index.py')
(api/'.python-version').write_text('3.12\n')
deps=tomllib.loads((root/'pyproject.toml').read_text())['project']['dependencies']
(api/'requirements.txt').write_text('\n'.join(d for d in deps if not d.startswith(('uvicorn','mcp','alembic')))+'\n')
(web/'.env.production').write_text('VITE_HOSTED=1\n')
(api/'public').mkdir(exist_ok=True)
(api/'public/robots.txt').write_text('User-agent: *\nDisallow: /\n')
