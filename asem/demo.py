from .host import *
from .report import report,write_report


FIELDS=('结论','任务','负责人','截止时间')
FORMAT='、'.join(FIELDS)

def minutes(body,meeting):
    """离线样例仅按技能文件里的格式排列已知字段，不推断会议信息。"""
    if dict(facts(body)).get('纪要格式')==FORMAT:
        return {field:meeting.get(field) or '待确认' for field in FIELDS}
    return meeting['原文']

def practice(s,i):
    require(feedback(s,i,'试排','temporary','这次把参会人放在最前面')['status']=='temporary'
            and not learn(s),'临时要求进入了学习')
    for task in ('排期会','预算会','复盘会'):
        result=feedback(s,i,task,'correction','纪要格式='+FORMAT,'project_skill',
                        cause='缺失',stage='用户认可')
        require(result['status']=='recorded' and not result['remember'],'反馈来源不符')
        proposals=learn(s)
        if task!='复盘会':
            require(not proposals,'不足三个独立任务就提出了建议')
    require(len(proposals)==1 and proposals[0]['verified']==3
            and len(proposals[0]['evidence'])==3,'应只提出一项有三条独立依据的建议')
    return proposals[0]

def demo(dest):
    with tempfile.TemporaryDirectory(prefix='asem-') as tmp:
        root=Path(tmp).resolve()
        with contextlib.closing(Store(root/'state')) as s:
            (s.home/'sandbox').touch()
            repos={}
            def commit(name,body):
                repo=root/name
                if not repo.exists():
                    repo.mkdir()
                    git(repo,'init','--template=','.')
                raw=('---\nname: '+name+'\ndescription: 离线演示\n---\n'+body+'\n').encode()
                (repo/'SKILL.md').write_bytes(raw)
                git(repo,'add','SKILL.md')
                git(repo,'-c','user.name=demo','-c','user.email=demo@example.invalid','commit','-qm','demo')
                return git(repo,'rev-parse','HEAD').decode().strip(),raw
            for name,body in [('会议纪要','版本=1'),('日历提醒','渠道=日历')]:
                ref,raw=commit(name,body)
                live=root/'skills'/name
                live.mkdir(parents=True)
                (live/'SKILL.md').write_bytes(raw)
                args=s,live,str(root/name),ref,'演示项目'
                q=adopt(*args,apply=True,confirm=adopt(*args)['digest'])
                repos[name]=q['id']
            a,b=repos.values()
            policy(s,[a,b],'review','review',True)

            def active(i):
                return (Path(instance(s,i)['path'])/'SKILL.md').read_text(encoding='utf-8-sig')

            def apply_one(q):
                approve(s,q['proposal'],q['digest'])
                publish(s,[q['proposal']])

            original=active(a)
            rule=practice(s,a)
            decision(s,rule['id'],'selected')
            check=case_add(s,a,dict(family='纪要字段与顺序',split='train',kind='option',
                                    key='纪要格式',expected=FORMAT))
            case_add(s,a,dict(family='临时要求不沿用',split='holdout',kind='absent',key='参会人',expected=True))
            q=stage(s,a,selected(s,a),False)
            require(active(a)==original,'批准前不应写入技能')
            # 用独立样本试跑候选。会议未定的事项不得生成具体人名或时间。
            draft=proposal(s,q['proposal'])['new']
            sample=load(s,draft['D'])['SKILL.md'][0].decode('utf-8-sig')
            pending=minutes(sample,{'原文':'周报安排待定','结论':'改发周报','任务':'整理周报'})
            require(pending==dict(结论='改发周报',任务='整理周报',负责人='待确认',截止时间='待确认'),
                    '不得猜测缺失的人名和时间')
            apply_one(q)
            require(active(a)==sample,'已写入的版本与试跑版本不同')
            meeting=dict(原文='会上讨论了活动报名安排。大家决定周五开放报名，由小林在周四 17:00 前发布报名链接。',
                         结论='周五开放报名',任务='发布报名链接',负责人='小林',截止时间='周四 17:00')
            prior=minutes(original,meeting)
            result=minutes(active(a),meeting)
            require(prior==meeting['原文'] and list(result)==list(FIELDS)
                    and all(result[k]==meeting[k] for k in FIELDS),'新会议未按确认的格式输出')
            steps=['离线模拟使用虚构会议和反馈，不调用模型。单次调整未保留',
                   '前两个独立任务没有产生建议，第三次确认后才提出一项建议',
                   '缺失的负责人和截止时间均为待确认。回归通过并模拟批准后才写入',
                   '第四场会议按原格式输出 · '+prior,
                   '第四场会议无需重提格式 · '+'、'.join(f'{k}为{v}' for k,v in result.items())]

            feedback(s,b,'提醒设置','correction','提前十分钟提醒',remember=True)
            for r in learn(s):
                decision(s,r['id'],'selected')
            case_add(s,b,dict(family='隔离',split='holdout',kind='absent',key='纪要格式',expected=True))
            case_add(s,b,dict(family='提前提醒',split='train',kind='contains',key='提前十分钟提醒',expected=True))
            apply_one(stage(s,b,selected(s,b),False))
            before=instance(s,a)['active']
            first=sha(release(s,a))
            case_add(s,a,dict(family='作者标题',split='holdout',kind='option',key='标题',expected='活动安排'))
            for n in (2,3):
                commit('会议纪要',f'版本={n}\n标题=活动安排')
                apply_one(stage(s,a,selected(s,a)))
                require(dict(facts(active(a)))['版本']==str(n) and minutes(active(a),meeting)==result,
                        '更新后纪要格式发生变化')
                require(stage(s,a)['status']=='no_change','重复更新')
                steps.append(f'第 {n} 版保留了作者的标题和个人格式，重复同步无变化')
            kept=instance(s,a)['active']
            prior_reminder=instance(s,b)['active']
            conflict='版本=4\n标题=活动安排\n纪要格式=段落'
            commit('会议纪要',conflict)
            commit('日历提醒','渠道=日历\n时区=本地')
            results=batch(s,[a,b],worker=True)
            require('语义冲突' in results[0].get('reason','') and minutes(conflict,meeting)==prior
                    and results[0]['impact']['failed_cases']==[{'case':check}],'应拦截改回段落的更新')
            apply_one(results[1])
            updated=instance(s,b)['active']
            require(instance(s,a)['active']==kept and minutes(active(a),meeting)==result
                    and updated!=prior_reminder,'两个技能的更新未正确隔离')
            body=active(b)
            require('时区=本地' in body and '提前十分钟提醒' in body and '纪要格式' not in body,
                    '提醒规则未正确合并')
            steps.append('会议纪要保留个人格式，日历提醒独立更新成功')
            generated=report(s,True,meeting=(prior,result))
            publish(s,rollback={a:before})
            after=sha(release(s,a))
            require(after==first and minutes(active(a),meeting)==result,'回滚校验失败')
            require(instance(s,b)['active']==updated and active(b)==body,'纪要回滚不应改变日历提醒')
            steps.append('纪要已回滚到首次采用个人格式的版本，前后摘要一致。日历提醒仍是新版，报告显示回滚前的状态')
            dest=Path(dest)/'reports'/('demo-'+uid()[:8]+'.html')
            dest=write_report(dest,Path(generated['path']).read_bytes())
            return dict(steps=steps,before=first,after=after,report=str(dest),cleanup='临时仓库已自动清理，报告可单独删除')
