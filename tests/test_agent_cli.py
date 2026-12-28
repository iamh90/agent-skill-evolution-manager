"""跨进程协议及安装后的执行行为。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import test_entry
from test_agents import A

ROOT=Path(__file__).resolve().parents[1]


class LocalProtocol(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix='本机协议 ')
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.home=self.root/'资料'

    def send(self,action,body=None,*,digest=None,expect=0,home=True,app='agent'):
        cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'run.py'),app,action,'--json']
        if app=='agent':
            cmd+=['--user','代号甲','--project','测评']
        if home:
            cmd+=['--home',str(self.home)]
        if digest:
            cmd+=['--digest',digest,'--apply']
        data=body if isinstance(body,bytes) else json.dumps(body or {},ensure_ascii=False).encode()
        proc=subprocess.run(cmd,input=data,cwd=self.root,capture_output=True,timeout=25)
        self.assertEqual(proc.returncode,expect,proc.stdout.decode(errors='replace'))
        result=json.loads(proc.stdout)
        self.assertTrue(result['run_id'])
        self.assertEqual(result['schema_version'],1)
        return result['items'][0]

    def put(self,action,**body):
        p=self.send(action,body)
        return self.send(action,body,digest=p['digest'])

    def test_E11_register_and_finish(self):
        self.send('list',home=False,expect=2)
        self.send('list',b'{"id":1,"id":2}',expect=2)
        self.send('list',b' '*262145,expect=2)
        self.assertEqual(self.send('summary',app='developer')['issues'],{})
        self.assertFalse(self.home.exists())
        t=dict(id='writer',name='助手',kind='agent',platform='local',access='owned',
               areas=[A],mode='review',confirm=False,author='v1')
        q=self.send('register',t)
        self.assertFalse(self.home.exists())
        self.send('register',t,digest=q['digest'])
        task=dict(id='writer',area=A)
        p=self.send('plan',task)
        self.assertEqual(p['policy']['format'],'plain')
        record=self.put('finish',**task,task='首次',step='检查',role='主',executed=True,
                        success=True,snapshot=p['snapshot'])
        r=self.put('feedback',receipts=[record['receipt']],step='检查',cause='缺失',
                   note='记录这次修复：汇总只给结论',key='format',value='brief',stage='用户认可')
        self.send('enable',dict(id='writer',rule=r['rule']),expect=5)
        self.put('case',**task,family='独立复核',input='第一行\n第二行',expect={'output':'第一行'})
        self.put('enable',id='writer',rule=r['rule'])
        self.assertEqual(self.send('plan',task)['policy']['format'],'brief')

    @unittest.skipUnless(sys.platform=='win32','Windows 安装测试')
    def test_E11_installed(self):
        f=test_entry.Entry()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.install()
        f.env.update(SESAS_WRAPPER=str(f.target/'sesas.ps1'),AGENT_DATA=str(self.home))
        demo=f.shell('pwsh','& $env:SESAS_WRAPPER agent-demo --offline --json; exit $LASTEXITCODE')
        r=json.loads(demo)['items'][0]
        self.assertEqual(r['before'],r['other'])
        self.assertEqual(r['after'],'检查通过')
        self.assertTrue(r['passed'])
        body='''$payload='{"id":"one","name":"本机","kind":"agent","access":"owned","author":"初版","platform":"测试","areas":[{"domain":"开发","ability":"检查","scene":"交付"}]}'
$payload | & $env:SESAS_WRAPPER agent register --user 代号甲 --project 项目甲 --home $env:AGENT_DATA --json
exit $LASTEXITCODE'''
        out=json.loads(f.shell('pwsh',body))['items'][0]
        self.assertEqual(out['profile']['name'],'本机')
        self.assertFalse(self.home.exists())
        f.install(remove=True)
        self.assertFalse(f.target.exists())
