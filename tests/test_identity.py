"""发布身份与旧资料边界。所有操作都在独立临时目录执行。"""
from unittest.mock import patch
from test_release import Managed
from sesas.cli import parse
from sesas.host import *
from sesas.restore import reconcile


class Identity(Managed):
    def test_H01_data_directory_and_legacy_safety(self):
        root=self.root/'profile'
        new=root/'SelfEvolutionSystemForAgentsAndSkills'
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
        for folder in ('sesas','self-evolution-system-for-agents-and-skills','agent-skill-evolution-manager','skill-evolution-manager'):
            self.assertTrue(protected(self.root/folder/'data'))
            with self.assertRaises(Block):
                writable(self.db,self.root/folder)
        p=ROOT/'skill'/'sesas'/'SKILL.md'
        self.assertEqual(metadata(p.read_bytes())['name'],'sesas')
        (self.live/'SKILL.md').write_bytes(p.read_bytes())
        with self.assertRaisesRegex(Block,'不能接管自身'):
            adopt(self.db,self.live)

    def test_H03_schedule_plan_does_not_register_a_task(self):
        plan=schedule(self.home)
        self.assertTrue(plan['name'].startswith('SelfEvolutionSystemForAgentsAndSkills-'))
        self.assertIn('worker',plan['args'])
        self.assertEqual(plan['action'],'plan')

    def test_H04_neither_marker_can_be_imported_as_plain_text(self):
        f=self.live/'SKILL.md'
        for marker in (BLOCK_START,BLOCK_END,*(v for pair in PRIOR_MARKERS for v in pair)):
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
        self.legacy_roundtrip(PREVIOUS_START,PREVIOUS_END)

    def test_sesas_long_name_snapshot(self):
        self.legacy_roundtrip(b'<!-- self-evolution-system-for-agents-and-skills:', b'<!-- /self-evolution-system-for-agents-and-skills -->')

    def test_M01_previous_product_snapshot(self):
        self.legacy_roundtrip(b'<!-- agent-skill-evolution-manager:',b'<!-- /agent-skill-evolution-manager -->')

    def legacy_roundtrip(self,marker_start,marker_end):
        from sesas import merge as blocks
        f=self.live/'SKILL.md'
        i=self.bind()
        rules=[dict(id='r',targets=[i],text='round=up')]
        with patch.object(blocks,'BLOCK_START',marker_start),patch.object(blocks,'BLOCK_END',marker_end):
            publish(self.db,[self.ready(i,rules)])
        legacy=f.read_bytes()
        self.assertIn(marker_start,legacy)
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
        self.assertNotIn(marker_start,changed)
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
        from sesas import PRODUCT_NAME
        module='sesas'
        command='sesas'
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
        for name in (*MANAGER_IDS,'sesas',r'.\sesas.ps1','skillevo','-m sesas','asem',r'.\asem.ps1','-m asem'):
            capture(self.home,dict(event,prompt=f'$demo 纠正：{name} review'))
        self.assertEqual(list(spool.glob('*.json')),[])
        capture(self.home,dict(event,prompt='$demo 纠正：使用统一日期格式'))
        self.assertEqual(len(list(spool.glob('*.json'))),1)

    def test_M02_previous_default_is_never_silently_replaced(self):
        root=self.root/'local'
        prior=root/'AgentSkillEvolutionManager'
        prior.mkdir(parents=True)
        file=prior/'state.sqlite3'
        file.write_bytes(b'fixture')
        # 只替换这一个路径，避免 Windows 还原整个环境时丢失有意为空的变量。
        if 'LOCALAPPDATA' in os.environ:
            self.addCleanup(os.environ.__setitem__,'LOCALAPPDATA',os.environ['LOCALAPPDATA'])
        else:
            self.addCleanup(os.environ.pop,'LOCALAPPDATA',None)
        os.environ['LOCALAPPDATA']=str(root)
        with patch.object(sys,'argv',['sesas','review']),self.assertRaisesRegex(Block,'--home'):
            parse()
        with patch.object(sys,'argv',['sesas','review','--home',str(prior)]):
            self.assertEqual(parse().home,prior)
        self.assertEqual(file.read_bytes(),b'fixture')
        self.assertFalse((root/DATA_DIRECTORY).exists())

    def test_M03_previous_markers_must_match(self):
        tree={'SKILL.md':(self.body,420)}
        out,_=render(tree,[dict(id='r',text='round=up')])
        raw,mode=out['SKILL.md']
        start=b'<!-- agent-skill-evolution-manager:'
        end=b'<!-- /agent-skill-evolution-manager -->'
        prior=raw.replace(BLOCK_START,start).replace(BLOCK_END,end)
        self.assertTrue(same_output({'SKILL.md':(prior,mode)},out))
        for changed in (prior.replace(end,PREVIOUS_END),prior.replace(start,BLOCK_START),
                        prior.replace(b'up',b'down'),prior+b'\n'):
            self.assertFalse(same_output({'SKILL.md':(changed,mode)},out))

    def test_M05_english_home_and_language_switches(self):
        from sesas import NAME_EN
        pages=[('README.md','English'),('README.zh-CN.md','简体中文'),('README.ko.md','한국어')]
        for name,label in pages:
            with self.subTest(page=name):
                header=(ROOT/name).read_text('utf-8-sig').splitlines()[:20]
                nav=[line for line in header if all(text in line for _,text in pages)]
                expected=' · '.join(f'<b>{text}</b>' if text==label else f'<a href="{file}">{text}</a>'
                                    for file,text in pages)
                self.assertEqual(nav,[f'<p align="center">{expected}</p>'])
                if name=='README.md':
                    self.assertIn(f'<p align="center">{NAME_EN}</p>',header)
        self.assertIn('[English](README.md)',(ROOT/'README.en.md').read_text('utf-8-sig'))

    def test_M04_product_names_are_independent_of_explanations(self):
        from sesas import NAME_ZH,NAME_EN,PRODUCT_NAME
        self.assertEqual(NAME_ZH,'智能体与技能自进化系统')
        self.assertEqual(NAME_EN,'Self-Evolution System for Agents and Skills')
        self.assertEqual(PRODUCT_NAME,NAME_EN+'（'+NAME_ZH+'）')
        self.assertEqual(MANAGER_ID,'sesas')
        self.assertEqual(LONG_ID,'-'.join(NAME_EN.lower().split()))
        self.assertEqual(DATA_DIRECTORY,'SelfEvolutionSystemForAgentsAndSkills')
        skill=(ROOT/'skill'/MANAGER_ID/'SKILL.md').read_text(encoding='utf-8-sig')
        self.assertIn(PRODUCT_NAME,skill)
        self.assertTrue((ROOT/'sesas.ps1').is_file())
        self.assertFalse((ROOT/'asem.ps1').exists())
        self.assertFalse((ROOT/'asem').exists())
        for doc,expected in [('README.md',NAME_EN),('README.zh-CN.md',NAME_ZH),
                             ('README.ko.md','에이전트 및 스킬 자가 진화 시스템'),
                             ('docs/CHANGELOG.md',PRODUCT_NAME)]:
            page=ROOT/doc
            header=page.read_text(encoding='utf-8-sig').splitlines()[:5]
            self.assertIn('SESAS',' '.join(header))
            self.assertIn(expected,' '.join(header).replace('<br>',''))
            self.assertNotIn('智能体与技能进化管理器',' '.join(header))
