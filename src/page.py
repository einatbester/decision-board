"""Build index.html (one file, nothing loaded from the internet) from a saved run of the v2 story.

One set of data, three kinds of view: CTO (status and decisions only), program manager (everything, with next steps)
and contributor (own tasks, due dates, who is waiting). The address keeps the view, e.g. index.html#cto-3.
"""
import argparse
import json

from board import INITIATIVES, ROOT, decisions, dependencies

STORY = "story"

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Decision board</title>
<meta name="claude:search" content="A decision board demo for a software company. Meeting notes, emails and Jira changes come in day by day; one switch shows the board as the CTO, the program manager or a contributor sees it. Red marks what is blocked or late. Invented company and data.">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#14181b);--ink:light-dark(#111417,#eef1f3);--soft:light-dark(#525c64,#aab4bc);--line:light-dark(#c9d0d6,#39424a);--panel:light-dark(#e3e8ec,#20272c);--red:#c81e14;--redtext:light-dark(#c81e14,#ff8a80);--amber:light-dark(#b25a00,#ffab4a);--ok:light-dark(#1d5f8a,#86c3ea)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Inter Tight",Inter,"Segoe UI",system-ui,sans-serif;overflow-x:clip}
.band{padding:24px max(5vw,16px)}.in{max-width:1120px;margin:auto}.top{background:var(--panel)}
h1{font-size:clamp(28px,4vw,40px);line-height:1.05;margin:0 0 6px}h2{font-size:24px;line-height:1.2;margin:0 0 12px}h3{font-size:19px;line-height:1.3;margin:0 0 4px}
p{margin:0 0 10px;max-width:72ch}.soft{color:var(--soft)}ul,ol{margin:0 0 10px;padding-left:22px;max-width:76ch}li{margin-bottom:6px}
button,select{font:inherit;min-height:44px;border-radius:6px;border:2px solid var(--ink);background:var(--bg);color:var(--ink);padding:6px 14px;cursor:pointer}
button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
:focus-visible{outline:3px solid var(--ok);outline-offset:2px}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:14px}.bar label{font-weight:600}
.days{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-top:8px}.days button{text-align:left;line-height:1.3;padding:8px 10px}.days b{display:block}
.demo{border:2px dashed var(--soft);border-radius:8px;padding:14px 16px;margin-top:16px}.demo p{margin:0 0 8px}a{color:var(--ok)}
.push{background:var(--red);color:#fff;border-radius:8px;padding:22px 24px;margin-bottom:16px}.push h3{font-size:clamp(23px,3vw,32px);line-height:1.15;margin-bottom:6px}.push h4{font-size:18px;margin:16px 0 4px}.push li{font-size:17px}.push summary{color:#fff}
.opts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:12px;margin:6px 0 14px}.opt{border:1px solid #ffffff99;border-radius:6px;padding:12px 14px}.opt b{display:block;font-size:18px}.opt{display:flex;flex-direction:column}.opt span{flex:1}.opt button{margin-top:12px;border-color:#fff;background:transparent;color:#fff;font-weight:600}.opt.best button{background:#111417;color:#fff;border-color:#111417}.saved{border:3px solid var(--ok);border-radius:8px;padding:20px 22px;margin-bottom:16px}.saved h3{font-size:clamp(22px,3vw,30px)}.news{border-left:0;background:var(--panel);border-radius:6px;padding:12px 16px;margin-bottom:14px}.opt.best{background:#fff;color:#111417;border-color:#fff}
svg{display:block;width:100%}svg text{font:15px "Inter Tight",Inter,"Segoe UI",system-ui,sans-serif;fill:var(--ink)}svg .s{fill:var(--soft);font-size:14px}
.ini{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:24px}.ini strong{display:block;font-size:26px;line-height:1.25}
.bad{color:var(--redtext)}.risk{color:var(--amber)}.ok{color:var(--ok)}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:11px 14px 11px 0;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--soft);font-weight:600}td:first-child{width:42%}
summary{cursor:pointer;color:var(--soft);min-height:28px}details p{margin:4px 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;background:var(--panel);padding:14px 16px;border-radius:6px;margin:8px 0}
.task{border-top:1px solid var(--line);padding:18px 0}.task.wait{border:2px solid var(--amber);border-radius:6px;padding:16px 20px;margin-bottom:14px}.task.late,.task.block{background:var(--red);color:#fff;border:0;border-radius:6px;padding:18px 20px;margin-bottom:14px}
.task .when{font-size:26px;font-weight:700;line-height:1.2;margin-bottom:6px}.task.late summary,.task.block summary{color:#fff}
.mail{border:1px solid var(--line);border-radius:6px;padding:14px 16px;margin-bottom:10px}
.flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:20px;margin-bottom:8px}
@media(max-width:700px){.days{grid-template-columns:1fr 1fr}thead{display:none}tr{display:grid;padding:10px 0;border-bottom:1px solid var(--line)}td,td:first-child{width:auto;border:0;padding:2px 0}td[data-l]::before{content:attr(data-l) ": ";color:var(--soft)}}
</style></head><body>
<div class="band top"><div class="in"><h1>Decision board</h1>
<p>Meeting notes, emails and Jira changes come in. Each person sees only what they need to act on.</p>
<p class="soft">Demo with an invented company, invented people and saved AI answers. It is not connected to a real Jira or mailbox. <a href="#how" id="how">How it works</a></p>
<section class="demo" id="time" aria-label="Demo controls"><p><b>Only in this demo:</b> choose a person and a day, make a decision as the CTO, and see how the board changes by itself when something new comes in. In real use, everyone opens their own board and always sees the latest state.</p>
<div class="bar"><label for="who">View as</label><select id="who"></select></div><div class="days" id="days"></div></section></div></div>
<main id="main" aria-live="polite"></main>
<template id="howpage">
<div class="band" style="padding-bottom:0"><div class="in"><a href="#cto-3" id="back">Back to the board</a></div></div>
<div class="band"><div class="in"><h2>From a sentence to the board</h2><div class="flow">
<div><h3>1. Collect</h3><p>New meeting notes, emails and Jira changes come in. In this demo they are files; in a company the tool would fetch them.</p></div>
<div><h3>2. Read</h3><p>AI finds tasks, owners, dates and what has to happen first. It also recognises the same task under another name.</p></div>
<div><h3>3. Check</h3><p>Python checks every quote against the source, copies Jira fields as they are, calculates dates and applies fixed risk rules.</p></div>
<div><h3>4. Show</h3><p>Each person gets their own view. What is unclear goes to the program manager, who decides.</p></div></div></div></div>
<div class="band top"><div class="in"><h2>Why not only Jira?</h2><p>Jira stays the place where teams work, and its fields are used as facts. But the rule "no customer moves before the security review" was only said in a meeting, and nobody created that link in Jira. AI reads the text and finds it.</p></div></div>
<div class="band"><div class="in"><h2>The three initiatives</h2><p>The company sells software that other businesses use every day.</p><table><thead><tr><th>Initiative</th><th>Today</th><th>Goal</th></tr></thead><tbody>
<tr><td><b>Cloud move</b></td><td data-l="Today">The software runs on each customer's own computers. They handle updates and backups.</td><td data-l="Goal">It runs on the company's servers, and customers use it over the internet. First the security is checked.</td></tr>
<tr><td><b>AI assistant for customers</b></td><td data-l="Today">Customers search for help or call support.</td><td data-l="Goal">They ask an assistant inside the software. It starts with ten customers and clear limits.</td></tr>
<tr><td><b>AI tools for engineers</b></td><td data-l="Today">Engineers write code by hand.</td><td data-l="Goal">AI writes much of it and engineers check it. Teams start one by one, with training.</td></tr></tbody></table></div></div>
<div class="band top"><div class="in"><h2>What the colours mean</h2><p><b class="bad">Blocker</b> is the step that causes the problem: it is late or planned too late. <b class="risk">Blocked</b> is the task that cannot go ahead because of it.</p><h2>What is pushed to the CTO</h2><p>Only this: a task is due within 10 working days and a step that must come first is late or planned later, or a task is already done although that step is still open. Everything else stays with the program manager.</p><p>The options come from fixed rules, not from AI. If the missing steps end more than 2 working days too late, the board suggests a new date, otherwise a short meeting. In real use, the program manager checks this before the CTO sees it.</p></div></div>
<div class="band"><div class="in"><h2>How it was tested</h2><p><a href="https://github.com/einatbester/decision-board">Code, test texts and all saved results on GitHub</a></p><p id="score"></p>
<p>__MESSY__</p>
<p><b>Limits:</b> all texts are invented, and the messy ones were written by an AI, not by real teams. Reminders are only shown, not sent. There is no login. A person still has to check what the AI missed.</p></div></div>
</template>
<script>{
const D=__DATA__;
const $=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const at=s=>new Date(s+'T12:00:00'),day=(s,w)=>at(s).toLocaleDateString('en-GB',{day:'numeric',month:'long',...(w?{weekday:'long'}:{})});
const list=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' and '+a[a.length-1];
const work=(a,b)=>{let n=0,d=at(a);const e=at(b);while(d<e){d.setDate(d.getDate()+1);if(d.getDay()%6)n++}return n};
const days=n=>n+' working day'+(n===1?'':'s'),q=s=>'"'+esc(s)+'"',said=s=>esc(s.replaceAll(' | ',', '));
const people=[...new Set(D.states.flatMap(s=>Object.values(s.board).map(r=>r.owner)).filter(Boolean))].sort();
const views={cto:'CTO',pm:'Program manager',...Object.fromEntries(people.map(p=>[p.replace(/\s+/g,'_'),p]))};
let who='cto',n=2,how=false;
const made={}; // decisions made in this browser: day -> task -> option. Nothing is sent or stored.
function current(){const s=structuredClone(D.states[n]),b=s.board;s.notes={};
  s.decisions.forEach(d=>{const c=made[n]?.[d.item];if(!c)return;const w=b[d.item],i=w.initiative;d.choice=c;d.was=w.due;
    if(c==='meet')return;
    if(c==='move'){w.moved_from=w.due;w.due=d.move_to}
    if(c==='keep'){d.risks.forEach(p=>{const f=b[p.first];if(f.due!==d.ready_by){f.moved_from=f.due;f.due=d.ready_by}s.watch=s.watch.filter(x=>x.key!==f.key)});s.notes[i]=`Tight: the missing steps must be done by ${day(d.ready_by)}`}
    s.pushed=s.pushed.filter(p=>p.waits!==d.item);
    if(!s.pushed.some(p=>b[p.waits].initiative===i))s.initiatives[i]=s.notes[i]||s.watch.some(x=>b[x.key].initiative===i)?'at risk':'on track'});
  return s}
const by=(d,s)=>d===s.meeting.date?'today':'by '+day(d,1);
const proof=r=>`<details><summary>Where this comes from</summary>${r.proof.map(p=>`<p>${esc(p.meeting)}, ${day(p.date)}: "${said(p.quote)}"</p>`).join('')}</details>`;
const why=(p,b)=>{const f=b[p.first],o=f.owner?` (${esc(f.owner)})`:' (no owner)';
  return p.kind==='first_is_late'?`<b>${esc(f.title)}</b>${o} was due on ${day(f.due)} and is still open.`
  :p.kind==='wrong_order'?`<b>${esc(f.title)}</b>${o} is only planned for ${day(f.due)}, ${p.gap_days} days too late.`:`<b>${esc(f.title)}</b>${o} is still open.`};
const team=(d,b)=>[...new Set([b[d.item].owner,...d.risks.map(p=>b[p.first].owner)].filter(Boolean))];
const chosen=(d,s)=>d.choice==='move'?`Move it to ${day(d.move_to,1)}`:d.choice==='keep'?`Keep ${day(d.was,1)}`:d.choice==='accept'?'Accept the risk':'Decide together in 15 minutes';
function options(d,s,pick){const b=s.board,w=b[d.item],o=[],firsts=[...new Set(d.risks.map(p=>b[p.first].owner||'the team'))],open=d.no_new_date.map(k=>b[k]);
  if(d.move_to)o.push(['move',`Move it to ${day(d.move_to,1)}`,`The first working day after the missing steps.${open.length?` ${esc(list([...new Set(open.map(x=>x.owner||'The team'))]))} must confirm a new date first.`:''}`]);
  if(d.ready_by)o.push(['keep',`Keep ${day(w.due,1)}`,`Only if ${esc(list(firsts))} can finish by ${day(d.ready_by)}.`]);
  if(w.status==='done')o.push(['accept','Accept the risk','The step stays done, and the missing step follows.']);
  o.push(['meet','Decide together in 15 minutes',`With ${esc(list(team(d,b)))}.`]);
  return `<div class="opts">${o.sort((x,y)=>(y[0]===d.suggested)-(x[0]===d.suggested)).map(x=>`<div class="opt ${x[0]===d.suggested?'best':''}">${x[0]===d.suggested?'Suggested':'Or'}<b>${x[1]}</b><span>${x[2]}</span>${pick?`<button data-item="${esc(d.item)}" data-pick="${x[0]}" aria-label="Choose: ${esc(x[1])}">Choose this</button>`:''}</div>`).join('')}</div>`}
const savedBox=(d,s,pick)=>{const b=s.board,p=team(d,b);
  return `<div class="saved" role="status"><h3>${d.choice==='meet'?'Meeting requested':'Decision saved'}: ${chosen(d,s)}</h3><p>${esc(b[d.item].title)}</p>
  <p>${d.choice==='meet'?'The program manager sets it up. The task stays blocked until you decide.':'The new dates are on every board now.'} ${esc(list(p))} and the program manager see it as their news.</p>
  <div class="bar">${p.map(x=>`<button data-see="${esc(x.replace(/\s+/g,'_'))}">See it as ${esc(x)}</button>`).join('')}<button data-see="pm">See it as program manager</button>${pick?`<button data-item="${esc(d.item)}" data-pick="">Change my decision</button>`:''}</div>
  <p class="soft" style="margin:12px 0 0">Demo: saved only on this page, for this day. Nothing is sent.</p></div>`};
const decisionBox=(s,pick)=>s.decisions.map(d=>{const b=s.board,w=b[d.item],done=w.status==='done';if(d.choice)return pick?savedBox(d,s,1):'';
  return `<div class="push"><h3>Decision needed ${by(d.decide_by,s)}</h3><p>${esc(w.title)}, ${done?'already done':'planned for '+day(w.due,1)}</p>
  <h4>The problem: ${d.risks.length>1?d.risks.length+' steps that must come first are':'one step that must come first is'} not ready</h4><ul>${d.risks.map(p=>`<li>${why(p,b)}</li>`).join('')}</ul>
  <h4>${pick?'Choose an option':'The options'}</h4>${options(d,s,pick)}
  <details><summary>Proof</summary>${d.risks.map(p=>`<p>${esc(p.rule_quote.meeting)}, ${day(p.rule_quote.date)}: "${said(p.rule_quote.quote)}"</p><p>${esc(p.change_quote.meeting)}, ${day(p.change_quote.date)}: "${said(p.change_quote.quote)}"</p>`).join('')}</details></div>`}).join('');
const updated=s=>`<p class="soft">Updated ${day(s.meeting.date,1)}. Latest news from: ${esc(s.meeting.name)}.</p>`;
const steps=(s,inner)=>`<div class="band"><div class="in"><h2 style="margin-bottom:2px">My next steps</h2>${updated(s)}${inner}</div></div>`;
const timeline=(title,text)=>`<div class="band"><div class="in"><h2>${title}</h2><p class="soft">${text}</p><svg id="tl" role="img" aria-label="Timeline of tasks and what has to come first"></svg></div></div>`;
let rowsTl=[],now=null;
function drawTimeline(){const v=$('tl');if(!v||!v.clientWidth)return;const s=now,b=s.board,W=v.clientWidth,wide=W>760,L=wide?400:10,R=W-14,H=wide?50:64,t=s.meeting.date,rows=rowsTl.map(k=>b[k]),sh=d=>at(d).toLocaleDateString('en-GB',{day:'numeric',month:'short'});
  const all=[t,...rows.flatMap(r=>[r.due,r.moved_from]).filter(Boolean)].sort(),a=+at(all[0])-864e5,z=+at(all[all.length-1])+864e5,x=d=>L+(at(d)-a)/(z-a)*(R-L);
  const ends=[],marks=[t,...new Set(all.filter(d=>d!==t))].sort().map(d=>{const today=d===t,text=today?'Today, '+sh(d):sh(d),half=text.length*3.9+5,c=Math.min(Math.max(x(d),half),W-half);let l=0;while(ends[l]>c-half)l++;ends[l]=c+half;return{d,text,c,l,today}}),axis=ends.length*20+6,top=axis+(wide?4:6),y=i=>top+i*H+(wide?26:40);let words='';
  const causes=new Set(s.pushed.map(p=>p.first)),stuck=new Set(s.pushed.map(p=>p.waits)),col=r=>r.status==='done'?'var(--soft)':causes.has(r.key)||r.due<t?'var(--redtext)':stuck.has(r.key)||!r.owner?'var(--amber)':'var(--ok)';
  let o=`<defs><marker id="m1" viewBox="0 0 8 8" refX="7" refY="4" markerUnits="userSpaceOnUse" markerWidth="11" markerHeight="11" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--redtext)"/></marker><marker id="m2" viewBox="0 0 8 8" refX="7" refY="4" markerUnits="userSpaceOnUse" markerWidth="11" markerHeight="11" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--soft)"/></marker></defs>`;
  const tx=x(t),foot=top+rows.length*H;
  marks.forEach(m=>{o+=`<line x1="${x(m.d)}" x2="${x(m.d)}" y1="${m.l*20+20}" y2="${foot}" stroke="${m.today?'var(--ink)':'var(--soft)'}" stroke-width="${m.today?2:1}" stroke-dasharray="${m.today?'none':'2 4'}"/>`;words+=`<text x="${m.c}" y="${m.l*20+15}" text-anchor="middle" paint-order="stroke" stroke="var(--bg)" stroke-width="5" ${m.today?'style="font-weight:700"':'class="s"'}>${m.text}</text>`});
  rows.forEach((r,i)=>{const c=col(r),yy=y(i),X=x(r.due);
    const tag=r.status==='done'?'done':causes.has(r.key)?(r.due<t?'late, blocker':'blocker'):stuck.has(r.key)?'blocked':r.due<t?'late':'';
    const label=`${r.title}`,max=Math.floor(((wide?L:W)-(tag?110:20))/7.4),cut=label.length>max?label.slice(0,max-1)+'...':label;
    o+=`<line x1="${L}" x2="${R}" y1="${yy}" y2="${yy}" stroke="var(--line)"/>`;words+=`<text x="${wide?0:L}" y="${yy+(wide?5:-20)}" paint-order="stroke" stroke="var(--bg)" stroke-width="6">${esc(cut)}<tspan style="font-weight:700;fill:${c}">${tag?'  '+tag:''}</tspan></text>`;
    if(r.moved_from&&r.status==='open'){const m=x(r.moved_from);o+=`<circle cx="${m}" cy="${yy}" r="6" fill="var(--bg)" stroke="${c}" stroke-width="2"/><line x1="${m+7}" x2="${X-8}" y1="${yy}" y2="${yy}" stroke="${c}" stroke-width="3" stroke-dasharray="6 4"/>`}
    if(r.due<t&&r.status==='open')o+=`<line x1="${X}" x2="${tx}" y1="${yy}" y2="${yy}" stroke="${c}" stroke-width="5"/>`;
    o+=`<circle cx="${X}" cy="${yy}" r="8" fill="${c}"/>`});
  rows.forEach((r,i)=>r.deps.forEach(d=>{const j=rows.findIndex(q=>q.key===d.key);if(j<0||r.status!=='open'||rows[j].status==='done')return;const bad=s.pushed.some(p=>p.waits===r.key&&p.first===d.key),X1=x(rows[j].due),Y1=y(j),X2=x(r.due),Y2=y(i),down=Y2>Y1?1:-1,side=X1>X2+6?1:-1,E=X2+side*11,far=Math.max(Math.abs(X1-E)*.6,24);
    o+=`<path d="M${X1} ${Y1+9*down}C${X1} ${(Y1+Y2)/2+8*down} ${E+side*far} ${Y2} ${E} ${Y2}" fill="none" stroke="${bad?'var(--redtext)':'var(--soft)'}" stroke-width="${bad?3:2}" marker-end="url(#${bad?'m1':'m2'})"/>`}));
  v.setAttribute('height',top+rows.length*H+10);v.innerHTML=o+words}
function chain(b,keys){const out=[],seen=new Set(),go=k=>{if(seen.has(k)||!b[k])return;seen.add(k);b[k].deps.map(d=>d.key).sort((p,q)=>(b[p].due||'').localeCompare(b[q].due||'')).forEach(go);if(b[k].due)out.push(k)};keys.forEach(go);return out}
function initiatives(s){const b=s.board;return `<div class="band"><div class="in"><h2>Initiatives</h2><div class="ini">${Object.entries(D.initiatives).map(([k,t])=>{
  const v=s.initiatives[k],rows=Object.values(b).filter(r=>r.initiative===k&&r.status==='open'),w=s.watch.find(x=>b[x.key].initiative===k),next=rows.filter(r=>r.due&&r.due>=s.meeting.date).sort((x,y)=>x.due.localeCompare(y.due))[0];
  const c={blocked:'bad','at risk':'risk','on track':'ok'}[v]||'soft';
  const note=v==='blocked'?'See the decision above.':s.notes[k]?s.notes[k]:v==='at risk'&&w?`${esc(b[w.key].title)}: ${esc(w.why.toLowerCase())}`:next?`Next: ${esc(next.title)}, ${day(next.due)}`:'';
  return `<div>${esc(t)}<strong class="${c}">${esc(v[0].toUpperCase()+v.slice(1))}</strong><span class="soft">${note}</span></div>`}).join('')}</div></div></div>`}
const flowText='Red is the step that causes the problem, orange is what cannot go ahead or has no owner. An arrow goes from a step to the task that waits for it. It should always point forward: an arrow pointing back means the step ends too late. A dashed line shows a moved date.';
const cto=s=>{rowsTl=chain(s.board,s.decisions.map(d=>d.item));return steps(s,decisionBox(s,1)||'<p>No decision needed from me today.</p>')+(rowsTl.length?timeline('What blocks what',flowText):'')+initiatives(s)};
function pm(s){const b=s.board,t=s.meeting.date,rows=Object.values(b),todo=[];
  s.decisions.filter(d=>d.choice).forEach(d=>{const p=esc(list(team(d,b))),f=esc(list([...new Set(d.risks.map(x=>b[x.first].owner).filter(Boolean))]));todo.push(d.choice==='meet'?`<b>Set up 15 minutes</b> with the CTO, ${p} ${by(d.decide_by,s)}.`:d.choice==='keep'?`<b>Get a clear yes from ${f}</b>: finished by ${day(d.ready_by)}. The CTO keeps ${day(d.was)}.`:d.choice==='move'?`<b>Tell everyone who expects ${day(d.was)}</b>: ${q(b[d.item].title)} moves to ${day(d.move_to,1)}. The CTO decided this.`:`<b>Write down the accepted risk</b> for ${q(b[d.item].title)}.`)});
  s.decisions.filter(d=>!d.choice).forEach(d=>todo.push(`<b>Check the options below and get the CTO decision</b> on ${q(b[d.item].title)} ${by(d.decide_by,s)}.`));
  rows.filter(r=>r.status==='open'&&r.due&&r.due<t).forEach(r=>todo.push(`<b>Ask ${esc(r.owner||'the team')} what is blocking</b> ${q(r.title)}. It is ${days(work(r.due,t))} late.`));
  rows.filter(r=>r.status==='open'&&!r.owner).forEach(r=>todo.push(`<b>Find an owner</b> for ${q(r.title)}${r.due?`, due on ${day(r.due)}`:' and agree on a date'}.`));
  rows.filter(r=>r.status==='open'&&r.owner&&(!r.due||r.date_unclear)).forEach(r=>todo.push(`<b>Ask ${esc(r.owner)} for a clear date</b> for ${q(r.title)}.`));
  s.problems.forEach(p=>todo.push(`<b>Check this yourself:</b> ${esc(p)}`));
  const hot=new Set(s.pushed.map(p=>p.waits)),cause=new Set(s.pushed.map(p=>p.first)),order=r=>(r.status==='open'?'0':'1')+(r.due||'9');
  const open=rows.filter(r=>r.status==='open').sort((x,y)=>order(x).localeCompare(order(y)));rowsTl=chain(b,open.map(r=>r.key));
  return `${steps(s,(todo.length?`<ol>${todo.map(x=>`<li>${x}</li>`).join('')}</ol>`:'<p>Nothing to chase today.</p>')+'<div style="height:14px"></div>'+decisionBox(s))}${timeline('Timeline: what blocks what',flowText)}${initiatives(s)}
  <div class="band"><div class="in"><h2>All tasks and decisions</h2><table><thead><tr><th>Task</th><th>Owner</th><th>Date</th><th>Status</th></tr></thead><tbody>${rows.sort((x,y)=>order(x).localeCompare(order(y))).map(r=>{
    const st=r.status==='done'?['Done','soft']:r.status==='dropped'?['Dropped','soft']:cause.has(r.key)?[r.due<t?'Late, blocker':'Blocker','bad']:hot.has(r.key)?['Blocked','risk']:r.due&&r.due<t?['Late','bad']:!r.owner?['At risk','risk']:['Open','ok'];
    return `<tr><td><b>${esc(r.title)}</b>${r.ticket?` <span class="soft">${esc(r.ticket)}</span>`:''}${r.deps.length?`<br><span class="soft">Waits for: ${esc(list(r.deps.map(d=>b[d.key].title)))}</span>`:''}${proof(r)}</td><td data-l="Owner">${r.owner?esc(r.owner):'<b class="risk">No owner</b>'}</td><td data-l="Date">${r.due?day(r.due):'No date'}${r.moved_from?`<br><span class="soft">was ${day(r.moved_from)}</span>`:''}</td><td data-l="Status"><b class="${st[1]}">${st[0]}</b></td></tr>`}).join('')}</tbody></table></div></div>
  <div class="band top"><div class="in"><h2>Everything that came in</h2>${D.states.slice(0,n+1).reverse().map(x=>`<details><summary>${esc(x.meeting.name)}, ${day(x.meeting.date,1)}</summary><pre>${esc(x.meeting.notes)}</pre></details>`).join('')}</div></div>`}
function person(s,name){const b=s.board,t=s.meeting.date,mine=Object.values(b).filter(r=>r.owner===name),open=mine.filter(r=>r.status==='open').sort((x,y)=>(x.due||'9').localeCompare(y.due||'9')),done=mine.filter(r=>r.status==='done'),mails=[];
  const cards=open.map(r=>{const late=r.due&&r.due<t,left=r.due?work(t,r.due):null,blocks=s.pushed.filter(p=>p.first===r.key).map(p=>b[p.waits]),held=s.pushed.some(p=>p.waits===r.key),
    after=Object.values(b).filter(x=>x.status==='open'&&x.deps.some(d=>d.key===r.key)),wait=r.deps.map(d=>b[d.key]).filter(x=>x.status!=='done');
    const when=!r.due?'No date yet':late?`${days(work(r.due,t))} late`:r.due===t?'Due today':`Due in ${days(left)}`;
    if(held&&!late)mails.push(`${q(r.title)} cannot go ahead as planned. It waits for ${esc(list([...new Set(wait.map(x=>x.owner||'a step without an owner'))]))}. The CTO decision will show here as soon as it is made.`);
    else if(r.due&&(late||left<=2))mails.push(`${late?`${q(r.title)} was due on ${day(r.due)}.`:`${q(r.title)} is due on ${day(r.due,1)}.`}${after.length?` ${esc(list([...new Set(after.map(x=>x.owner||'The team'))]))} ${after.length>1?'are':'is'} waiting for it.`:''} Is the date still right? If not, please write a new one or say what blocks you.`);
    return `<div class="task ${late?'late':blocks.length?'block':held?'wait':''}"><div class="when">${when}</div><h3>${esc(r.title)}</h3><p>${r.due?`Date: ${day(r.due,1)}. `:''}${r.ticket?`Jira: ${esc(r.ticket)}.`:''}</p>
    ${after.map(x=>`<p><b>${blocks.includes(x)?'This blocks':'Others wait for this'}:</b> ${esc(x.title)}${x.owner?`, ${esc(x.owner)}`:''}${x.due?`, planned for ${day(x.due)}`:''}.</p>`).join('')}
    ${wait.length?`<p><b>${held?'Blocked by':'Waiting for'}:</b> ${wait.map(x=>`${esc(x.title)} (${esc(x.owner||'no owner')}, ${x.due?day(x.due):'no date'})`).join('; ')}.</p>`:''}${proof(r)}</div>`}).join('');
  const news=s.decisions.filter(d=>d.choice&&team(d,b).includes(name)).map(d=>{const f=d.risks.some(p=>b[p.first].owner===name);
    return `<div class="news"><b>News from the CTO:</b> ${d.choice==='meet'?`15 minutes together about ${q(b[d.item].title)}, ${by(d.decide_by,s)}.`:d.choice==='move'?`${q(b[d.item].title)} moves from ${day(d.was)} to ${day(d.move_to,1)}.${f&&d.no_new_date.some(k=>b[k].owner===name)?' Please confirm a new date for your step.':''}`:d.choice==='keep'?`${q(b[d.item].title)} stays on ${day(d.was,1)}.${f?` Can you finish by ${day(d.ready_by)}? If not, say so today.`:''}`:`The risk for ${q(b[d.item].title)} is accepted.`}</div>`}).join('');
  return `${steps(s,`${news}<p><b>${esc(name)}</b>, ${open.length?`${open.length} open task${open.length>1?'s':''}`:'nothing is open'}</p>${cards}${done.length?`<p class="soft">Done: ${esc(list(done.map(r=>r.title)))}.</p>`:''}`)}
  ${mails.length?`<div class="band top"><div class="in"><h2>Automatic reminder</h2><p class="soft">Would be sent today, so nobody has to chase by hand.</p>${mails.map(m=>`<div class="mail">${m}</div>`).join('')}</div></div>`:''}`}
function draw(){const s=now=current();
  $('who').value=who;$('how').hidden=how;$('time').hidden=how;rowsTl=[];
  $('days').innerHTML=D.states.map((x,i)=>`<button data-i="${i}" aria-pressed="${i===n}"><b>${at(x.meeting.date).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'})}</b>${esc(x.meeting.name)}</button>`).join('');
  if(how){$('main').replaceChildren($('howpage').content.cloneNode(true));$('score').textContent=D.score;$('back').href='#'+who+'-'+(n+1)}
  else $('main').innerHTML=who==='cto'?cto(s):who==='pm'?pm(s):person(s,views[who]);
  drawTimeline();history.replaceState(null,'',how?'#how':'#'+who+'-'+(n+1));}
$('who').innerHTML=Object.entries(views).map(([k,v])=>`<option value="${esc(k)}">${esc(v)}</option>`).join('');
$('who').onchange=e=>{who=e.target.value;how=false;draw()};
$('days').onclick=e=>{const x=e.target.closest('button');if(x){n=+x.dataset.i;draw();$('days').children[n].focus()}};
$('main').onclick=e=>{const x=e.target.closest('button');if(!x)return;
  if(x.dataset.see)who=x.dataset.see;else if('pick' in x.dataset){(made[n]??={})[x.dataset.item]=x.dataset.pick||undefined}else return;
  draw();const h=$('main').querySelector('h2');h.tabIndex=-1;h.focus({preventScroll:true});h.scrollIntoView({block:'start'})};
function fromAddress(){how=location.hash==='#how';const m=decodeURIComponent(location.hash).match(/^#(.+)-(\d)$/);if(!m)return;if(views[m[1]])who=m[1];n=Math.min(Math.max(m[2]-1,0),D.states.length-1)}
addEventListener('hashchange',()=>{fromAddress();draw();scrollTo(0,0)});addEventListener('resize',drawTimeline);
fromAddress();draw();
}</script></body></html>
"""


def load_runs(data_set: str, model: str, folder: str = "runs") -> list[dict]:
    files = sorted((ROOT / "data" / data_set / folder).glob(f"{model}_*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in files]


def last_risks(runs: list[dict]) -> tuple[int, int, int]:
    """(caught, expected, false alarms) of serious risks, as they stand after the last source of each run."""
    last = f"meeting {len(runs[0]['states'])}:"
    missed = sum(p.startswith(last) for r in runs for p in r["score"]["push_missed"])
    caught = sum(len(r["score"]["pushed"][-1]) for r in runs)
    false = sum(len(r["score"]["push_false"]) for r in runs)
    caught -= sum(p.startswith(last) for r in runs for p in r["score"]["push_false"])
    return caught, caught + missed, false


def score_text(runs: list[dict]) -> str:
    s = [r["score"] for r in runs]
    caught, total, false = last_risks(runs)
    return (f"This story: the correct answers were written before the first AI run. In {len(s)} runs with Claude "
            f"{runs[0]['model'].capitalize()} it found {', '.join(str(x['found']) for x in s)} of {s[0]['expected']} tasks "
            f"and caught {caught} of {total} serious risks, with {false} false alarms. You see run 1.")


def messy_text(runs: list[dict]) -> str:
    s = [r["score"] for r in runs]
    caught, total, false = last_risks(runs)
    return (f"<b>Messy texts it had never seen:</b> seven sources with typos, initials and moved dates, written by an AI that "
            f"had not seen the code. First try, {len(s)} runs: {', '.join(str(x['found']) for x in s)} of "
            f"{s[0]['expected']} tasks found, {caught} of {total} serious risks caught, {false} false alarms. "
            f"An earlier version caught only 4 of 6 on another unseen set, and that mistake led to a separate check for conditions.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="haiku")
    a = ap.parse_args()
    runs = load_runs(STORY, a.model)
    states = [{k: v for k, v in s.items() if not k.startswith("raw_")} for s in runs[0]["states"]]
    for s in states:
        for row in s["board"].values():
            row["deps"] = dependencies(row)
        s["decisions"] = decisions(s["board"], s["pushed"], s["meeting"]["date"])
    data = json.dumps({"states": states, "initiatives": INITIATIVES, "score": score_text(runs)}, ensure_ascii=False)
    messy = messy_text(load_runs("messy_c", a.model))
    out = ROOT / "index.html"
    out.write_text(TEMPLATE.replace("__MESSY__", messy).replace("__DATA__", data.replace("<", "\\u003c")), encoding="utf-8")
    print(out, "|", score_text(runs), "|", messy)


if __name__ == "__main__":
    main()
