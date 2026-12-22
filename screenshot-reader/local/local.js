/* ローカル版のつなぎ。index.html が使う window.claude の代わりに、PCのサーバーへつなぐ。 */
{
let box;
try{box=JSON.parse(localStorage.outbox||'[]')}catch{box=[]}
const keep=()=>{try{localStorage.outbox=JSON.stringify(box)}catch{}};
const call=async(url,opt)=>{let r;try{r=await fetch(url,opt)}catch{throw{code:'offline'}}
  const j=await r.json().catch(()=>({}));if(!r.ok)throw{code:j.code||'server_error'};return j};
/* 変更はいったん端末にためて送る。外出中など、PCにつながらない間も失わない */
let sending=null;
const flush=()=>sending=sending||(async()=>{while(box.length){const n=box.length;await call('/api/ops',{method:'POST',body:JSON.stringify(box.slice(0,n))});box.splice(0,n);keep()}})().finally(()=>sending=null);
const push=(op,path,data)=>{const last=box.at(-1);
  if(!sending&&op==='update'&&last?.op==='update'&&last.path===path)Object.assign(last.data,data);else box.push({op,path,data});
  keep();flush().catch(()=>{});return Promise.resolve()};
addEventListener('online',()=>flush().catch(()=>{}));setInterval(()=>box.length&&flush().catch(()=>{}),30000);
const col=(path,book)=>({where:(k,op,v)=>col(path,v),get:async()=>{await flush();
  const l=await call('/api/list?path='+encodeURIComponent(path)+(book?'&book='+encodeURIComponent(book):''));
  return{docs:l.map(d=>({id:d.id,data:()=>d.data}))}}});
const db={collection:p=>col(p),doc:p=>({set:d=>push('set',p,d),update:d=>push('update',p,d),delete:()=>push('delete',p)})};
const sample=async(_,{images})=>{const{text}=await call('/api/ocr',{method:'POST',body:images[0]});return{text:text||'(NOTEXT)',truncated:false}};
sample.limits=async()=>({images:{maxCount:1,maxSide:6000}});
const all={db,sample,user:{id:async()=>'local'}};
window.claude={use:async n=>all[n]||null};
}
