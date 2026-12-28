from test_release import Managed
from sesas.cli import *
import unittest

class EndToEnd(Managed):
    def cli(self,*args,home=None,stdin=None,status=0):
        cp=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'run.py'),*map(str,args),'--home',str(home or self.home),'--json'],
                          input=pack(stdin).encode() if stdin else b'',capture_output=True,timeout=45)
        self.assertEqual(cp.returncode,status,cp.stdout.decode(errors='replace')+cp.stderr.decode(errors='replace'))
        return json.loads(cp.stdout)['items']
    def test_A01_A13_A18(self):
        a=self.bind()
        second=self.root/'second'
        shutil.copytree(self.repo,second)
        args=self.db,self.live.with_name('b'),str(second),self.first
        b=adopt(*args,apply=True,confirm=adopt(*args)['digest'])['id']
        self.assertNotEqual(instance(self.db,a)['info']['source_id'],instance(self.db,b)['info']['source_id'])
        third=self.live.with_name('c')
        shutil.copytree(self.live,third)
        c=self.bind(third)
        for i in (a,b,c):
            feedback(self.db,i,'shared','correction' if i==c else 'use','only=one',remember=True)
        rules=learn(self.db)
        self.assertEqual([r['targets'] for r in rules],[[c]])
        q=self.ready(c,rules)
        decision(self.db,rules[0]['id'],'rejected')
        with self.assertRaises(Block):
            publish(self.db,[q])
    def test_A02_batch(self):
        s=self.db
        ids=[]
        for n in range(100):
            path=self.live.with_name('item'+str(n))
            shutil.copytree(self.live,path)
            q=adopt(s,path)
            ids.append(adopt(s,path,apply=True,confirm=q['digest'])['id'])
        (path/'SKILL.md').write_bytes(b'bad')
        self.live.with_name('item85').rename(self.root/'moved')
        start=time.perf_counter()
        result=batch(s,ids,worker=True)
        print('100 instances %.3f s'%(time.perf_counter()-start))
        self.assertEqual(sum(r['status']=='no_change' for r in result),98)
        self.assertEqual(sum(r['status']=='blocked' for r in result),2)
    def test_A20_A24_A27(self):
        i=self.bind()
        old=instance(self.db,i)['active']
        self.commit(self.body+b'term2=new\n')
        publish(self.db,[self.ready(i)])
        publish(self.db,rollback={i:old})
        self.assertIn('曾经回滚',stage(self.db,i)['risks'])
        self.repo.rename(self.root/'offline')
        self.assertEqual(batch(self.db,[i],True)[0]['status'],'blocked')
        (self.root/'offline').rename(self.repo)
        self.assertEqual(batch(self.db,[i],True)[0]['status'],'available')
        with lock(self.db,'worker'),self.assertRaises(Block):
            worker(self.db)
    def test_A16_A17_A22(self):
        i=self.bind()
        self.commit(self.body.replace(b'description: test',b'description: test\nallowed-tools: all')+b'curl https://example.invalid\n')
        q=stage(self.db,i)
        self.assertGreaterEqual(len(q['risks']),2)
        self.assertIn('独立行为保留集不足 5 组',evaluate(self.db,q['proposal'])['reasons'])
        with self.assertRaises(Block):
            auto(self.db,q['proposal'])
        import unittest.mock as mock
        with mock.patch('http.client.HTTPConnection') as client:
            client.return_value.getresponse.return_value.status=403
            with self.assertRaises(Block):
                LocalProvider(self.db,'x','offline',2,8192).suggest('保留位置')
            client.return_value.request.assert_called_once()
    def test_cli(self):
        h=self.root/'cli'
        q=self.cli('adopt',self.live,home=h)[0]
        self.assertFalse(h.exists())
        i=self.cli('adopt',self.live,'--apply','--digest',q['digest'],home=h)[0]['id']
        self.cli('policy',i,'--learn','review','--apply',home=h)
        self.cli('feedback',i,'--text','tone2=polite','--remember','--apply',home=h)
        r=self.cli('learn','--pending','--apply',home=h)[0]
        self.cli('rules','select',r['id'],'--apply',home=h)
        q=self.cli('sync',i,'--apply',home=h)[0]
        p=q['proposal']
        self.cli('test',p,home=h)
        self.cli('approve',p,'--digest',q['digest'],'--apply',home=h)
        self.cli('deploy',p,'--apply',home=h)
        self.assertIn(b'tone2=polite',(self.live/'SKILL.md').read_bytes())
        self.cli('uninstall','--mode','restore','--apply',home=h)
        self.assertEqual(self.body,(self.live/'SKILL.md').read_bytes())
    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_A21_windows_stream(self):
        file=self.live/'SKILL.md'
        stream=Path(str(file)+':fixture')
        stream.write_bytes(b'private')
        with self.assertRaisesRegex(Block,'数据流'):
            adopt(self.db,self.live)
        self.assertEqual(file.read_bytes(),self.body)
        self.assertEqual(stream.read_bytes(),b'private')
    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_A25_windows(self):
        shell=shutil.which('pwsh') or shutil.which('powershell')
        target=self.root/'程序 空格'/'self-evolution-system-for-agents-and-skills'
        def run(file,*args,ok=True):
            r=subprocess.run([shell,'-NoProfile','-NonInteractive','-File',str(file),*map(str,args)],
                             capture_output=True,timeout=45,env=dict(os.environ,SESAS_PYTHON=sys.executable))
            self.assertEqual(r.returncode==0,ok,r.stderr.decode(errors='replace'))
            return r.stdout
        args=ROOT/'install.ps1','-Destination',target
        run(*args)
        self.assertFalse(target.exists())
        run(*args,'-Apply')
        self.assertEqual(json.loads(run(target/'sesas.ps1','scan',self.live,'--json'))['items'][0]['name'],'demo')
        other=target/'note.txt'
        other.write_text('user')
        file=target/'README.md'
        raw=file.read_bytes()
        file.write_bytes(b'changed')
        run(*args,'-Remove','-Apply',ok=False)
        self.assertTrue((target/'run.py').exists())
        file.write_bytes(raw)
        run(*args,'-Remove','-Apply')
        self.assertEqual(list(target.iterdir()),[other])
