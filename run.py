import sys
if __name__=='__main__' and sys.argv[1:2]==['pref-hook']:
    sys.dont_write_bytecode=True
    del sys.argv[1]
    from sesas.dialogue import main
    raise SystemExit(main())

import os, shutil
from pathlib import Path
bundled=Path(sys.executable).parent.parent/'native/git/cmd'
if not shutil.which('git') and (bundled/'git.exe').exists():
    os.environ['PATH']=str(bundled)+os.pathsep+os.environ.get('PATH','')
sys.dont_write_bytecode=True
from sesas.cli import main

if __name__=='__main__':
    raise SystemExit(main())
