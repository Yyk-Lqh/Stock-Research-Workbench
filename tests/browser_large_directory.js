/* 只替换临时控制台的目录响应。搜索、渲染和导航均经过实际前端。 */
(async()=>{
  if(location.origin!=='http://127.0.0.1:19627')throw Error('需要隔离的目录测试服务');
  const qa=window.largeDirectoryQA={stage:'starting'};
  const original=window.fetch;
  const wait=async fn=>{
    for(let i=0;i<450;i++){
      if(fn())return;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error('等待目录超时');
  };
  const check=(ok,label)=>{if(!ok)throw Error(label);};
  const shot=async name=>{qa.stage=name;await wait(()=>window.largeDirectoryContinue===name);};
  try{
    await wait(()=>memoryKey && consoleConfigState==='ready');
    const grid=$('tools-resource-grid');
    const search=document.querySelector('[data-tools-search]');
    const template=(await api('memory/tools')).tools.find(row=>row.kind==='builtin');
    check(template,'缺少内置工具样本');
    const tools=Array.from({length:1000},(_,i)=>({...template,id:'local:sample'+i,name:'合成工具 '+String(i).padStart(4,'0')}));
    let reads=0;
    window.fetch=(url,options)=>{
      if(url!=='/api/memory/tools')return original(url,options);
      reads++;
      return Promise.resolve(Response.json({tools}));
    };
    const input=text=>{search.value=text;search.dispatchEvent(new Event('input'));};
    const start=performance.now();
    ConsoleNavigation.navigate('tools');
    await wait(()=>grid.querySelector('[data-resource-id="local:sample0"]') && grid.getAttribute('aria-busy')==='false');
    qa.initial_ms=Math.round(performance.now()-start);
    qa.initial_cards=grid.childElementCount;
    const before=performance.now();
    input('合成工具');
    qa.filter_ms=Math.round(performance.now()-before);
    qa.cards=grid.childElementCount;
    qa.elements=grid.querySelectorAll('*').length;
    check(qa.initial_cards===36 && qa.cards===36 && qa.elements<1000,'首屏未限制节点数量');
    const nav=$('tools-pages'), buttons=nav.querySelectorAll('button');
    const first=()=>grid.firstElementChild.dataset.resourceId;
    check(!nav.hidden && buttons[0].disabled && buttons[1].disabled,'首页边界');
    buttons[2].click();
    check(first()==='local:sample36' && document.activeElement===$('tools-resource-title'),'下一页或键盘焦点错误');
    await shot('page');
    buttons[3].click();
    check(first()==='local:sample972' && grid.childElementCount===28 && buttons[3].disabled && buttons[2].disabled,'末页数量错误');
    buttons[1].click();
    check(first()==='local:sample936','上一页错误');
    $('history-toggle').click();
    $('history-toggle').click();
    check(first()==='local:sample936' && search.value==='合成工具','返回目录丢失筛选或页码');
    check(reads===1,'目录请求重复');
    input('合成工具 0999');
    check(grid.childElementCount===1 && grid.firstElementChild.dataset.resourceId==='local:sample999','末尾工具无法搜索');
    input('合成工具');
    check(first()==='local:sample0' && !nav.hidden,'筛选后页码未重置');
    buttons[2].click();
    const sort=document.querySelector('[data-tools-sort]');
    sort.value='name';
    sort.dispatchEvent(new Event('change'));
    check(first()==='local:sample0' && buttons[0].disabled,'排序后页码未重置');
    check(reads===1,'本地筛选或翻页重复请求目录');
    qa.stage='passed';
  }catch(error){Object.assign(qa,{stage:'failed',error:error.stack});}
  finally{window.fetch=original;}
})();
