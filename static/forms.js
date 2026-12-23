/* SPDX-License-Identifier: AGPL-3.0-or-later */
'use strict';
(() => {
  // Only display preferences persist.
  const dirty = new Set();
  const track = e => {
    const f = e.target.form;
    if (f && f.method === 'post' && f.id !== 'batch' && !f.closest('nav') &&
        !f.querySelector('input[type=password]')) dirty.add(f);
  };
  document.addEventListener('input',track);
  document.addEventListener('change',track);
  window.addEventListener('beforeunload', e => {
    if (dirty.size) { e.preventDefault(); e.returnValue = true; }
  });
  document.addEventListener('submit',e => {
    const f=e.target;
    const others=[...dirty].some(form => form!==f);
    if (others && !window.confirm('別の入力欄に未保存の変更があります。変更を破棄して続けますか？')) {
      e.preventDefault();return;
    }
    if (f.dataset.confirm && !window.confirm(f.dataset.confirm)) {e.preventDefault();return;}
    if (f.id==='batch') {
      const n=document.querySelectorAll('input[name=chosen]:checked').length;
      if (!n) {e.preventDefault();window.alert('対象の項目を選択してください。');return;}
      if (!window.confirm(n+' 項目を一括変更しますか？')) {e.preventDefault();return;}
    }
    dirty.clear();
  });
  const all=document.querySelector('[data-select-all]');
  if(all) all.addEventListener('change',()=>{
    document.querySelectorAll('input[name=chosen]').forEach(c=>{c.checked=all.checked;});
  });
  const printButton=document.querySelector('[data-print]');
  if(printButton) {printButton.hidden=false; printButton.addEventListener('click',()=>window.print());}
})();

;(() => {
 const life=document.querySelector('input[name=op][value=life]')?.form;
 if(life){
   const fill=()=>{
     const node=document.querySelector('.asset[data-id="'+life.elements.did.value+'"]');
     const d=JSON.parse(node?.dataset.life||'{}');
     life.querySelectorAll('[data-field]').forEach(el=>el.value=d[el.dataset.field]??el.options?.[0]?.value??'');
   };
   life.elements.did.addEventListener('change',fill); fill();
   document.querySelectorAll('.fill-life').forEach(b=>b.addEventListener('click',()=>{
     life.elements.did.value=b.closest('article').dataset.id;fill();
     life.closest('details').open=true;life.scrollIntoView({block:'center'});
   }));
 }
 const lookup=document.getElementById('lookup');
 lookup?.addEventListener('input',()=>document.querySelectorAll('.asset').forEach(e=>e.hidden=!e.textContent.toLowerCase().includes(lookup.value.toLowerCase())));
 const root=document.documentElement;
 const setMode=()=>root.classList.toggle('dark',localStorage.getItem('med-dark')==='1');
 setMode();
 document.getElementById('theme')?.addEventListener('click',()=>{localStorage.setItem('med-dark',root.classList.contains('dark')?'0':'1');setMode()});
 const words={'受審状況':'Overview','ログイン →':'Sign in →','利用者名':'Username','パスワード':'Password','認証コード（設定時のみ）':'OTP if enabled','病院機能評価 受審管理':'Hospital accreditation','明暗':'Theme','ログアウト':'Sign out','パスワード変更':'Password','事務局設定':'Settings','運用管理':'Administration','切り替え':'Switch','改善台帳・事前点検':'Actions & checks','受審の管理':'Manage cycle','▥　準備工程表':'Schedule','期中確認・委員会・審査支援 →':'Midterm & survey →','評価要素・資料管理・相談・当日対応 →':'Criteria & evidence →','委員会報告・期中確認':'Committee & midterm review','領域別進捗':'Domain progress','評価基準の差分':'Compare versions','認定と期中提出':'Accreditation & due dates','番号':'Code','項目 / 主担当':'Item / Team','領域・大・中':'Hierarchy','認定時 → 現在':'Original → Current','改善状況':'Progress','記載漏れ':'Missing','準備課題':'Readiness','記録を追加・更新':'Add or edit','模擬審査報告':'Mock review','共通資料・鮮度':'Evidence library','評価の要素':'Elements','期中評価':'Midterm','部署間相談':'Discussion','追加資料・質問':'Requests','理解度テスト':'Quiz','資料の期限・確認':'Validity','共通資料に登録':'Publish to library','最新版を紐付け':'Link latest','院内AI下書き':'Local AI draft','保存':'Save','比較':'Compare','提出':'Submit','詳細':'Details','全件':'All','未着手':'Not started','作業中':'In progress','確認待ち':'Pending','差戻し':'Returned','完了':'Complete','当日閲覧':'Survey view','職員学習・想定問答':'Staff training','追加依頼・質問一覧':'Additional requests','項目へ戻る':'Back to item','認定・期中確認':'Midterm setup','質改善活動事例':'Improvement cases','審査日程':'Survey schedule','領域責任者':'Domain lead','年間活動・定期点検':'Annual plan','評価基準・機能種別':'Criteria & scope','期限付き代理承認':'Delegation','部署・利用者':'Staff','法人・施設比較':'Sites','通知の再送':'Mail retries','保存領域とセッション':'Storage & sessions','バックアップと復元':'Backup & recovery'};
 const original=new Map();
 document.querySelectorAll('h1,h2,h3,a,button,summary,label,th,em').forEach(e=>e.childNodes.forEach(n=>{if(n.nodeType===3 && Object.hasOwn(words,n.data.trim()))original.set(n,n.data)}));
 const translate=()=>{const en=localStorage.getItem('med-en')==='1';root.lang=en?'en':'ja'; original.forEach((v,n)=>n.data=en?words[v.trim()]:v)};
 translate();
 document.getElementById('lang')?.addEventListener('click',()=>{localStorage.setItem('med-en',root.lang==='en'?'0':'1');translate()});
})();

;(() => {
 const box=document.getElementById('pulse');
 if(!box)return;
 async function poll(){
   if(document.hidden)return;
   try{
     const r=await fetch(box.dataset.base+'/pulse',{redirect:'error',cache:'no-store'});
     if(!r.ok)return;
     const data=await r.json();
     const next=data.messages.filter(m=>m.message.startsWith('追加')).map(m=>{
       const a=document.createElement('a');
       a.href=box.dataset.base+'/item/'+m.iid;a.textContent='● '+m.code+' '+m.message+'　';return a;
     });
     box.replaceChildren(...next);
   }catch{}
 }
 poll();setInterval(poll,15000);
})();

;(() => {
 // Demo role menu: close when clicking elsewhere or pressing Escape.
 const menu=document.querySelector('.role-menu');
 if(!menu)return;
 document.addEventListener('click',e=>{if(menu.open&&!menu.contains(e.target))menu.open=false;});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus();}});
})();
