"""Prepare a report showing real state transitions for visual checks. Synthetic directories only."""
import sys,tempfile,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.host import *
from skillevo.report import report

def render_states():
    with tempfile.TemporaryDirectory(prefix='sem-report-') as tmp,contextlib.closing(Store(Path(tmp)/'state')) as s:
        root=s.home.parent
        (s.home/'sandbox').touch()
        for name,mode in [('长文分段与双语对照校对工具','review'),('图表检查','failed'),('时间换算','approved'),
                          ('录音整理','observe'),('图片导出','active'),('便签整理','rollback'),('表格预览','off')]:
            live=root/'skills'/name
            live.mkdir(parents=True)
            (live/'SKILL.md').write_text(f'---\nname: {name}\ndescription: offline\n---\nformat=text\n',encoding='utf8')
            i=adopt(s,live,apply=True,confirm=adopt(s,live)['digest'])['id']
            before=instance(s,i)['active']
            if mode in ('observe','off'):
                policy(s,[i],mode,'off',True)
                continue
            policy(s,[i],'review','off',True)
            feedback(s,i,'first','correction','size=small')
            decision(s,learn(s)[0]['id'],'selected')
            case_add(s,i,dict(family='格式',kind='option',key='size',split='train',expected='large' if mode=='failed' else 'small'))
            item=batch(s,[i])[0]
            if mode in ('active','approved','rollback'):
                approve(s,item['proposal'],item['digest'])
                if mode!='approved':
                    publish(s,[item['proposal']])
                if mode=='rollback':
                    publish(s,rollback={i:before})
        res=report(s,True)
        assert res['count']==7
        return Path(res['path']).read_bytes()

if __name__=='__main__':
    path=ROOT/'docs'/'preview'/'review-fixtures.html'
    data=render_states()
    assert all(x.encode() in data for x in ('待审阅','需核对','已更新','已回滚','待发布','观察中','已关闭'))
    atomic(path,data)
    print('7/7',sha(data))
