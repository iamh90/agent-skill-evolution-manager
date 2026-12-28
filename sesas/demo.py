from .host import *
from .report import report,write_report


FORMAT='先说结论，尽量简短'
SHORT='帮我总结一下。'
FULL='帮我总结一下，'+FORMAT+'。'
DETAIL='这次请保留原文。'

def summarize(body,request,notice):
    """离线示例只选择已标明的句子，不调用模型，也不推断原文没有的结论。"""
    background,conclusion=notice
    if request==DETAIL:
        return background+conclusion
    require(request in (SHORT,FULL),'未知演示请求')
    if request==FULL or dict(facts(body)).get('摘要偏好')==FORMAT:
        return conclusion or '结论待确认。'
    return background+conclusion

def practice(s,i):
    require(feedback(s,i,'临时调整','temporary',DETAIL)['status']=='temporary'
            and not learn(s),'临时要求进入了学习')
    for count,task in enumerate(('邮件','公告','周报'),1):
        result=feedback(s,i,task,'correction','摘要偏好='+FORMAT,'project_skill',
                        cause='缺失',stage='用户认可')
        require(result['status']=='recorded' and not result['remember'],'反馈来源不符')
        proposals=learn(s)
        if count<3:
            require(not proposals,'不足三个独立任务就提出了建议')
    require(len(proposals)==1 and proposals[0]['verified']==3
            and len(proposals[0]['evidence'])==3,'应只提出一项有三条独立依据的建议')
    return proposals[0]

def demo(dest):
    with tempfile.TemporaryDirectory(prefix='sesas-') as tmp:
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
            for name,body in [('文本总结','版本=1'),('日历提醒','渠道=日历')]:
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
            check=case_add(s,a,dict(family='简短结论',split='train',kind='option',
                                    key='摘要偏好',expected=FORMAT))
            case_add(s,a,dict(family='临时要求不沿用',split='holdout',kind='absent',key='保留原文',expected=True))
            q=stage(s,a,selected(s,a),False)
            require(active(a)==original,'批准前不应写入技能')
            draft=proposal(s,q['proposal'])['new']
            sample=load(s,draft['D'])['SKILL.md'][0].decode('utf-8-sig')
            trial=('系统升级已完成。','现在可以登录。')
            require(summarize(sample,SHORT,trial)==trial[1]
                    and summarize(sample,DETAIL,trial)==''.join(trial)
                    and summarize(sample,SHORT,('方案仍在讨论。',''))=='结论待确认。',
                    '应先给简短结论，尊重临时要求，不编造未定事项')
            apply_one(q)
            require(active(a)==sample,'已写入的版本与试跑版本不同')

            # 用未参与学习和试跑的新通知对照，排除短指令原本就有效的情况。
            notice=('因周六有雨，主办方调整了安排。','活动改到周日，地点不变。')
            prior=summarize(original,SHORT,notice)
            requested=summarize(original,FULL,notice)
            result=summarize(active(a),SHORT,notice)
            require(prior==''.join(notice) and prior!=result and requested==result==notice[1],
                    '采用后应能省略格式要求并保留相同结论')
            steps=['以前说“'+FULL+'”','现在说“'+SHORT+'”','两次的回答都是“'+result+'”',
                   '以前只用短指令会先讲背景 · '+prior,
                   '三个独立任务提供了模拟反馈。前两次没有产生建议，第三次才提出一项建议',
                   '临时要求未被保留。检查简短结论、原文请求和结论未定的情况，通过并模拟批准后才写入']

            feedback(s,b,'提醒设置','correction','提前十分钟提醒',remember=True)
            for r in learn(s):
                decision(s,r['id'],'selected')
            case_add(s,b,dict(family='隔离',split='holdout',kind='absent',key='摘要偏好',expected=True))
            case_add(s,b,dict(family='提前提醒',split='train',kind='contains',key='提前十分钟提醒',expected=True))
            apply_one(stage(s,b,selected(s,b),False))
            before=instance(s,a)['active']
            first=sha(release(s,a))
            case_add(s,a,dict(family='作者标题',split='holdout',kind='option',key='标题',expected='通知摘要'))
            for n in (2,3):
                commit('文本总结',f'版本={n}\n标题=通知摘要')
                apply_one(stage(s,a,selected(s,a)))
                require(dict(facts(active(a)))['版本']==str(n) and summarize(active(a),SHORT,notice)==result,
                        '更新后摘要偏好发生变化')
                require(stage(s,a)['status']=='no_change','重复更新')
                steps.append(f'第 {n} 版保留了作者的标题和简短结论，重复同步无变化')
            kept=instance(s,a)['active']
            prior_reminder=instance(s,b)['active']
            conflict='版本=4\n标题=通知摘要\n摘要偏好=先讲背景'
            commit('文本总结',conflict)
            commit('日历提醒','渠道=日历\n时区=本地')
            results=batch(s,[a,b],worker=True)
            require('语义冲突' in results[0].get('reason','') and summarize(conflict,SHORT,notice)==prior
                    and results[0]['impact']['failed_cases']==[{'case':check}],'应拦截要求先讲背景的更新')
            apply_one(results[1])
            updated=instance(s,b)['active']
            require(instance(s,a)['active']==kept and summarize(active(a),SHORT,notice)==result
                    and updated!=prior_reminder,'两个技能的更新未正确隔离')
            body=active(b)
            require('时区=本地' in body and '提前十分钟提醒' in body and '摘要偏好' not in body,
                    '提醒规则未正确合并')
            steps.append('文本总结保留简短结论，日历提醒独立更新成功')
            generated=report(s,True,summary=(FULL,SHORT,result))
            publish(s,rollback={a:before})
            after=sha(release(s,a))
            require(after==first and summarize(active(a),SHORT,notice)==result,'回滚校验失败')
            require(instance(s,b)['active']==updated and active(b)==body,'总结回滚不应改变日历提醒')
            steps.append('总结技能已回滚到首次采用简短结论的版本，前后摘要一致。日历提醒仍是新版，报告显示回滚前的状态')
            dest=Path(dest)/'reports'/('demo-'+uid()[:8]+'.html')
            dest=write_report(dest,Path(generated['path']).read_bytes())
            return dict(steps=steps,before=first,after=after,report=str(dest),cleanup='临时仓库已自动清理，报告可单独删除')
