"""单独运行。仅执行已核对的公开 v0.2.0 与 v0.3.0 下载包，测试旧库读写、并存与回退。"""
from contextlib import closing
from pathlib import Path
import hashlib, json, os, subprocess, sys, tempfile, zipfile, io
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from asem.core import Store,sha
from asem.agents import Client
from asem.release import instance,release,stage,publish
from asem.learning import selected,binding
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


PACKAGES={
    'v0.2.0':('skill-evolution-manager-v0.2.0.zip',SHA),
    'v0.3.0':('agent-skill-evolution-manager-v0.3.0.zip','871aa1ec26f9d76c992abf3011e6a573694d93209a9edacc22a11458efca83b4'),
}

def run(version):
    name,expected=PACKAGES[version]
    raw=(ROOT.parent/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected or not __debug__:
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
        i=data['id']
        with closing(Store(home)) as s:
            assert stage(s,i,selected(s,i),False)['status']=='no_change'
            assert instance(s,i)['active']==data['active'] and live.read_bytes()==body
            publish(s,rollback={i:data['first']})
            assert b'style=plain' not in live.read_bytes()
            publish(s,rollback={i:data['active']})
            # 退回无规则的版本会暂停该实例的规则。历史快照不能越过暂停。
            assert b'style=plain' not in live.read_bytes() and not selected(s,i)
            args=(s,i,data['rule'],'resume','已核实旧版规则')
            binding(*args,True,binding(*args)['digest'])
            publish(s,rollback={i:data['active']})
            assert live.read_bytes()==body and live.read_bytes().count(b'style=plain')==1
        print(f'{version} → v0.4.0 → {version} 旧库可读写，个人规则无重复，原件可回滚，智能体资料独立保留')


if __name__=='__main__':
    if len(sys.argv)>2 or (len(sys.argv)==2 and sys.argv[1] not in PACKAGES):
        raise SystemExit('可选的旧版本为 v0.2.0 或 v0.3.0')
    run(sys.argv[1] if len(sys.argv)>1 else 'v0.2.0')
