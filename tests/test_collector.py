import unittest
from unittest.mock import patch
from test_release import Managed
from skillevo.host import *

class Collector(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.host=self.root/'codex'
        self.host.mkdir()
        self.file=self.host/'hooks.json'
        self.event=dict(session_id='session',turn_id='turn',hook_event_name='UserPromptSubmit',prompt='$demo 记住：保留正文')

    def change(self,op):
        q=hooks(self.home,self.host,op)
        return hooks(self.home,self.host,op,True,q['digest'])

    def test_C49_roundtrip_config(self):
        original=b'\xef\xbb\xbf{\r\n  "hooks": {"Stop": [{"hooks":[]}]} \r\n}\r\n'
        self.file.write_bytes(original)
        self.change('install')
        self.assertEqual(self.change('install')['events'],[])
        self.change('remove')
        self.assertEqual(self.file.read_bytes(),original)
        self.assertEqual(self.change('remove')['events'],[])

    def test_C50_do_not_take_preexisting_hook(self):
        entry=hooks(self.home,self.host)['entry']
        raw=pack(dict(hooks=dict(Stop=[entry]))).encode()
        self.file.write_bytes(raw)
        self.change('remove')
        self.assertEqual(self.file.read_bytes(),raw)
        self.change('install')
        self.change('remove')
        self.assertEqual(self.file.read_bytes(),raw)

    def test_C51_interpreter_moved(self):
        self.change('install')
        with patch.object(sys,'executable',str(self.root/'another python.exe')):
            with self.assertRaises(Block):
                self.change('install')
            self.change('remove')
        self.assertFalse(self.file.exists())

    def test_C52_inline_config_on_windows(self):
        cmd=command(self.home,'hook')
        (self.host/'config.toml').write_text('[[hooks.Stop]]\n[[hooks.Stop.hooks]]\ntype="command"\ncommand_windows='+json.dumps(cmd)+'\n',encoding='utf8')
        with self.assertRaises(Block):
            self.change('install')
        self.assertFalse(self.file.exists())

    def test_C53_externally_edited_config(self):
        self.change('install')
        doc=json.loads(self.file.read_bytes())
        doc['hooks']['Stop'][0]['hooks'][0]['timeout']=10
        raw=pack(doc).encode()
        self.file.write_bytes(raw)
        with self.assertRaises(Block):
            self.change('remove')
        self.assertEqual(self.file.read_bytes(),raw)

    def test_C54_opt_out_before_drain(self):
        capture(self.home,self.event)
        policy(self.s,[self.i],'off','off',True)
        drain(self.s)
        self.assertFalse(self.s.sql('select * from events').fetchone())
        self.assertNotIn('保留正文',''.join(self.s.db.iterdump()))
        policy(self.s,[self.i],'review','review',True)
        drain(self.s)
        self.assertFalse(learn(self.s))

    def test_C55_corrupt_event_isolated(self):
        capture(self.home,self.event)
        broken=self.home/'spool'/'broken.json'
        broken.write_bytes(b'{bad}')
        drain(self.s)
        self.assertEqual(len(learn(self.s)),1)
        self.assertFalse(list((self.home/'spool').glob('*.json')))
        self.assertTrue(self.s.sql("select 1 from audit where action='event_invalid'").fetchone())
        self.assertNotIn('{bad}',''.join(self.s.db.iterdump()))

    def test_C56_stop_and_read_only_not_use(self):
        e=dict(self.event,prompt='$demo')
        capture(self.home,dict(e,hook_event_name='Stop'))
        capture(self.home,dict(e,hook_event_name='PostToolUse',tool_name='Bash',tool_input={'command':'cat skill.md'}))
        capture(self.home,e)
        drain(self.s)
        self.assertFalse(self.s.sql("select 1 from events where kind in ('success','use')").fetchone())
        self.assertFalse(learn(self.s))

    def test_C57_late_tool_records_metadata_only(self):
        e=dict(self.event,prompt='$demo')
        capture(self.home,e)
        drain(self.s)
        self.assertFalse(learn(self.s))
        for _ in range(2):
            capture(self.home,dict(e,hook_event_name='PostToolUse',tool_name='fixture',tool_response='503 private output'))
            drain(self.s)
        self.assertEqual(self.s.sql("select count(*) from events where kind='environment'").fetchone()[0],1)
        self.assertNotIn('private output',''.join(self.s.db.iterdump()))
        self.assertFalse(learn(self.s))

    def test_C58_subagent_not_new_user_feedback(self):
        capture(self.home,dict(self.event,agent_id='secondary',agent_type='explorer'))
        drain(self.s)
        self.assertFalse(learn(self.s))

    def test_C59_conflicting_duplicate_turn(self):
        capture(self.home,self.event)
        capture(self.home,dict(self.event,prompt='$demo 记住：另一内容'))
        drain(self.s)
        self.assertFalse(learn(self.s))
        self.assertEqual(self.s.sql("select count(*) from events where kind='unknown'").fetchone()[0],1)

    def test_C60_unrelated_config_kept(self):
        self.change('install')
        doc=json.loads(self.file.read_bytes())
        extra=dict(hooks=[dict(type='command',command='different')])
        doc['hooks']['Stop'].append(extra)
        doc['extra']='保留'
        self.file.write_text(pack(doc),encoding='utf8')
        self.change('remove')
        self.assertEqual(json.loads(self.file.read_bytes()),{'extra':'保留','hooks':{'Stop':[extra]}})

    def test_C61_valid_host_output(self):
        for payload in (b'bad json',pack(dict(self.event,hook_event_name='Stop')).encode()):
            r=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'run.py'),'hook','--home',str(self.home),'--apply'],
                             input=payload,capture_output=True,timeout=10)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(r.stdout.strip(),b'{}')
            self.assertFalse(r.stderr)

    def test_C62_dont_backup_secrets(self):
        raw=pack({'hooks':{},'token':'private-token-value'}).encode()
        self.file.write_bytes(raw)
        with self.assertRaises(Block):
            self.change('install')
        self.assertEqual(self.file.read_bytes(),raw)
        self.assertFalse(list((self.home/'backups').glob('*')))
