
document.title="研究者关注归因 · V2";
document.querySelector("h1").textContent="研究者关注归因 · V2";
$("intro").textContent=s.authors+" 位开发组研究者  /  "+s.posts+" 条帖子  /  "+s.units+" 个单元。以下各层独立去重，不能相加。点击下方条目查看作者原文。";
const block=el("div","");
$("tabs").before(block);
function fold(label){
 const details=el("details","");details.style.cssText="padding:10px 14px;border:1px solid #d4dfdb;border-radius:8px;background:white;margin:8px 0;overflow:auto";
 const title=el("summary",label);title.style.cssText="cursor:pointer;font-weight:600";details.append(title);block.append(details);return details
}
function table(root,head,rows){
 const t=el("table","");t.style.cssText="width:100%;text-align:left;border-collapse:collapse;font-size:13px";
 for(let [i,row] of [head,...rows].entries()){
  const tr=el("tr","");for(let c of row){const td=el(i?"td":"th","");td.style.cssText="padding:7px 8px;border-bottom:1px solid #edf1ed;vertical-align:top";td.append(c);tr.append(td)}t.append(tr)
 }
 root.append(t)
}
const dims={subsector:"技术方向",concept:"具体概念",entity:"具名实体"};
table(block,["统计层级","去重记录","对象数","≥ 2 人关注的对象","有记录的作者"],Object.entries(dims).map(([k,v])=>{let x=s.dimensions[k];return [v,x.rows,x.targets,x.multi,x.authors]}));
const shared=fold("跨作者关注　/　查看原帖");
const idx=new Map(d.events.map(x=>[x.event_id,x]));
const byFocus=new Map();
for(let f of d.focus){if(f.dimension==="subsector")continue;let a=byFocus.get(f.focus_id)||[];a.push(f);byFocus.set(f.focus_id,a)}
const rows=[];
for(let items of byFocus.values()){
 if(new Set(items.map(x=>x.researcher_id)).size<2)continue;
 for(let item of items){let e=idx.get(item.event_id);rows.push([item.label,link(e.url,"@"+item.handle+" ↗"),e.created_at.slice(0,10),e.evidence_quote])}
}
table(shared,["关注对象","研究者","UTC","作者原文"],rows);
const compare=fold("版本对比　/　开发回归用例");
compare.append(el("p","这批用例参与规则调试，不能据此估计独立准确率。短横线表示不计为焦点。"));
table(compare,["版本","对象及行为均匹配","正确焦点","漏掉焦点","误报","正确排除"],Object.entries(s.evaluated).map(([k,v])=>[k,v.exact+" / "+v.total,v.tp,v.fn,v.fp,v.tn]));
table(compare,["对象","类别","预期","V1","V2","原帖"],d.labels.map(x=>[x.name,kind[x.kind],x.action,x.v1,x.v2,link(x.url,"查看 ↗")]));
const allConcepts=fold("概念词表　/　"+d.registry.length+" 个概念，"+s.registry.active+" 个已确认");
allConcepts.append(el("p","候选可单独计数。出现多位作者后优先复核，未经确认不自动合并。"));
table(allConcepts,["标准概念","技术方向","原始标签","人数","对话","状态"],d.registry.map(x=>[x.name,x.sector+"/"+x.leaf,x.variants,x.authors,x.conversations,x.status]));
const suggested=fold("模型关系建议　/　"+d.links.length+" 对，未自动合并");
suggested.append(el("p","SAME 可能同义，CHILD 可能是右侧概念的子类，RELATED 表示相关。点击名称核查各自证据。"));
table(suggested,["左侧概念","关系建议","右侧概念"],d.links.slice().sort((a,b)=>b.relation.localeCompare(a.relation)).map(x=>[link(x.source_url,x.source+" ↗"),x.relation,link(x.target_url,x.target+" ↗")]));
block.append(el("small","下方按原始目标复核。同一对象的不同说法会在上方概念层归并。"));
