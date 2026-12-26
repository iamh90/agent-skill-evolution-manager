import sys, os, shutil
from pathlib import Path
bundled=Path(sys.executable).parent.parent/'native/git/cmd'
if not shutil.which('git') and (bundled/'git.exe').exists():
    os.environ['PATH']=str(bundled)+os.pathsep+os.environ.get('PATH','')
sys.dont_write_bytecode=True
from skillevo.cli import main

if __name__=='__main__':
    raise SystemExit(main())
