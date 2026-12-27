"""单独运行。仅执行已核对的公开 v0.2.0 下载包，测试旧库读写、并存与回退。"""
from contextlib import closing
from pathlib import Path
import hashlib, json, os, subprocess, sys, tempfile, zipfile, io
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from skillevo.core import Store,sha
from skillevo.agents import Client
from skillevo.release import instance,release
from test_agents import enroll,learn,call,case,write

CREATE=r"""
import sys,contextlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from skillevo.host import *
from skillevo.archive import export
base=Path.cwd().parent
live=base/'live'
live.mkdir()
(live/'SKILL.md').write_bytes(b'---\nname: migrate\ndescription: fixture\n---\nlegacy=1\n')
(live/'resource.bin').write_bytes(b'\0\xff')
with contextlib.closing(Store(base/'old')) as s:
    result=adopt(s,live,apply=True,confirm=adopt(s,live)['digest'])
    i=result['id']
    policy(s,[i],'review','off',True)
    feedback(s,i,'fixture','correction','style=plain',remember=True)
    r=learn(s)[0]
    decision(s,r['id'],'selected')
    q=stage(s,i,selected(s,i),False)
    approve(s,q['proposal'],q['digest'])
    publish(s,[q['proposal']])
    case_add(s,i,dict(kind='option',family='format',key='style',expected='plain',split='train'))
    backup=export(s,base/'legacy.zip')
    print(pack(dict(id=i,first=result['release'],active=instance(s,i)['active'],rule=r['id'],**backup)))
"""

SHA='c1bdfb5643fbbcdb3d8ad35c8a545d086e7a966df61cac04635463c2a956e412'
CHECK="""
import sys,contextlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from skillevo.host import *
with contextlib.closing(Store(Path.cwd().parent/'old')) as s:
    i=sys.argv[1]
    assert instance(s,i)['active']==sys.argv[2]
    assert release(s,i)['R']==selected(s,i) and len(selected(s,i))==1
    s.log(i,'old_version_write')
    s.db.commit()
    print('verified')
"""


def run():
    raw=(ROOT.parent/'skill-evolution-manager-v0.2.0.zip').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SHA or not __debug__:
        raise RuntimeError('原包不匹配或断言关闭')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        src=root/'old-program'
        pkg=src/'skillevo'
        pkg.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as files:
            for path in files.namelist():
                if path.startswith('skill-evolution-manager/skillevo/') and path.endswith('.py'):
                    (pkg/Path(path).name).write_bytes(files.read(path))
        def old(script,*args):
            env=dict(os.environ,HOME=tmp,USERPROFILE=tmp,CODEX_HOME=str(root/'isolated'))
            return subprocess.check_output([sys.executable,'-I','-B','-X','utf8','-c',script,*args],
                                           cwd=src,env=env,timeout=60).decode()
        data=json.loads(old(CREATE))
        home=root/'old'
        path=home/'state.sqlite3'
        original=sha(path.read_bytes())
        live=root/'live'/'SKILL.md'
        body=live.read_bytes()
        with closing(Store(home,True)) as s:
            assert instance(s,data['id'])['active']==data['active']
            assert len(release(s,data['id'])['R'])==1
        c=Client(root/'local','甲','项目')
        enroll(c)
        r=learn(c)
        case(c)
        write(c,'enable',id='writer',rule=r)
        assert call(c)['output']=='甲'
        assert original==sha(path.read_bytes())
        assert old(CHECK,data['id'],data['active']).strip()=='verified'
        assert original!=sha(path.read_bytes())
        assert live.read_bytes()==body and call(c)['output']=='甲'
        print('v0.2.0 -> v0.3.0 -> v0.2.0 旧库可读写，个人规则和原件一致，智能体资料独立保留')


if __name__=='__main__':
    run()
