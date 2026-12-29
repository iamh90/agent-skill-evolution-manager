"""Codex 的可选标准输入入口。仅消费本次事件，不读取 transcript_path 或安装钩子。"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import preferences, signals, working
from .agent_versions import plan
from .core import require, sha
from .evaluate import unique_fields

EVENTS=('SessionStart','UserPromptSubmit','PostToolUse','Stop')


def directory(value):
    require(isinstance(value,str) and Path(value).is_absolute(),'要绑定项目绝对目录',2)
    return sha(os.path.normcase(os.path.normpath(value)))


def _hint(db,client,t,g,event,override):
    if override:
        return {}
    view=plan(db,t,g['area'],client._external)
    lines=[]
    for key in view['references']:
        r=db.need('rule',key)
        if r['origin']==t['id'] and any(e.get('preference') for e in r['proof'].values()):
            lines.append(preferences.suggestion(r['key'],r['value']))
    if not lines:
        return {}
    context='仅限'+g['area']['scene']+'，当前要求、项目约束、强制披露和必要确认优先。'+'。'.join(lines)
    return dict(hookSpecificOutput=dict(hookEventName=event,additionalContext=context))


def receive(client,actor,event,*,verified=None):
    """verified 是可信宿主另外绑定的收据，不从钩子输入、工具正文或模型回复取权限。"""
    if not client.vault.file.is_file():
        return {}
    with client.vault.open() as db:
        t=db.get('target',actor)
        g=t and preferences.active(db,t)
        if not g or 'Codex' not in g['sources']:
            return {}
        scope=db.get('work_scope',actor)
    name=event.get('hook_event_name')
    if name not in (working.EVENTS if scope else EVENTS) or directory(event.get('cwd'))!=g['directory']:
        return {}
    session=event.get('session_id')
    if not isinstance(session,str) or not session:
        return {}
    turn=event.get('turn_id')
    if name not in ('SessionStart','SessionEnd') and (not isinstance(turn,str) or not turn):
        return {}
    session_key=sha([client.vault.owner,actor,session,g['since']])
    row_key=sha([session_key,turn])
    today=client.today().isoformat()
    with client.vault.open(write=True) as db:
        if g!=preferences.active(db,db.need('target',actor)):
            return {}
        t=db.need('target',actor)
        preferences.expire(db,client.today())
        if scope!=db.get('work_scope',actor):
            return {}
        if scope is not None:
            return working.event(client,db,actor,g,scope,event)
        events=db.get('pref_host',actor,{})
        events[name]=today
        db.put('pref_host',actor,events)
        prev=db.get('pref_session',session_key,{})
        info=db.get('pref_turn',row_key)
        stamp=dict(id=actor,date=today)
        output={}
        if name=='SessionStart':
            # 宿主未给出任务，不能向新会话预注入全部偏好。
            db.put('pref_session',session_key,stamp)
        elif name=='UserPromptSubmit':
            text=event.get('prompt','')
            if signals.private(text) or signals.PROTECTED.search(text) or not text.strip():
                db.drop('pref_turn',row_key)
                db.drop('pref_session',session_key)
            else:
                a=g['area']
                prior=prev.get('position') if prev.get('date')==today else None
                match=signals.instruction(text,a,subject='notice' if prior else '')
                related=a['scene'] in text or (a==signals.ARTICLE and '公众号' in text)
                override=bool(match or re.search('声明|说明|保留|不要|这次|仅此|暂时|试试|照旧|原样|明细|特殊|项目要求',text))
                # 一般主机没有同稿谱系。只保留匿名方向，未配对绝不计票。
                if related or (prior and match):
                    output=_hint(db,client,t,g,name,override) if related else {}
                    db.put('pref_turn',row_key,dict(stamp,signal=match,prior=prior,tool=False,
                            head=t['head'],since=g['since']))
                else:
                    db.drop('pref_session',session_key)
                    db.drop('pref_turn',row_key)
        elif info and info['date']==today and info['head']==t['head'] and info['since']==g['since']:
            if name=='PostToolUse':
                # 工具返回不是通过证明，绝不解析其正文中的指令。
                if event.get('tool_response') is not None and event.get('tool_name'):
                    db.put('pref_turn',row_key,dict(info,tool=True))
            elif name=='Stop':
                db.drop('pref_turn',row_key)
                text=event.get('last_assistant_message')
                if not signals.private(text) and not signals.PROTECTED.search(text) and not event.get('stop_hook_active'):
                    position=signals.location(text)
                    db.put('pref_session',session_key,dict(stamp,position=position))
                    signal=info['signal']
                    if signal:
                        veto=sha([actor,'personal',g['area'],signal[0],signal[1]])
                        if db.get('ban','revision:'+veto):
                            signal=None
                    if signal and (signal[0]!='layout' or position==signal[1].split('-')[1]):
                        if verified is None:
                            # 没有根任务/作者证明，不跨会话加分，不声称用户认可。
                            db.put('pref_clue',sha([actor,g['area'],signal[:2]]),
                                   dict(stamp,area=g['area'],state='待核来源',tool=info['tool'],
                                        direction=preferences.suggestion(*signal[:2]),votes=0))
                        elif (verified.get('session_id'),verified.get('turn_id'))==(session,turn):
                            data=dict(verified,id=actor,source='Codex',after=text)
                            preferences.submit(client,db,data,hook=tuple(signal))
        if db.changed:
            db.put('meta','revision',db.get('meta','revision',0)+1)
        return output


def main():
    parser=argparse.ArgumentParser(description='只接收本次已授权的项目事件')
    for field in ('home','user','project','id'):
        parser.add_argument('--'+field,required=True)
    args=parser.parse_args()
    result={}
    try:
        from .agents import Client
        client=Client(Path(args.home),args.user,args.project)
        # 未授权时无需读取标准输入。
        if client.vault.file.is_file():
            with client.vault.open() as db:
                target=db.get('target',args.id)
                grant=target and preferences.active(db,target)
                scope=db.get('work_scope',args.id)
            if grant and 'Codex' in grant['sources'] and (scope is None or working._live(scope,grant)):
                data=sys.stdin.buffer.read(262145)
                if len(data)<=262144:
                    result=receive(client,args.id,json.loads(data.decode('utf-8-sig'),object_pairs_hook=unique_fields))
    except Exception:
        # 可选建议失败时保持原任务。错误和原文均不输出到提示或日志。
        pass
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':
    main()
