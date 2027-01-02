"""实际进程测试。所有写入定向至临时根。"""
import unittest
from test_release import Managed
from sesas.cli import *

class Entry(Managed):
    def setUp(self):
        super().setUp()
        self.i=self.bind()
        self.target=self.root/'程序 路径'/'sesas'
        self.env=dict(os.environ,SESAS_PYTHON=sys.executable,SESAS_HOME=str(self.home),SESAS_ID=self.i,
                      SESAS_WRAPPER=str(ROOT/'sesas.ps1'),SESAS_TARGET=str(self.target))
        self.env.pop('PYTHONIOENCODING',None)
        self.env.pop('PYTHONUTF8',None)
        # Let each PowerShell version discover its own built-in modules.
        self.env={k:v for k,v in self.env.items() if k.upper()!='PSMODULEPATH'}
        self.kw=dict(timeout=35,input=b'',env=self.env,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

    def cli(self,*args,status=0,home=None):
        cmd=[sys.executable,'-X','utf8',str(ROOT/'run.py'),*map(str,args),'--json','--home',str(home or self.home)]
        r=subprocess.run(cmd,**self.kw)
        self.assertEqual(r.returncode,status,r.stdout.decode(errors='replace')+r.stderr.decode(errors='replace'))
        return json.loads(r.stdout)

    def shell(self,name,script,status=0):
        exe=shutil.which(name)
        if not exe:
            self.skipTest(name+' unavailable')
        # Capture the shell's own diagnostic text in UTF-8 regardless of its OEM page.
        script="[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"+script
        env=self.env.copy()
        env['PSModulePath']=str(Path(exe).resolve().parent/'Modules')
        r=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',script],**dict(self.kw,env=env))
        self.assertEqual(r.returncode,status,r.stdout.decode(errors='replace')+r.stderr.decode(errors='replace'))
        return r.stdout.decode('utf-8-sig')

    def install(self,shell='pwsh',remove=False):
        self.env['SESAS_SETUP']=str(ROOT/'install.ps1')
        return self.shell(shell,'& $env:SESAS_SETUP -Destination $env:SESAS_TARGET -Apply'+(' -Remove' if remove else ''))

    def chinese(self,shell):
        self.install(shell)
        self.env.update(SESAS_WRAPPER=str(self.target/'sesas.ps1'))
        script="""$ErrorActionPreference='Stop'
$prior=$OutputEncoding
$enc=[Console]::OutputEncoding
'修改后做一次复核' | & $env:SESAS_WRAPPER feedback $env:SESAS_ID --task task-a --remember --apply --json --home $env:SESAS_HOME
if($LASTEXITCODE -or $prior -ne $OutputEncoding -or $enc.CodePage -ne [Console]::OutputEncoding.CodePage){exit 7}
'{"kind":"contains","key":"修改后做一次复核","family":"复核","expected":true,"split":"train"}' | & $env:SESAS_WRAPPER case $env:SESAS_ID --apply --json --home $env:SESAS_HOME
exit $LASTEXITCODE"""
        output=self.shell(shell,script)
        self.assertEqual(len([json.loads(x) for x in output.splitlines() if x.startswith('{')]),2)
        self.assertEqual(rule_list(self.db,self.i)[0]['text'],'修改后做一次复核')
        self.assertEqual(case_rows(self.db,self.i)[0]['data']['family'],'复核')
        self.install(shell,True)
        self.assertFalse(self.target.exists())

    def test_C117_windows_powershell_utf8(self):
        if self.shell('powershell','Get-ExecutionPolicy').strip() in ('Restricted','AllSigned'):
            self.skipTest('PowerShell 5.1 disallows unsigned scripts. C131 tests the direct Python path.')
        self.chinese('powershell')

    def test_C131_direct_windows_powershell(self):
        self.env['SESAS_ENTRY']=str(ROOT/'run.py')
        script="""$OutputEncoding=[Text.UTF8Encoding]::new($false)
'中文参数可读' | & $env:SESAS_PYTHON -B -X utf8 $env:SESAS_ENTRY feedback $env:SESAS_ID --task manual --remember --apply --json --home $env:SESAS_HOME
exit $LASTEXITCODE"""
        result=json.loads(self.shell('powershell',script))
        self.assertEqual(result['status'],'ok')
        self.assertEqual(rule_list(self.db,self.i)[0]['text'],'中文参数可读')

    def test_C118_pwsh_utf8(self):
        self.chinese('pwsh')

    def test_C119_installed_document_links(self):
        self.install()
        for page in ('README.md','README.zh-CN.md','README.ko.md','README.en.md'):
            with self.subTest(page=page):
                self.assertEqual((self.target/page).read_bytes(),(ROOT/page).read_bytes())
                readme=(self.target/page).read_text(encoding='utf8')
                for link in markdown_links(readme):
                    if not link.startswith(('http','#')):
                        self.assertTrue((self.target/link.split('#')[0]).is_file(),link)
        self.assertEqual((self.target/'docs/logo.svg').read_bytes(),(ROOT/'docs/logo.svg').read_bytes())
        self.assertTrue((self.target/'docs'/'CHANGELOG.md').is_file())

    def test_C120_unowned_files(self):
        self.install()
        other=self.target/'资料.txt'
        other.write_text('仅保留此项',encoding='utf8')
        self.install(remove=True)
        self.assertEqual(list(self.target.iterdir()),[other])
        self.assertEqual(other.read_text(encoding='utf8'),'仅保留此项')

    def test_C121_program_outside_skills(self):
        self.target=self.root/'.agents'/'skills'/'sesas'
        self.env['SESAS_TARGET']=str(self.target)
        self.env['SESAS_SETUP']=str(ROOT/'install.ps1')
        self.shell('pwsh','& $env:SESAS_SETUP -Destination $env:SESAS_TARGET -Apply',status=1)
        self.assertFalse(self.target.exists())

    def test_C122_preview_digest_bound_to_new_home(self):
        path=self.live.with_name('b')
        first=self.root/'first'
        second=self.root/'second'
        q=self.cli('adopt',path,home=first)['items'][0]
        self.cli('adopt',path,'--apply','--digest',q['digest'],home=second,status=3)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_C123_no_file_on_failed_first_use(self):
        folder=self.root/'unused'
        self.cli('adopt',self.live,'--apply','--digest','wrong',home=folder,status=3)
        self.assertFalse(folder.exists())

    def test_C124_no_data_inside_skill(self):
        folder=self.live/'state'
        self.cli('adopt',self.live,'--apply','--digest','wrong',home=folder,status=4)
        self.assertFalse(folder.exists())
        self.assertEqual(list(self.live.iterdir()),[self.live/'SKILL.md'])

    def test_C125_readonly_invalid_json(self):
        for args in [('feedback',self.i,'--scope','invalid'),('policy',self.i,'--learn','invalid'),
                     ('sync',),('deploy',),('demo',),('bogus',)]:
            with self.subTest(args=args):
                result=self.cli(*args,status=2)
                self.assertEqual(result['status'],'invalid')
                self.assertTrue(result['items'][0]['error'])
                self.assertIn('warnings',result)
        self.assertFalse(self.db.sql('select 1 from events').fetchone())

    def test_C126_manual_approval_does_not_change_home(self):
        payload=self.cli('feedback',self.i,'--text','复核规则','--cause','未执行','--apply')['items'][0]
        self.assertIn('纠正执行',payload['next'])
        self.assertFalse(self.db.sql('select 1 from events').fetchone())

    def test_C127_relative_scope_refused(self):
        self.cli('adopt',self.live.with_name('b'),'--project','甲',status=2)
        self.assertEqual(self.db.sql('select count(*) from instances').fetchone()[0],1)

    def test_C128_sandbox_preview_is_local(self):
        target=self.root/'demo-output'
        self.assertFalse(target.exists())
        self.cli('demo',home=target,status=2)
        self.assertFalse(target.exists())

    def test_C129_missing_skill_root(self):
        item=self.cli('scan',self.root/'missing',status=2)['items'][0]
        self.assertIn('error',item)

    def test_C130_basic_cli_help(self):
        for name in ['feedback','rules','case','sync','reconcile']:
            proc=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'run.py'),name,'--help'],**self.kw)
            self.assertFalse(proc.returncode)
            output=proc.stdout.decode()
            self.assertIn('用法',output)
            self.assertIn('显示帮助',output)
            self.assertIn('--home',output)
