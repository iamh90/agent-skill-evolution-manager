"""排队的个人纠正不能因周末关机或换机而无声丢失。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *

class QueueSafety(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.event=dict(session_id='home',turn_id='first',hook_event_name='UserPromptSubmit',prompt='$demo 记住：density=compact')
        self.zip=self.root/'backup.zip'
        self.spool=self.home/'spool'

    def enqueue(self,old=True,**changes):
        capture(self.home,dict(self.event,**changes))
        packet=next(self.spool.glob('*.json'))
        if old:
            then=time.time()-6*86400
            os.utime(packet,(then,then))
        return packet

    def cli(self,*args):
        with patch.object(sys,'argv',['run.py','--home',str(self.home),'--json',*args]):
            return execute(parse())

    def test_C223_after_long_shutdown(self):
        path=self.enqueue()
        q=self.cli('queue')
        self.assertTrue(path.exists())
        self.assertEqual((q['queued_signals'],q['delayed_signals']),(1,1))
        self.assertNotIn('compact',pack(q))
        result=self.cli('queue','--apply')
        self.assertEqual(result['processed_packets'],1)
        self.assertFalse(path.exists())
        self.assertFalse(rule_list(self.s))
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        self.assertTrue(rule_list(self.s)[0]['signals'][0]['delayed'])
        self.assertFalse(selected(self.s,self.i,True))

    def test_C224_old_neutral_marker_expired(self):
        marker=self.enqueue(prompt='$demo 普通请求')
        self.assertEqual(queue_status(self.s)['queued_markers'],1)
        queue(self.s,True)
        self.assertFalse(marker.exists())
        self.assertFalse(self.s.sql('select * from events').fetchall())

    def test_C225_no_implicit_upgrade_or_network(self):
        self.enqueue(False)
        policy(self.s,[self.i],'auto','auto',True)
        with patch('skillevo.host.batch',side_effect=AssertionError('不得升级')),patch('skillevo.host.learn',side_effect=AssertionError('不得学习')):
            queue(self.s,True)
        self.assertFalse(rule_list(self.s))
        self.assertEqual(learn(self.s)[0]['kind'],'待审核纠正')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C226_disabled_interval_still_takes_priority(self):
        for level in ('off','observe'):
            self.enqueue(turn_id=level)
            policy(self.s,[self.i],level,'off',True)
            policy(self.s,[self.i],'review','off',True)
            queue(self.s,True)
        self.assertFalse(self.s.sql('select * from events').fetchall())
        self.assertFalse(learn(self.s))

    def test_C227_export_refuses_pending_explicit_event(self):
        path=self.enqueue()
        for flags in ([],['--apply']):
            with self.assertRaisesRegex(Block,'queue'):
                self.cli('export',str(self.zip),*flags)
        self.assertTrue(path.exists())
        self.assertFalse(self.zip.exists())
        self.cli('queue','--apply')
        self.cli('export',str(self.zip),'--apply')
        copy=self.root/'copy'
        q=restore(copy,self.zip,current=self.home)
        restore(copy,self.zip,True,q['digest'],current=self.home)
        with contextlib.closing(Store(copy,True)) as db:
            self.assertEqual(list(map(list,db.sql('select * from events'))),list(map(list,self.s.sql('select * from events'))))

    def test_C228_late_event_after_snapshot(self):
        from skillevo import archive
        original=archive.read_archive
        def changed(z):
            self.enqueue()
            return original(z)
        with patch.object(archive,'read_archive',side_effect=changed),self.assertRaisesRegex(Block,'queue'):
            export(self.s,self.zip)
        self.assertFalse(self.zip.exists())
        self.assertEqual(queue_status(self.s)['queued_signals'],1)

    def test_C229_pending_or_unlearned_not_lost_to_restore(self):
        export(self.s,self.zip)
        self.enqueue(False)
        copy=self.root/'copy'
        with self.assertRaisesRegex(Block,'queue'):
            restore(copy,self.zip,current=self.home)
        drain(self.s)
        with self.assertRaisesRegex(Block,'治理'):
            restore(copy,self.zip,current=self.home)
        self.assertFalse(copy.exists())

    def test_C230_duplicate_late_input_cannot_promote(self):
        self.enqueue()
        drain(self.s)
        self.enqueue(False)
        drain(self.s)
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        self.assertEqual(len(rule_list(self.s)[0]['evidence']),1)

    def test_C231_queue_and_worker_share_lock(self):
        item=self.enqueue()
        with lock(self.s,'worker'),self.assertRaisesRegex(Block,'已有任务'):
            queue(self.s,True)
        self.assertTrue(item.exists())
        self.assertFalse(rule_list(self.s))

    def test_C232_corrupt_packet_not_silently_exported(self):
        item=self.enqueue()
        item.write_bytes(b'broken')
        self.assertEqual(queue_status(self.s)['invalid_packets'],1)
        with self.assertRaisesRegex(Block,'queue'):
            export(self.s,self.zip)
        queue(self.s,True)
        self.assertEqual(len(list(self.spool.glob('*.invalid-*'))),1)
        self.assertFalse(learn(self.s))
        export(self.s,self.zip)
        self.assertTrue(self.zip.exists())

    def expire_summaries(self):
        with self.s.db:
            self.s.sql("update jobs set stamp=0 where id like 'hook:%'")

    def test_C245_old_summary_expired_dispute_held(self):
        self.enqueue(False)
        queue(self.s,True)
        old=learn(self.s)[0]
        decision(self.s,old['id'],'selected')
        self.expire_summaries()
        self.enqueue(False,prompt='$demo 记住：density=wide')
        queue(self.s,True)
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))
        self.assertEqual(self.s.sql('select state from rules where id=?',old['id']).fetchone()[0],'disputed')
        self.assertEqual(sorted(r[0] for r in self.s.sql('select kind from events')),['disputed','unknown'])

    def test_C246_expired_summary_exact_replay_is_idempotent(self):
        self.enqueue(False)
        drain(self.s)
        before=learn(self.s)[0]
        self.expire_summaries()
        self.enqueue(False)
        drain(self.s)
        self.assertFalse(learn(self.s))
        self.assertEqual(selected(self.s,self.i,True),[before])
        self.assertEqual(self.s.sql('select count(*) from events').fetchone()[0],1)
