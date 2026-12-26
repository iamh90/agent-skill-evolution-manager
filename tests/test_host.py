from test_release import Managed
from skillevo.host import *

class Host(Managed):
    def test_A23(self):
        s=self.db
        i=self.bind()
        root=self.root/'codex'
        root.mkdir()
        cfg=root/'hooks.json'
        cfg.write_text('{"hooks":{"Stop":[{"hooks":[]}]}}')
        for op in ('install','install','remove'):
            seal=hooks(self.home,root,op)['digest']
            hooks(self.home,root,op,True,seal)
            self.assertFalse(hooks(self.home,root,op)['events'])
        self.assertEqual(json.loads(cfg.read_bytes()),{'hooks':{'Stop':[{'hooks':[]}]}})
        e=dict(session_id='one',turn_id='turn',hook_event_name='UserPromptSubmit',prompt='$demo 记住：默认中文')
        capture(self.home,dict(e,internal=True))
        self.assertFalse(drain(s))
        capture(self.home,dict(e,hook_event_name='Stop'))
        capture(self.home,e)
        capture(self.home,e)
        drain(s)
        self.assertEqual(learn(s)[0]['targets'],[i])
        self.assertFalse(learn(s))
    def test_A24_A27_A28(self):
        i=self.bind()
        with lock(self.db,i),self.assertRaises(Block):
            with lock(self.db,i):
                pass
        self.assertIn('worker',schedule(self.home)['args'])
        (self.home/'sandbox').touch()
        with self.assertRaises(Block):
            writable(self.db,self.repo)
        self.live.rename(self.live.with_name('moved'))
        self.assertEqual(batch(self.db,[i],True)[0]['status'],'blocked')
