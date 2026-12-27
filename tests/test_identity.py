"""发布身份与旧资料边界。所有操作都在独立临时目录执行。"""
from unittest.mock import patch
from test_release import Managed
from asem.cli import parse
from asem.host import *
from asem.restore import reconcile


class Identity(Managed):
    def test_H01_data_directory_and_legacy_safety(self):
        root=self.root/'profile'
        new=root/'AgentSkillEvolutionManager'
        old=root/'SkillEvolutionManager'
        if 'LOCALAPPDATA' in os.environ:
            self.addCleanup(os.environ.__setitem__,'LOCALAPPDATA',os.environ['LOCALAPPDATA'])
        else:
            self.addCleanup(os.environ.pop,'LOCALAPPDATA',None)
        os.environ['LOCALAPPDATA']=str(root)
        with patch.object(sys,'argv',['manager','review']):
            self.assertEqual(parse().home,new)
            self.assertFalse(new.exists())
            old.mkdir(parents=True)
            (old/'state.sqlite3').write_bytes(b'read-only fixture')
            for name in ('review','adopt'):
                args=[name]+([str(self.live)] if name=='adopt' else [])
                with patch.object(sys,'argv',['manager',*args]),self.assertRaisesRegex(Block,'--home'):
                    parse()
            self.assertFalse(new.exists())
            new.mkdir()
            with self.assertRaisesRegex(Block,'--home'):
                parse()
            with patch.object(sys,'argv',['manager','review','--home',str(self.home)]):
                self.assertEqual(parse().home,self.home)
            self.assertEqual((old/'state.sqlite3').read_bytes(),b'read-only fixture')
            self.assertEqual(list(new.iterdir()),[])

    def test_H02_cannot_adopt_manager_or_bypass_by_copying(self):
        for folder in ('agent-skill-evolution-manager','skill-evolution-manager'):
            self.assertTrue(protected(self.root/folder/'data'))
            with self.assertRaises(Block):
                writable(self.db,self.root/folder)
        p=ROOT/'skill'/'agent-skill-evolution-manager'/'SKILL.md'
        self.assertEqual(metadata(p.read_bytes())['name'],'agent-skill-evolution-manager')
        (self.live/'SKILL.md').write_bytes(p.read_bytes())
        with self.assertRaisesRegex(Block,'不能接管自身'):
            adopt(self.db,self.live)

    def test_H03_schedule_plan_does_not_register_a_task(self):
        plan=schedule(self.home)
        self.assertTrue(plan['name'].startswith('AgentSkillEvolutionManager-'))
        self.assertIn('worker',plan['args'])
        self.assertEqual(plan['action'],'plan')

    def test_H04_neither_marker_can_be_imported_as_plain_text(self):
        f=self.live/'SKILL.md'
        for marker in (BLOCK_START,PREVIOUS_START,BLOCK_END,PREVIOUS_END):
            f.write_bytes(self.body+b'\n'+marker+b' injected\n')
            with self.assertRaisesRegex(Block,'标记'):
                adopt(self.db,self.live)
            with self.assertRaisesRegex(Block,'受管块'):
                render(read_tree(self.live),[])
        f.write_bytes(self.body)
        with self.assertRaisesRegex(Block,'嵌入'):
            render(read_tree(self.live),[dict(id='r',text=PREVIOUS_END.decode())])
        self.assertFalse(self.db.sql('select 1 from instances').fetchone())

    def test_H05_legacy_marker_upgrade_import_and_rollback(self):
        from asem import merge as blocks
        f=self.live/'SKILL.md'
        i=self.bind()
        rules=[dict(id='r',targets=[i],text='round=up')]
        with patch.object(blocks,'BLOCK_START',PREVIOUS_START),patch.object(blocks,'BLOCK_END',PREVIOUS_END):
            publish(self.db,[self.ready(i,rules)])
        legacy=f.read_bytes()
        self.assertIn(PREVIOUS_START,legacy)
        self.assertEqual(stage(self.db,i)['status'],'no_change')
        f.write_bytes(legacy.replace(b'round=up',b'round=down'))
        with self.assertRaisesRegex(Block,'受管块'):
            reconcile(self.db,i,'import')
        edited=legacy.replace(b'tone=draft',b'tone=clear')
        f.write_bytes(edited)
        plan=reconcile(self.db,i,'import')
        reconcile(self.db,i,'import',True,plan['digest'])
        prior=instance(self.db,i)['active']
        self.assertEqual(stage(self.db,i)['status'],'no_change')
        self.assertEqual(f.read_bytes(),edited)
        self.commit(self.body.replace(b'term=old',b'term=new'))
        publish(self.db,[self.ready(i)])
        changed=f.read_bytes()
        for line in (BLOCK_START,BLOCK_END,b'round=up',b'tone=clear',b'term=new'):
            self.assertEqual(changed.count(line),1)
        self.assertNotIn(PREVIOUS_START,changed)
        publish(self.db,rollback={i:prior})
        self.assertEqual(f.read_bytes(),edited)
        self.assertEqual(release(self.db,i)['R'],rules)
        self.assertEqual(stage(self.db,i,update=False)['status'],'no_change')

    def test_H06_legacy_match_requires_the_entire_exact_snapshot(self):
        tree={'SKILL.md':(self.body.replace(b'\n',b'\r\n'),420)}
        out,_=render(tree,[dict(id='r',text='round=up')])
        raw,mode=out['SKILL.md']
        prev=raw.replace(BLOCK_START,PREVIOUS_START).replace(BLOCK_END,PREVIOUS_END)
        alt={'SKILL.md':(prev,mode)}
        self.assertTrue(same_output(alt,out))
        self.assertFalse(same_output({**alt,'untracked':(b'x',420)},out))
        self.assertFalse(same_output({'SKILL.md':(prev,493)},out))
        for change in (prev+b'\r\n',prev.replace(b'v1 ',b'v2 '),prev.replace(b'up',b'down'),prev.replace(PREVIOUS_END,BLOCK_END)):
            self.assertFalse(same_output({'SKILL.md':(change,mode)},out))

    def test_H07_cli_module_and_installed_identity(self):
        from asem import PRODUCT_NAME
        module='asem'
        command='asem'
        self.assertTrue((ROOT/(command+'.ps1')).is_file())
        args=[sys.executable,'-B','-X','utf8']
        for entry in (['-m',module],['run.py']):
            raw=subprocess.check_output([*args,*entry,'--help'],cwd=ROOT,timeout=20).decode()
            self.assertIn(PRODUCT_NAME,raw)
            self.assertIn(command,raw)
        installed=(ROOT/'install.ps1').read_text('utf-8-sig')
        for required in (command+'.ps1',module+'/',MANAGER_ID,'__main__'):
            self.assertIn(required,installed)
        self.assertEqual(set(p.name for p in (ROOT/'skill').iterdir() if p.is_dir()),{MANAGER_ID})

    def test_H08_manager_commands_do_not_enter_learning_queue(self):
        self.bind()
        spool=self.home/'spool'
        event=dict(hook_event_name='UserPromptSubmit',session_id='demo',turn_id='one')
        for name in (*MANAGER_IDS,'asem',r'.\asem.ps1','skillevo','-m asem'):
            capture(self.home,dict(event,prompt=f'$demo 纠正：{name} review'))
        self.assertEqual(list(spool.glob('*.json')),[])
        capture(self.home,dict(event,prompt='$demo 纠正：使用统一日期格式'))
        self.assertEqual(len(list(spool.glob('*.json'))),1)
