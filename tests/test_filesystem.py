import unittest
from unittest.mock import patch
from test_release import Managed
from sesas.cli import *

class Filesystem(Managed):
    def update(self):
        self.i=self.bind()
        self.commit(self.body+b'update\n')
        return self.ready(self.i)

    @unittest.skipUnless(os.name=='nt','Windows file attributes')
    def test_C91_hidden_file(self):
        p=self.update()
        file=self.live/'SKILL.md'
        attributes=file.stat().st_file_attributes
        setter=api.SetFileAttributesW
        setter.argtypes=[wt.LPCWSTR,wt.DWORD]
        setter.restype=wt.BOOL
        self.assertTrue(setter(str(file),attributes|2))
        try:
            with self.assertRaises(Block):
                publish(self.db,[p])
            self.assertEqual(file.read_bytes(),self.body)
            self.assertEqual(file.stat().st_file_attributes,attributes|2)
        finally:
            self.assertTrue(setter(str(file),attributes))

    @unittest.skipUnless(os.name=='nt','Windows protected ACL')
    def test_C92_acl_change_after_review(self):
        p=self.update()
        file=self.live/'SKILL.md'
        before=access_key(file)
        env=dict(os.environ,SESAS_FIXTURE=str(file))
        shell=shutil.which('pwsh') or shutil.which('powershell')
        script="""$ErrorActionPreference='Stop'
$acl=Get-Acl -LiteralPath $env:SESAS_FIXTURE
$acl.SetAccessRuleProtection($true,$true)
Set-Acl -LiteralPath $env:SESAS_FIXTURE -AclObject $acl"""
        subprocess.run([shell,'-NoProfile','-NonInteractive','-Command',script],env=env,
                       timeout=20,check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        changed=access_key(file)
        self.assertNotEqual(before,changed)
        with self.assertRaises(Block):
            publish(self.db,[p])
        self.assertEqual(file.read_bytes(),self.body)
        self.assertEqual(access_key(file),changed)

    def test_C93_candidate_permissions(self):
        p=self.update()
        import importlib
        original=importlib.import_module('sesas.merge').access_key
        def changed(path):
            return 'different' if self.home in path.parents else original(path)
        with patch('sesas.merge.access_key',side_effect=changed):
            with self.assertRaises(Block):
                publish(self.db,[p])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C94_path_aliases(self):
        for name in ['con .txt','LPT².data','aux ','com¹.log','NUL .md','x/aux..log','dir/CONIN$','a/CONOUT$.txt']:
            with self.subTest(name=name),self.assertRaises(Block):
                check_path(name)
        check_path('docs/空 格.md')

    def test_C95_markers_in_companion(self):
        i=self.bind()
        for k in ('guide.md','script.py'):
            with self.subTest(file=k):
                (self.repo/k).write_bytes(b'<<<<<<< HEAD\nfoo\n=======\nbar\n>>>>>>> upstream\n')
                self.commit(self.body+b'test\n')
                with self.assertRaises(Block):
                    stage(self.db,i)
                (self.repo/k).unlink()
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C96_missing_reference(self):
        i=self.bind()
        (self.repo/'docs').mkdir()
        (self.repo/'docs'/'guide.md').write_bytes(b'[broken](missing.md)\n')
        self.commit(self.body+b'[info](docs/guide.md)\n')
        with self.assertRaisesRegex(Block,'引用'):
            stage(self.db,i)

    def test_C97_links_in_code_and_normal_path(self):
        i=self.bind()
        (self.repo/'docs').mkdir()
        (self.repo/'docs'/'sample file.md').write_bytes(b'[up](../SKILL.md#subsection)\n')
        raw=self.body+b'[guide](docs/sample%20file.md#part "title")\n'+b'\x60'*3+b'md\n[example](missing.md)\n'+b'\x60'*3+b'\n'
        self.commit(raw)
        publish(self.db,[self.ready(i)])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),raw)

    def test_C98_reject_unsafe_link(self):
        i=self.bind()
        for link in [b'../outside.md',b'%2e%2e/not-here',b'file:///outside',b'javascript:alert']:
            self.commit(self.body+b'[link]('+link+b')\n')
            with self.assertRaises(Block):
                stage(self.db,i)

    def test_C99_unicode_names(self):
        with self.assertRaises(Block):
            validate({'docs/e\u0301.md':(b'',420),'docs/\u00e9.md':(b'other',420)})
        with self.assertRaises(Block):
            check_path('folder/\u202efile.md')

    def test_C100_misidentified_managed_block(self):
        file=self.live/'SKILL.md'
        file.write_bytes(self.body+b'\n<!-- self-evolution-system-for-agents-and-skills:v1 manual -->\n')
        with self.assertRaises(Block):
            adopt(self.db,self.live)
        self.assertFalse(self.db.sql('select 1 from instances').fetchone())

    def test_C101_preserve_unknown_manifest(self):
        p=self.update()
        folder=self.home/'journal'
        folder.mkdir(exist_ok=True)
        other=folder/'unrecognised.json'
        other.write_bytes(b'unknown')
        with self.assertRaises(Block):
            publish(self.db,[p])
        self.assertEqual(other.read_bytes(),b'unknown')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C102_program_identity_in_source(self):
        file=self.live/'SKILL.md'
        for name in ('SESAS','SELF-EVOLUTION-SYSTEM-FOR-AGENTS-AND-SKILLS','AGENT-SKILL-EVOLUTION-MANAGER','SKILL-EVOLUTION-MANAGER'):
            with self.subTest(name=name):
                file.write_bytes(self.body.replace(b'name: demo',b'name: '+name.encode()))
                with self.assertRaises(Block):
                    adopt(self.db,self.live)

    @unittest.skipUnless(os.name=='nt','NTFS junction')
    def test_C247_junction_rejected_at_each_boundary(self):
        # The alias and its destination are fixtures under the same temporary root.
        import _winapi
        alias=self.root/'别名'
        external=self.live.with_name('b')
        sentinel=external/'SKILL.md'
        saved=sentinel.read_bytes()
        _winapi.CreateJunction(str(self.live.parent),str(alias))
        try:
            self.assertTrue(alias.is_junction())
            with self.assertRaises(Block):
                adopt(self.db,alias/self.live.name)
            with self.assertRaises(Block):
                Store(alias/'state')
            self.assertFalse((self.live.parent/'state').exists())
            self.assertEqual(self.db.sql('select count(*) from instances').fetchone()[0],0)
        finally:
            alias.rmdir()
        q=self.update()
        link=self.live/'资料'
        _winapi.CreateJunction(str(external),str(link))
        try:
            self.assertTrue(link.is_junction())
            with self.assertRaises(Block):
                publish(self.db,[q])
            self.assertEqual(sentinel.read_bytes(),saved)
            self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        finally:
            link.rmdir()
        publish(self.db,[q])
        self.assertEqual(sentinel.read_bytes(),saved)

    @unittest.skipUnless(os.name=='nt','Windows sharing violation')
    def test_C248_directory_handle_blocks_switch_then_retries(self):
        q=self.update()
        rid=instance(self.db,self.i)['active']
        before=checked_access(self.live)
        # Keep this directory readable but deny renames until our handle is closed.
        create=api.CreateFileW
        create.argtypes=[wt.LPCWSTR,wt.DWORD,wt.DWORD,ct.c_void_p,wt.DWORD,wt.DWORD,wt.HANDLE]
        create.restype=wt.HANDLE
        close=api.CloseHandle
        close.argtypes=[wt.HANDLE]
        close.restype=wt.BOOL
        handle=create(str(self.live),1,3,None,3,0x02000000,None)
        self.assertNotEqual(handle,wt.HANDLE(-1).value,ct.get_last_error())
        try:
            with self.assertRaises(PermissionError) as err:
                publish(self.db,[q])
            self.assertIn(err.exception.winerror,(5,32))
            self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
            self.assertEqual(instance(self.db,self.i)['active'],rid)
            self.assertEqual(checked_access(self.live),before)
        finally:
            self.assertTrue(close(handle))
        recover(self.db)
        self.assertFalse(list((self.home/'journal').glob('*.json')))
        publish(self.db,[q])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body+b'update\n')
        self.assertEqual(checked_access(self.live),before)
        publish(self.db,rollback={self.i:rid})
        self.assertEqual(checked_access(self.live),before)
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
