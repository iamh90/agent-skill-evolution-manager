"""离线验收。一次实际策略变更，读取同组用例的结果和计时。所有外部连接均禁用。"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo.agents import Client,local_text
from skillevo.core import pack,sha
from test_agents import A,case,enroll,teach,write


def run(folder):
    c=Client(folder/'库','演示','文档')
    initial=enroll(c)['version']
    # 模拟正常任务的两次独立使用，管理器不会为采集数据发起额外执行。
    source='完成\n附录'
    def task(key):
        return c.invoke('writer',key,A,source,local_text,capture=True)
    before=task('提出改进')
    rule=teach(c,before['receipt'],remember=True)['rule']
    for k in range(10):
        expected='结论'+str(k)
        case(c,family='文档'+str(k),input=expected+('\n补充说明' if k<2 else ''),
             expect={'output':expected})
    args=dict(id='writer',rule=rule)
    ready=c.request('enable',args)
    checked=c.request('enable',args,apply=True,digest=ready['digest'])
    offline=checked['test']['comparison']
    assert offline['before']['passed_count']==8 and offline['after']['passed_count']==10
    assert not offline['verified'] and offline['model_calls']==0
    after=task('采用后交付')
    def sample(row):
        return dict(task=sha('同一合成输入和核对标准'),conditions=sha('本机文本执行器和相同环境'),
                    passed=row['output']=='完成',elapsed_ms=row['elapsed_ms'],
                    input_tokens=row['input_tokens'],output_tokens=row['output_tokens'])
    result=write(c,'measure',id='writer',previous=initial,version=after['version'],authorized=True,
                 pairs=[dict(before=sample(before),after=sample(after))])
    post=result['followup']['usage']
    assert post['delta']['passed_count']==1 and post['delta']['tokens']==0
    assert c.request('history',dict(id='writer'))['items'][0]['followup']['usage']==post
    return dict(说明='本机合成样例，无模型调用。回放耗时为执行器累计值，任务耗时向上取整到毫秒。',
                同组回放={k:offline[k] for k in ('before','after','delta','model_calls')},
                实际调用={k:post[k] for k in ('before','after','delta')},
                输出变化=[before['output'],after['output']])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('请保留断言')
    with TemporaryDirectory() as tmp,patch('socket.socket.connect',side_effect=AssertionError('禁止联网')):
        print(pack(run(Path(tmp).resolve())))
