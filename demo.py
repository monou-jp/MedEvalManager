# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
from datetime import timedelta

def seed(c,today):
    def day(n):
        return (today+timedelta(days=n)).isoformat()
    c.execute("INSERT INTO users(name,dept,admin,pw) SELECT 'nurse','看護部',0,pw FROM users")
    c.execute("INSERT INTO cycles VALUES(1,'青葉記念病院　受審準備','一般病院（架空）','院内サンプル版',?)",(day(86),))
    data=[('院内規程の改訂と周知','総務課',4),('救急カートの定数点検','薬剤部',3),
          ('転倒防止の取り組み','看護部',2),('院内研修の受講記録','医療安全室',4),
          ('外来での本人確認','看護部',1),('診療録の記載点検','診療情報管理室',0),
          ('職員健診の受診確認','総務課',2),('インシデントの振り返り','医療安全室',4),
          ('病棟配置薬の期限確認','薬剤部',4),('夜勤帯の申し送り','看護部',4),
          ('委託業務の定期評価','総務課',1),('退院時記録の完成状況','診療情報管理室',4)]
    for i,(title,dept,state) in enumerate(data,1):
        c.execute("""INSERT INTO items(id,cid,code,title,dept,sub,due,prev,grade,state,reason)
          VALUES(?,1,?,?,?,?,?,?,?,?,?)""",(i,f'A-{i:02}',title,dept,'看護部' if i==2 else '',day(-2 if i in [2,5] else i+2),'B','A' if state>=2 else '',state,'毎月の確認結果を委員会で共有しています。' if state>=2 else ''))
        if state>=2:
            c.execute("INSERT INTO docs(iid,title,filename,body) VALUES(?,?,?,?)",(i,'月次点検記録（見本）','sample.txt',(title+'：架空の記録です。').encode('utf-8-sig')))
    c.execute("INSERT INTO actions(iid,category,note,owner,due) VALUES(2,'模擬審査','救急カートの点検記録を全病棟で統一する','薬剤部',?)",(day(7),))
    c.execute("INSERT INTO logs(at,actor,iid,event) VALUES(?,'admin',2,'差戻し・再開　統一後の記録を添付してください。')",(day(-3),))
    c.execute("INSERT INTO notices(iid,message,at) VALUES(5,'点検資料の提出をお願いします。',?)",(day(-1),))
