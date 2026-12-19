/* Isolated local mock. The target actually matures while the test runs. */
(() => {
  if (location.origin!=='http://127.0.0.1:19589') throw Error('请使用独立研究工作区');
  const s=window.researchQA={stage:'running',checks:[],sent:0,saves:0};
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const wait=async(test,label,ms=30000)=>{
    const end=performance.now()+ms;
    while(performance.now()<end){
      const ready=test();
      if(ready)return ready;
      await new Promise(resolve=>setTimeout(resolve,70));
    }
    throw Error([label,location.hash,$('notice').textContent,$('analysis-data-status').textContent,
      $('forecast-list-status').textContent,$('observation-status')?.textContent].join(' · '));
  };
  const value=()=>JSON.parse($('task-data').value);
  const input=(node,v)=>{
    node.value=v;
    node.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const set=(id,v)=>input($(id),v);
  const raw=data=>{set('task-data',JSON.stringify(data));$('json-to-form').click();};
  const at=ms=>new Date(ms).toISOString();
  const capture=async stage=>{
    s.stage=stage;
    await wait(()=>window.researchContinue===stage,'截图 '+stage,85000);
  };
  const target=()=>({
    'research-guide':$('research-guide'),
    'research-facts':$('facts-editor'),
    'research-definition':$('evaluation-fields'),
    'research-check':$('check-dialog'),
    'research-receipt':document.querySelector('.forecast-receipt'),
  })[s.stage];
  window.measureReview=()=>{
    applyTheme(['research-definition','research-receipt'].includes(s.stage)?'dark':'light',{animate:false});
    const host=target();
    const blocked=[];
    const items=[...host.querySelectorAll('button,input,select,summary,textarea')].filter(n=>n.checkVisibility());
    for(const el of items){
      el.scrollIntoView({behavior:'instant',block:'center'});
      const r=el.getBoundingClientRect();
      if(r.width<1||r.left<0||r.right>innerWidth+1||!el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)))
        blocked.push(el.id||el.dataset.factField||el.textContent);
    }
    host.scrollIntoView({block:'start',behavior:'instant'});
    if(host.tagName==='DIALOG')host.scrollTop=0;
    if (host.closest('#report-inspector')) {
      const tabs=document.querySelector('.analysis-tabs');
      if (tabs.getBoundingClientRect().bottom > host.getBoundingClientRect().top+1) blocked.push('标题被遮挡');
      for (const tab of tabs.querySelectorAll('button')) {
        const r=tab.getBoundingClientRect();
        if (!tab.contains(document.elementFromPoint(r.x+r.width/2,r.y+4))) blocked.push(tab.id);
      }
    }
    return JSON.stringify({blocked,controls:items.length,overflow:Math.max(host.scrollWidth-host.clientWidth,
      document.documentElement.scrollWidth-innerWidth),width:innerWidth,theme:document.documentElement.dataset.theme});
  };
  const original=window.fetch;
  window.fetch=async(path,options)=>{
    if(path==='/api/tasks'&&options.method==='POST')s.sent++;
    if(String(path).endsWith('/forecast/evaluate'))s.saves++;
    return original(path,options);
  };
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready' && $('home-summary').getAttribute('aria-busy')==='false','首页');
    set('home-code','600519.SH'); $('home-search').requestSubmit();
    await wait(()=>!$('lookup-result').hidden && $('lookup-symbol').textContent.includes('600519'),'搜索证券');
    $('lookup-new').click();
    await wait(()=>$('p-subject').value==='600519.SH' && $('conversation-id').value && !$('task-form').inert,'新建研究');
    assert(!s.sent && !$('task-notify').checked,'未确认已触发任务或邮件授权');
    const start=Date.now()-120000;
    const prediction={schema_version:'1',prediction_id:'isolated-price-'+Date.now(),subject:'600519.SH',
      generated_at:at(start),valid_until:at(start+7200000),horizon:{unit:'hours',value:1},
      model_version:'合成数值预测-v1',synthetic:true,value:110,value_unit:'CNY',direction:'up',metrics:{example:1}};
    const observed=at(start-300000),available=at(start-60000);
    const fact={id:'F-02',name:'合成参考价格',value:100,unit:'CNY',observed_at:observed,available_at:available,source:'本地合成样本'};
    const definition={schema_version:'1',timezone:'Asia/Shanghai',target_at:at(start+3600000),
      metric:'close_unadjusted',unit:'CNY',flat_tolerance:0,reference:{value:100,observed_at:observed,available_at:available,
        source:fact.source,synthetic:true}};
    const dataset={prediction,context:{schema_version:'1',context_id:'journey',subject:prediction.subject,facts:[fact]},evaluation_definition:definition};
    raw(dataset);
    $('facts-editor').open=true;
    const first=key=>$('facts').querySelector('[data-fact-field="'+key+'"]');
    input(first('name'),'合成收盘价');
    assert(JSON.stringify(value().prediction)===JSON.stringify(prediction),'只编辑事实却改写了预测身份、时间、数值或指标');
    assert(JSON.stringify(value().evaluation_definition)===JSON.stringify(definition),'编辑事实丢失评价定义');
    assert(value().context.context_id==='journey','编辑事实丢失资料标识');
    input(first('observed_at'),localInput(new Date(start-600000)));
    first('observed_at').dispatchEvent(new Event('change',{bubbles:true}));
    assert(value().context.facts[0].available_at===available,'观测时间错误地覆盖可用时间');
    $('fact-add').click();
    assert(new Set(value().context.facts.map(f=>f.id)).size===2,'删除后重新添加事实产生重复 ID');
    $('facts').lastElementChild.querySelector('.drop').click();
    input(first('available_at'),localInput(new Date(start+90000)));
    assert(AnalysisInput.inspect().issues.some(i=>i.field===first('available_at')),'归档前未发现预测生成后才公开的事实');
    raw(dataset);
    set('p-horizon-value','1.5');
    assert(AnalysisInput.inspect().issues.some(i=>i.field===$('p-horizon-value')),'小数周期被静默截断');
    assert(!value().evaluation_definition,'新预测不能继承旧评价口径');
    const id=value().prediction.prediction_id;
    set('p-horizon-value','2');
    assert(id!==value().prediction.prediction_id,'同一分钟的新预测出现相同标识');
    raw({...dataset,prediction:{...prediction,synthetic:false,confidence:0.6}});
    set('p-subject','000001.SZ');
    assert(value().prediction.value==null && value().prediction.direction==null && value().prediction.confidence==null &&
      value().context.subject===prediction.subject && !value().evaluation_definition &&
      AnalysisInput.inspect().issues.some(i=>i.group==='客观事实'),'手工更换标的时沿用了原证券的真实预测或重标资料');
    s.checks.push('研究首页、选股、保留原始预测、事实时点与编号、预测周期校验');
    raw(dataset);
    assert($('p-value').value==='110' && $('p-unit').value==='CNY','导入数值未显示');
    $('facts-editor').open=true;
    await capture('research-facts');
    $('prediction-editor').open=true;
    await capture('research-guide');
    $('evaluation-enabled').click(); $('evaluation-enabled').click();
    $('evaluation-close').click();
    assert(Date.parse(value().evaluation_definition.target_at)===start+3600000,'辅助填写没有精确匹配小时周期');
    $('evaluation-fact').value='F-02'; $('evaluation-use-fact').click();
    assert(value().evaluation_definition.reference.value===100 &&
      value().evaluation_definition.reference.available_at===available,'没有保留事前基准的值与可用时间');
    set('evaluation-tolerance','0');
    await capture('research-definition');
    set('conversation-message','请核对这份合成预测的方向、数值和证据');
    $('analysis-check-open').click();
    await wait(()=>$('check-dialog').open && !$('check-again').disabled,'检查');
    assert(!$('check-list').querySelector('[data-level="blocked"]'),$('check-list').textContent);
    assert(!s.sent && !s.saves,'检查触发了写请求');
    await capture('research-check');
    $('check-close').click();
    s.checks.push('参考事实带入、模型用途和本轮检查，没有自动执行');
    // Use a previously issued one-hour synthetic forecast with a short remaining lifetime.
    const due=Date.now()+35000, issued=due-3600000;
    const before=at(issued-120000);
    prediction.generated_at=at(issued);
    definition.target_at=at(due);
    for(const row of [fact,definition.reference]){
      row.observed_at=before; row.available_at=at(issued-60000);
    }
    dataset.chart_data={unit:'CNY',series:{observed:{source:fact.source,points:[
      {at:at(issued-3600000),value:98},{at:before,value:fact.value}]},
      forecast:{source:prediction.model_version,points:[{at:at(due),value:prediction.value}]}}};
    raw(dataset);
    const started=performance.now();
    $('analysis-send').click(); $('analysis-send').click();
    const task=await wait(()=>{
      let t;try{t=JSON.parse($('task-output').textContent);}catch(_){return;}
      if(t.status?.state==='failed')throw Error(t.metadata?.error?.message || '任务失败');
      return t.status?.state==='completed' && t;
    },'等待本地报告');
    s.reportMs=performance.now()-started;
    const data=task.artifacts[0].parts[0].data;
    const result=data.analysis;
    assert(s.sent===1 && !data.mail && result.prediction.prediction_id===prediction.prediction_id &&
      result.charts.length && result.forecast_evidence,'任务重复执行，或报告缺少预测、图表与归档');
    s.task=task.id;
    $('analysis-tab-report').click();
    const link=[...$('report').querySelectorAll('button')].find(b=>b.textContent.includes('查看预测归档'));
    link.click();
    const detail=$('forecast-detail');
    await wait(()=>detail.textContent.includes(result.forecast_evidence.forecast_id),'关联归档');
    assert(detail.textContent.includes('待到期') && !s.saves,'到期前错误评价');
    s.checks.push('一次提交、模拟分析、报告图表与事前快照一致');
    await wait(()=>Date.now()>due+100,'等待目标到期',45000);
    document.querySelector('button[data-view="home"]').click();
    const queue=await wait(()=>document.querySelector('[data-review-state="due"]'),'到期待观测');
    queue.click();
    const item=await wait(()=>document.querySelector('#forecast-list .forecast-row button'),'本次到期预测');
    item.click();
    await wait(()=>$('observation-method') && detail.textContent.includes('到期，待观测'),'查看到期归档');
    detail.querySelector('.observation-preview').open=true;
    set('observation-value','112'); $('observation-at-target').click(); set('observation-source','本地演练 · 合成观测');
    $('observation-preview').click();
    await wait(()=>$('observation-save'),'预览');
    assert(!s.saves && $('observation-result').textContent.includes('绝对误差：2 CNY'),'预览提前落盘或误差错误');
    $('observation-save').click();
    const receipt=await wait(()=>detail.querySelector('.forecast-receipt'),'回执');
    assert(s.saves===1 && receipt.textContent.includes('合成观测'),'未保留合成来源');
    receipt.querySelector('summary').click();
    await capture('research-receipt');
    [...detail.querySelectorAll('button')].find(b=>b.textContent==='返回预测列表').click();
    $('review-stats').click();
    await wait(()=>document.querySelector('.review-group'),'统计');
    assert($('forecast-list').textContent.includes('数值样本 1') && $('forecast-list').textContent.includes('MAE 2') &&
      $('forecast-list').textContent.includes('MAE 12'),'实际或基准误差与同一观测不符');
    s.checks.push('自然到期、首页队列、人工确认、原任务关联和同样本基准');
    s.stage='passed';
  })().catch(error=>{s.stage='failed';s.error=String(error);s.stack=error.stack;}).finally(()=>{window.fetch=original;});
})();
