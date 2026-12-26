"""持续集成验收。Windows 必须实际通过三个中文入口，不更改脚本策略。"""
import os
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
REQUIRED={
    'test_entry.Entry.test_C117_windows_powershell_utf8',
    'test_entry.Entry.test_C118_pwsh_utf8',
    'test_entry.Entry.test_C131_direct_windows_powershell',
}

class EntryResult(unittest.TextTestResult):
    def __init__(self,*args,**kw):
        super().__init__(*args,**kw)
        self.missing=REQUIRED.copy() if os.name=='nt' else set()

    def addSuccess(self,test):
        self.missing.discard(test.id())
        super().addSuccess(test)

def run(entries_only=False):
    loader=unittest.TestLoader()
    if entries_only:
        if os.name!='nt':
            raise SystemExit('中文入口专项需要 Windows。')
        sys.path.insert(0,str(ROOT/'tests'))
        suite=loader.loadTestsFromNames(sorted(REQUIRED))
    else:
        suite=loader.discover(str(ROOT/'tests'))
    result=unittest.TextTestRunner(verbosity=2,resultclass=EntryResult).run(suite)
    if result.missing:
        print('Windows 入口未通过或未执行，不能完成验收。',*sorted(result.missing),sep='\n',file=sys.stderr)
    return 0 if result.testsRun and result.wasSuccessful() and not result.missing else 1

if __name__=='__main__':
    if sys.argv[1:] not in ([],['--windows-entries']):
        raise SystemExit('用法 python tests/check_release.py [--windows-entries]')
    raise SystemExit(run(bool(sys.argv[1:])))
