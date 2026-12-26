"""一次性离线基准。输出只含合成数据的摘要、耗时和进程数。"""
import sys,time,os,subprocess,tempfile,json,hashlib,shutil
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.merge import upstream,index,sha,git

def measure(count):
    with tempfile.TemporaryDirectory(prefix='sem-perf-') as tmp:
        root=Path(tmp).resolve()
        repo=root/'source'
        repo.mkdir()
        git(repo,'init','--template=','.')
        (repo/'SKILL.md').write_bytes(b'---\nname: profile\ndescription: synthetic\n---\n')
        for n in range(count):
            (repo/f'ref {n:04}.dat').write_bytes(bytes([n%253])*1024+str(n).encode())
        git(repo,'add','.')
        git(repo,'-c','user.name=profile','-c','user.email=test@example.invalid','commit','-qm','offline')
        ref=git(repo,'rev-parse','HEAD').decode().strip()
        run=subprocess.run
        calls=[]
        def track(*args,**kwargs):
            calls.append(1)
            return run(*args,**kwargs)
        with patch.object(subprocess,'run',track):
            start=time.perf_counter()
            head,tree=upstream({'source':str(repo)},ref)
            elapsed=time.perf_counter()-start
        assert head==ref and len(tree)==count+1
        assert all(data==(repo/k).read_bytes() for k,(data,mode) in tree.items())
        print(json.dumps(dict(files=len(tree),seconds=round(elapsed,3),processes=len(calls),digest=sha(index(tree)))))
if __name__=='__main__':
    measure(int(sys.argv[1]) if len(sys.argv)>1 else 150)
