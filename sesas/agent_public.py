"""公共改进仅接收预设的故障类别，不接收用户文本或任务内容。"""
from .core import require,sha
from .agent_store import Vault
from .agent_policy import example, profile, replay
from .agent_learning import ACTIVE
from datetime import date
from .evaluate import meter_change,check_cost,budget_for,followup_for

# 各类别的修复是开发者可审阅、可版本化的本地结果检查。
CATALOG={'empty':'nonempty','duplicates':'unique','numbering':'numbered'}


class Developer:
    """可信开发者端。由宿主保管，不暴露给模型、调用者或第三方服务。"""
    def __init__(self, home):
        self.vault=Vault(home,'developer','shared',community=True)

    def _counts(self,db,issue):
        votes=sorted(k for k,row in db.rows('votes') if row['issue']==issue)
        return len(votes),sha(votes)

    def live(self,key):
        with self.vault.open() as db:
            release=db.get('publication',key)
            if not release or db.get('meta','active')!=key or db.get('withdrawn',key):
                return None
            count,_=self._counts(db,release['issue'])
            if count<2:
                return None
            return release['check']

    def request(self,action,payload=None,*,apply=False,digest=''):
        p={} if payload is None else payload
        require(type(p) is dict and type(apply) is bool,'开发者参数无效',2)
        if action=='summary':
            require(not apply and not p,'摘要只读',2)
            with self.vault.open() as db:
                current=db.get('meta','active')
                return dict(active=current,comparison=db.get('assessment',current) if current else None,
                        followup=followup_for(db,'public',current) if current else None,
                        limits=budget_for(db,'public'),issues={issue:n for issue in CATALOG
                        if (n:=self._counts(db,issue)[0])>=2})
        def run(db):
            if action in ('budget','measure'):
                return meter_change(db,action,p)
            current=db.get('meta','active')
            if action=='retire':
                require(current and current==p['release'],'版本已变化')
                db.put('withdrawn',current,True)
                db.drop('meta','active')
                return dict(id=current,status='revoked')
            if action=='rollback':
                old=db.need('publication',p['release'])
                require(current!=p['release'] and not db.get('withdrawn',p['release']),
                        '已在使用或已撤回的版本不可恢复')
                issue=old['issue']
            else:
                require(action in ('propose','publish'),'开发者操作无效',2)
                issue=p['issue']
            require(issue in CATALOG,'只接受预设的公共问题',2)
            count,group=self._counts(db,issue)
            require(count>=2,'不同用户的有效同意和问题依据不足',3)
            candidate=sha([issue,group,current,CATALOG[issue]])
            proposal=dict(issue=issue,check=CATALOG[issue],group=group,previous=current)
            if action=='propose':
                db.put('suggestion',candidate,proposal)
                return dict(id=candidate,issue=issue,users=count,change=proposal['check'])
            if action=='publish':
                require(p['proposal']==candidate and db.need('suggestion',candidate)==proposal,
                        '贡献、候选或公共版本已变化，需重新归纳',3)
            require(p.get('reviewed') is True and p.get('release_allowed') is True,
                    '须经开发者审核并明确允许本机发布',3)
            old_checks=[] if not current else db.need('publication',current)['tests']
            require(type(p['tests']) is list,'需要合成用例列表',2)
            if action=='rollback':
                # 恢复不得丢掉原版的必验项，也不得遗漏当前仍然有效的断言。
                old_checks=old_checks+[row for row in old['tests'] if row not in old_checks]
            tests=old_checks+list(p['tests'])
            require(0<len(tests)<=60,'公共评测清单无效',2)
            area=dict(domain='公共',ability='校验',scene='输出')
            target=profile(dict(id='public',kind='agent',name='public',platform='local',access='result',areas=[area]))
            cases=[]
            for row in tests:
                require(set(row)=={'family','input','accepted'} and type(row['accepted']) is bool,
                        '仅使用开发者编写的正反合成用例',2)
                cases.append(example(dict(id='public',family=row['family'],area=area,input=row['input'],
                                          expect={'accepted':row['accepted']}),target))
            require({r['accepted'] for r in tests}=={True,False}
                    and len({r['family'] for r in tests})==len(tests)
                    and len({r['input'] for r in tests})==len(tests),'需要独立的正反行为组',5)
            base={'check':db.need('publication',current)['check']} if current else {}
            result=replay(target,({'base':base},[]),({'base':{'check':proposal['check']}},[]),cases,
                          improvement=action=='publish',db=db)
            require(result['passed'],'公共候选未通过逐项新旧行为对照',5)
            cost=result['comparison']
            if action=='publish' and (cost['blockers'] or cost['review'] and p.get('review_digest')!=cost['review_digest']):
                if apply:
                    check_cost(cost)
                return dict(status='blocked' if cost['blockers'] else 'review',test=result,issue=issue)
            version=sha([candidate,tests,db.get('meta','revision')])
            db.put('publication',version,dict(proposal,tests=tests))
            db.put('assessment',version,cost)
            db.put('meta','active',version)
            return dict(id=version,issue=issue,users=count,test=result,previous=current)
        return self.vault.change(action,p,run,apply,digest)

    def participation(self,client,action,p,apply,digest):
        user=client.vault.subject
        require(action in ('consent','contribute','rescind'),'共享操作无效',2)
        def run(db):
            if action=='consent':
                require(p=={'allow':True} and p['allow'] is True,'必须单独明确同意共享匿名问题',3)
                require(not db.get('consent',user),'已授权，请勿重复提交',3)
                with client.vault.open() as local:
                    db.put('consent',user,dict(owner=client.vault.owner,
                          since=local.get('meta','revision',0),generation=db.get('meta','revision',0)))
                return dict(status='granted')
            consent=db.need('consent',user)
            if action=='rescind':
                require(not p,'撤回无须提供用户文本',2)
                db.drop('consent',user)
                removed=[]
                for issue in CATALOG:
                    k=sha([user,issue,consent['generation']])
                    if db.get('votes',k):
                        db.drop('votes',k)
                        removed.append(issue)
                for kind in ('suggestion','publication'):
                    for k,item in list(db.rows(kind)):
                        if item['issue'] in removed:
                            if kind=='suggestion':
                                db.drop(kind,k)
                            else:
                                db.put('withdrawn',k,True)
                                if db.get('meta','active')==k:
                                    db.drop('meta','active')
                return dict(status='revoked',count=len(removed))
            require(set(p)=={'receipt','issue'} and p['issue'] in CATALOG,'公共贡献只接受授权的故障类别',3)
            with client.vault.open() as local:
                rec=local.need('receipt',p['receipt'])
                target=local.need('target',rec['id'])
                require(consent['owner']==client.vault.owner and rec['revision']>consent['since']
                        and 0<=(client.today()-date.fromisoformat(rec['date'])).days<=2
                        and rec['generation']==target['generation'] and target['mode'] in ACTIVE
                        and target['share'] and not rec['success'] and rec.get('issue')==p['issue'],
                        '仅接受本人授权后的实际失败，禁止追补或推测',3)
            k=sha([user,p['issue'],consent['generation']])
            db.put('votes',k,dict(issue=p['issue']))
            return dict(status='contributed',issue=p['issue'])
        return self.vault.change(action,p,run,apply,digest)
