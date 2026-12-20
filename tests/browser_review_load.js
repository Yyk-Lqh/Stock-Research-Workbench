/* Isolated gstack /browse timing. A sample ends after the verified UI state and two frames. */
(() => {
  const size=({'http://127.0.0.1:19594':100,'http://127.0.0.1:19595':1000})[location.origin];
  if(!size)throw Error('仅用于本机复盘负载夹具');
  const qa=window.loadQA={stage:'running',size,completed:0,warmup:4,
    requests:{summary:0,list:0,legacy:0,stats:0,detail:0,write:0}};
  const summary=$('home-summary'), list=$('forecast-list'), detail=$('forecast-detail');
  const status=$('forecast-list-status');
  const expected=Math.ceil(size/3), subjectCount=Math.floor((size-1)/30)+1;
  const assert=(value,label)=>{if(!value)throw Error(label);};
  const frame=()=>new Promise(done=>requestAnimationFrame(done));
  async function measure(action,ready,name){
    const started=performance.now();
    action();
    if(!ready())await new Promise((resolve,reject)=>{
      const observer=new MutationObserver(()=>{
        if(ready()){observer.disconnect();clearTimeout(timer);resolve();}
      });
      const timer=setTimeout(()=>{
        observer.disconnect();
        reject(Error([name,location.hash,document.body.dataset.view,$('home-summary-status').textContent,
          status.textContent,detail.querySelector('p')?.textContent].join(' · ')));
      },30000);
      observer.observe(document.body,{attributes:true,childList:true,subtree:true});
    });
    await frame();await frame();
    assert(ready(),name+' 页面被其他响应覆盖');
    return Math.round((performance.now()-started)*10)/10;
  }
  const homeReady=()=>document.body.dataset.view==='home' && ['watch','summary','reports'].every(id=>
    $('home-'+id).getAttribute('aria-busy')==='false');
  const atList=()=>!$('forecast-refresh').disabled && !list.closest('[hidden]') && detail.hidden;
  const page=n=>atList() && status.textContent.includes('共 '+n+' 条预测') && list.childElementCount===Math.min(20,n);
  const enter=()=>document.querySelector('button[data-view=home]').click();
  const metrics=values=>{
    const ordered=values.slice().sort((a,b)=>a-b), n=ordered.length;
    return {n,median:(ordered[Math.floor((n-1)/2)]+ordered[Math.floor(n/2)])/2,p95:ordered[Math.ceil(n*.95)-1]};
  };
  const fetch=window.fetch;
  window.fetch=(url,opts)=>{
    const path=String(url);
    if(path.includes('/api/forecasts?')){
      const review=new URL(path,location.origin).searchParams.get('review');
      qa.requests[review==='1'?'list':review==='summary'||review==='stats'?review:'legacy']++;
    }
    if(path.match(/\/api\/tasks\/[^/]+\/forecast$/))qa.requests.detail++;
    if(path.includes('forecast') && opts?.method==='POST')qa.requests.write++;
    return fetch(url,opts);
  };
  (async()=>{
    const started=performance.now();
    await measure(()=>{},()=>memoryKey && homeReady(),'初始化');
    assert(!summary.childElementCount && $('home-summary-status').textContent.includes('同步'),'冷启动不应展示部分统计');
    qa.coldListMs=await measure(()=>$('home-review').click(),()=>page(size),'首次分批同步');
    qa.coldListRequests=qa.requests.list;
    assert(!qa.requests.legacy && qa.coldListRequests===Math.ceil(size/384),'进入个人复盘时读取了旧列表或重复同步');
    const samples=[];
    const rounds=size===1000?100:40;
    for(let i=0;i<qa.warmup+rounds;i++){
      const row={};
      row.home=await measure(enter,()=>homeReady() && summary.querySelector('[data-review-state=evaluated]'),'首页');
      const counts=[...summary.querySelectorAll('strong')].map(el=>Number(el.textContent));
      assert(counts.join(',')===[Math.floor(size/3),Math.floor(size/3),expected].join(','),'首页数量与实际数据不符');
      row.list=await measure(()=>summary.querySelector('[data-review-state=evaluated]').click(),()=>page(expected),'已评价筛选');
      assert(list.querySelectorAll('.forecast-row').length===20 && list.textContent.includes('绝对误差 2 CNY'),'首屏或误差错误');
      const button=list.querySelector('button');
      button.focus();
      const id=list.firstElementChild.dataset.forecast;
      row.detail=await measure(()=>button.click(),()=>!detail.hidden && detail.querySelector('.forecast-receipt') &&
        detail.textContent.includes(id),'已评价详情');
      const back=[...detail.querySelectorAll('button')].find(el=>el.textContent==='返回预测列表');
      row.back=await measure(()=>back.click(),()=>page(expected),'返回列表');
      assert(document.activeElement===button && list.firstElementChild.dataset.forecast===id,'焦点或页位置丢失');
      if(i%4===0 || size===100 && i%2===0){
        row.stats=await measure(()=>$('review-stats').click(),()=>atList() && list.querySelectorAll('.review-group').length===10,'历史表现');
        assert(list.textContent.includes('MAE 2') && list.textContent.includes('MAE 12'),'基准样本错误');
        await measure(()=>$('review-stats').click(),()=>page(expected),'返回明细');
        $('review-subject').value='600000';
        $('review-start').value='2000-01-01';
        $('review-end').value='2099-12-31';
        row.combined=await measure(()=>$('review-search').requestSubmit(),()=>page(subjectCount),'组合条件');
        assert([...list.querySelectorAll('h3')].every(el=>el.textContent==='600000.SH'),'证券筛选错误');
      }
      if(i>=qa.warmup){
        samples.push({...row,nodes:document.querySelectorAll('*').length,heap:performance.memory?.usedJSHeapSize ?? null});
        qa.completed=samples.length;
      }
    }
    // Compare like-for-like screens. The 100-row combined result has four rows, not twenty.
    for(const filtered of [false,true]){
      const counts=samples.filter(row=>!!row.combined===filtered).map(row=>row.nodes);
      assert(Math.max(...counts)-Math.min(...counts)<=2,'相同页面的 DOM 节点数持续增长');
    }
    assert(!qa.requests.write && qa.requests.detail===rounds+qa.warmup,'出现额外写入或重复详情读取');
    assert(!qa.requests.legacy && qa.requests.list===qa.coldListRequests+rounds+qa.warmup+qa.requests.stats*2,'重复读取归档');
    qa.elapsedMs=Math.round(performance.now()-started);
    qa.timings=Object.fromEntries(['home','list','detail','back','stats','combined'].map(key=>
      [key,metrics(samples.map(row=>row[key]).filter(Number.isFinite))]));
    qa.columns=['home','list','detail','back','stats','combined','nodes','heap'];
    qa.samples=samples.map(row=>qa.columns.map(key=>row[key]??null));
    qa.stage='passed';
  })().catch(error=>{qa.stage='failed';qa.error=String(error);qa.stack=error.stack;}).finally(()=>{window.fetch=fetch;});
})();
