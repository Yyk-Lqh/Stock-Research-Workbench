/* Run only on the isolated gstack /browse fixture with synthetic archives. */
(() => {
  if (location.origin!=='http://127.0.0.1:19586') throw Error('需要复盘测试工作区');
  const s = window.reviewQA = {stage:'running', checks:[], saves:0, previews:0, timings:[]};
  const wait = async (fn,label) => {
    const end = Date.now()+55000;
    do {
      const result = fn();
      if (result) return result;
      await new Promise(resolve=>setTimeout(resolve,60));
    } while (Date.now()<end);
    throw Error([label,location.hash,$('forecast-list-status').textContent,$('home-summary-status').textContent,
      $('observation-status')?.textContent,$('observation-market')?.querySelector('[role="status"]')?.textContent].join(' · '));
  };
  const assert = (ok,label) => { if (!ok) throw Error(label); };
  const q = selector=>document.querySelector(selector);
  const list = $('forecast-list'), detail = $('forecast-detail'), summary = $('home-summary');
  const set = (id,value) => { $(id).value=value; $(id).dispatchEvent(new Event('input',{bubbles:true})); };
  const click = (root,name) => [...root.querySelectorAll('button')].find(b=>b.textContent===name).click();
  const onList = () => !$('forecast-refresh').disabled && !list.closest('[hidden]') && detail.hidden;
  const page = n => wait(()=>onList() && list.childElementCount===n,'列表 '+n);
  const filter = async v => {
    $('forecast-state').value=v;
    $('forecast-state').dispatchEvent(new Event('change'));
    await wait(onList,'状态 '+v);
  };
  const enter = () => q('button[data-view="home"]').click();
  const shot = async stage => {
    s.stage=stage;
    await wait(()=>window.reviewContinue===stage,'截图 '+stage);
  };
  window.measureReview = () => {
    const target = {
      'review-home':'.home-review','review-list':'#forecast-records','review-form':'.observation-preview',
      'review-preview':'#observation-result','review-receipt':'.forecast-receipt','review-stats':'#review-search',
      'review-market':'#observation-market','review-daily-preview':'#observation-result',
      'review-daily-receipt':'.forecast-receipt'
    }[s.stage];
    const section=q(target);
    const host=s.stage==='review-stats'?$('forecast-records'):section;
    const controls=[...host.querySelectorAll('button,summary,input,select')].filter(el=>el.checkVisibility());
    const blocked=[];
    for (const node of controls) {
      node.scrollIntoView({block:'center',behavior:'instant'});
      const r=node.getBoundingClientRect();
      if (r.left<0 || r.right>innerWidth+1 || r.width<1 || r.height<1 ||
        !node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))) blocked.push(node.id||node.textContent);
    }
    section.scrollIntoView({block:s.stage==='review-home'?'center':'start',behavior:'instant'});
    if (['review-preview','review-receipt','review-daily-preview','review-daily-receipt'].includes(s.stage)) {
      const strip=section.querySelector('.review-values');
      const data=[...strip.querySelectorAll('dd')].map(node=>node.textContent.trim());
      const expected=['110 CNY',s.stage.includes('daily')?'130 CNY':'112 CNY','100 CNY'];
      assert(data.join('|')===expected.join('|'),'数值与事前口径或本次观测不符');
      for (const cell of strip.querySelectorAll('dd')) {
          const digits=document.createRange();
          digits.selectNodeContents(cell.firstChild);
          if (digits.getClientRects().length!==1) blocked.push('数值从中断行');
        const box=cell.getBoundingClientRect();
        if (box.top<0 || box.bottom>innerHeight || cell.scrollWidth>cell.clientWidth+1) blocked.push('预测与观测对照');
      }
      const checklist=section.querySelector('.desktop-observation-check');
      if (checklist) assert(checklist.getBoundingClientRect().top>=strip.getBoundingClientRect().bottom,'首屏评分被重复核对清单遮挡');
    }
    return JSON.stringify({blocked,controls:controls.length,overflow:document.documentElement.scrollWidth-innerWidth,
      width:innerWidth,theme:document.documentElement.dataset.theme});
  };
  const original=window.fetch;
  let drop=false,fail=false,hold=false,release,conflict=false,progress=0,queries=0;
  let firstPreview;
  window.fetch=async (path,...args) => {
    if (String(path).endsWith('/forecast/market-observation')) {
      const body=JSON.parse(args[0].body);
      assert(body.subject==='600519.SH' && body.forecast_record_id && body.market_revision,'行情查询缺少标的、版本或归档');
      ++queries;
    }
    if (String(path).includes('/forecasts?review=1') && fail) {
      fail=false;
      throw TypeError('受控回环中断');
    }
    if (String(path).includes('/forecasts?review=1') && progress) {
      return Response.json({needs_sync:true,synced:8*(3-progress--),total_records:24});
    }
    if (String(path).endsWith('/forecast/evaluate')) {
      const request=JSON.parse(args[0].body);
      assert(request.preview_id && request.preview.as_of,'保存没有绑定原始预览和截止时点');
      if (conflict) {
        conflict=false;
        assert(firstPreview && firstPreview!==request.preview_id,'未取得修改前的真实预览标识');
        const stale={...request,preview_id:firstPreview};
        const rejected=await original(path,{...args[0],body:JSON.stringify(stale)});
        const payload=await rejected.clone().json();
        assert(rejected.status===400 && payload.error?.code==='FORECAST_CONFLICT','服务端未拒绝失效预览');
        s.conflict={status:rejected.status,code:payload.error.code};
        return rejected;
      }
    }
    const response=await original(path,...args);
    if (String(path).includes('/forecasts?review=summary') && hold) {
      hold=false;
      await new Promise(resolve=>{release=resolve;});
    }
    if (String(path).endsWith('/forecast/preview')) {
      s.previews++;
      if (!firstPreview && response.ok) firstPreview=(await response.clone().json()).preview_id;
    }
    if (String(path).endsWith('/forecast/evaluate')) {
      s.saves++;
      if (drop) {drop=false; throw TypeError('已落盘后丢失响应');}
    }
    return response;
  };
  (async()=>{
    await wait(()=>memoryKey && summary.getAttribute('aria-busy')==='false','首页');
    const scope=AnalysisMode.capture();
    const apiRead=path=>api(path,'GET',undefined,undefined,scope);
    assert($('home-summary-status').textContent.includes('同步') && !summary.childElementCount,'冷启动出现不完整统计');
    progress=2;
    $('home-review').click();
    await wait(()=>progress<1 || !$('forecast-refresh').disabled,'分批核验未继续');
    assert(progress===0,'首次核验要求逐批手工点击');
    await page(20);
    assert($('forecast-list-status').textContent.includes('共 24 条'),'总数随页变化');
    $('review-next').click(); await page(4);
    assert(document.activeElement===$('forecast-list-status'),'翻页后焦点未移到新一页');
    $('review-stats').click();
    await wait(()=>onList() && list.querySelector('.review-group'),'次页转历史表现');
    $('review-stats').click(); await page(4);
    assert($('review-page').textContent.includes('2'),'从历史表现返回后丢失分页');
    const row=list.querySelector('article'), key=row.dataset.forecast;
    row.querySelector('button').focus();
    row.querySelector('button').click();
    await wait(()=>$('observation-method'),'次页详情');
    click(detail,'返回预测列表');
    await page(4);
    assert(document.activeElement===row.querySelector('button'),'详情返回后焦点丢失');
    assert($('review-page').textContent.includes('2') && list.firstElementChild.dataset.forecast===key,'返回错误页');
    $('review-prev').click(); await page(20);
    s.checks.push('冷启动不显示部分总数，翻页和返回位置');
    enter();
    await wait(()=>summary.querySelector('[data-review-state="due"]'),'首页统计');
    const counts=()=>[...summary.querySelectorAll('strong')].map(n=>n.textContent).join(',');
    assert(counts()==='1,21,2' && summary.querySelectorAll('.review-recent button').length===2,'三态汇总');
    await shot('review-home');
    summary.querySelector('[data-review-state="due"]').click();
    await page(20);
    set('review-subject','600519');
    set('review-start','2000-01-01');
    set('review-end','2099-12-31');
    $('review-search').requestSubmit(); await page(1);
    assert(list.textContent.includes('600519.SH') && list.textContent.includes('110 CNY'),'筛选值或单位错误');
    assert(list.textContent.includes('15:00:00（上海）') && list.querySelector('button').getAttribute('aria-label').includes('15:00:00（上海）'),
      '筛选和目标时点没有统一为上海时间');
    assert(ForecastReview.stamp('2026-12-17T16:09:03.000012Z')==='2026/12/18 00:09:03.000012（上海）' &&
      ForecastReview.stamp('2026-12-18T07:09:03-02:00').endsWith('17:09:03（上海）'),'跨日、偏移量或小数秒显示错误');
    await shot('review-list');
    fail=true;
    $('forecast-refresh').click();
    await wait(()=>$('forecast-list-status').textContent.includes('读取失败'),'失败提示');
    $('forecast-refresh').click(); await page(1);
    set('review-subject','999999');
    $('review-search').requestSubmit(); await page(0);
    assert($('forecast-list-status').textContent.includes('暂无匹配'),'空状态');
    set('review-subject','600519'); $('review-search').requestSubmit(); await page(1);
    s.checks.push('首页真实汇总、代码和上海日期筛选、断网重试、空结果');
    const open=async()=>{
      list.querySelector('button').click();
      await wait(()=>$('observation-method') && !$('forecast-detail').hidden,'到期详情');
    };
    await open();
    assert(!s.previews && !s.saves && !$('observation-value').value,'查看详情写入或带入实际值');
    assert(detail.querySelector('.kv').textContent.includes('15:00:00（上海）') &&
      q('.observation-preview').textContent.includes('15:00:00（上海）'),'详情和表单没有按筛选时区显示');
    click(detail,'查看原报告');
    const report=await wait(()=>q('dialog[open] iframe.wfchat-report'),'原报告');
    assert(report.getAttribute('sandbox')==='' && report.srcdoc.includes('600519.SH'),'报告未隔离');
    report.closest('dialog').close();
    click(detail,'返回原任务');
    await wait(()=>location.hash.includes('browser-due') && !$('record-detail').hidden && $('record-detail').textContent.includes('查看预测归档'),'原任务');
    click($('record-detail'),'查看预测归档');
    await wait(()=>$('observation-method') && !$('forecast-records').hidden,'原任务回看归档');
    s.checks.push('回看隔离原报告、原任务和关联归档');
    q('.observation-preview').open=true;
    set('observation-value','9876');
    enter();
    assert(!$('observation-value') && !detail.childElementCount,'离开记录页后观测仍留在 DOM');
    q('button[data-view="records"]').click();
    await wait(()=>$('observation-method') && !detail.hidden,'恢复记录页');
    assert(!$('observation-value').value && $('review-subject').value==='600519','返回后残留观测或筛选丢失');
    q('.observation-preview').open=true;
    $('observation-preview').click();
    await wait(()=>$('observation-status').textContent.includes('实际观测值'),'空值校验');
    set('observation-value','111');
    $('observation-at-target').click();
    set('observation-source','本机合成观测 · 浏览器复盘');
    await shot('review-form');
    $('observation-preview').click(); await wait(()=>$('observation-save'),'预览');
    assert($('observation-result').textContent.includes('未保存'),'预览缺少标记');
    const fields=$('observation-result').querySelector('dl.kv').textContent;
    const matches=q('#observation-result .desktop-match-list');
    assert(matches && ['不复权收盘价','合成数据','15:00:00（上海）'].every(part=>matches.textContent.includes(part)) &&
      [...matches.querySelectorAll('dd')].every(item=>item.textContent.startsWith('一致')),'桌面核对表与预览口径不一致');
    assert(fields.includes('不复权收盘价') && fields.includes('15:00:00（上海）') &&
      $('observation-result').querySelector('details').textContent.includes($('observation-available').value),
      '预览缺少中文口径、本地化显示或原始时间');
    set('observation-value','112');
    assert(!$('observation-save') && $('observation-result').hidden,'编辑未使预览失效');
    $('observation-preview').click(); await wait(()=>$('observation-save'),'再次预览');
    assert($('observation-result').textContent.includes('绝对误差：2 CNY') &&
      !(await apiRead('tasks/browser-due/forecast')).evaluations.length,'预览数值或只读错误');
    await shot('review-preview');
    conflict=true;
    $('observation-save').click();
    await wait(()=>$('observation-status').textContent.includes('重新预览'),'历史冲突提示');
    assert(!$('observation-save') && $('observation-value').value==='112','冲突后保留旧的保存入口或丢失输入');
    assert(s.conflict && !(await apiRead('tasks/browser-due/forecast')).evaluations.length,'过期预览写入了回执');
    $('observation-preview').click(); await wait(()=>$('observation-save'),'冲突后重试预览');
    drop=true;
    const save=$('observation-save');
    save.click(); save.click();
    await wait(()=>$('observation-status').textContent.includes('未确认保存结果'),'保存中断');
    assert(s.saves===1 && $('observation-value').value==='112','重复提交或丢失输入');
    save.click();
    await wait(()=>q('.forecast-receipt') && !$('forecast-refresh').disabled,'正式回执');
    const view=await apiRead('tasks/browser-due/forecast');
    s.receipt=view.evaluations[0].evaluation_id;
    assert(view.evaluations.length===1 && s.saves===2 && detail.textContent.includes(s.receipt),'重试产生多个回执');
    assert(!Object.values(localStorage).some(v=>v.includes('本机合成观测')),'观测泄露至草稿');
    q('.forecast-receipt summary').click();
    assert(q('.forecast-receipt .mono').checkVisibility(),'回执标识不可见');
    assert(q('.forecast-receipt h4').textContent.includes('（上海）') &&
      q('.forecast-receipt details').textContent.includes(view.evaluations[0].evaluated_at),'保存时间缺少明确时区或原文');
    await shot('review-receipt');
    click(detail,'返回预测列表'); await page(0);
    assert($('review-subject').value==='600519','筛选丢失');
    s.checks.push('表单显式录入、编辑使预览失效、重复点击、落盘响应丢失后幂等恢复');
    await filter('evaluated'); await page(3);
    $('review-stats').click();
    await wait(()=>q('.review-group details'),'月度比较');
    q('.review-group details').open=true;
    assert(list.textContent.includes('数值样本 3') && list.textContent.includes('基准 RMSE'),'统计和样本');
    const group=q('.review-group');
    assert(group.textContent.includes(view.record.prediction.model_version) && group.textContent.includes(view.record.definition.timezone),'分组缺少模型和时区');
    assert(group.querySelectorAll('table tbody tr').length>=3 && group.querySelectorAll('table th[scope="col"]').length>=3,'同批误差对照或月份缺失');
    if (document.documentElement.dataset.theme!=='dark') $('theme-toggle').click();
    await wait(()=>document.documentElement.dataset.theme==='dark','深色');
    await shot('review-stats');
    $('review-stats').click(); await page(3);
    s.checks.push('月度统计、基准和历史回看');
    for (let i=0;i<12;i++) {
      const start=performance.now();
      await open();
      click(detail,'返回预测列表');
      await page(3);
      s.timings.push({ms:performance.now()-start,nodes:document.querySelectorAll('*').length,heap:performance.memory?.usedJSHeapSize});
    }
    assert(s.timings.at(-1).nodes<=s.timings[1].nodes+2,'重复返回后 DOM 累积');
    enter(); await wait(()=>counts()==='1,20,3','保存后首页');
    summary.querySelector('.review-recent button').click();
    await wait(()=>!detail.hidden && detail.textContent.includes(s.receipt),'最近回执');
    assert(!queries,'未经授权即查询行情');
    q('.observation-preview').open=true;
    set('observation-method','market');
    const query=await wait(()=>$('observation-query'),'核对来源');
    assert(!queries && !$('observation-value').value,'核对来源时发生查询或自动填充');
    query.click(); query.click();
    assert(queries===1,'授权点击未发起唯一查询');
    await wait(()=>$('observation-adopt'),'候选观测');
    assert($('observation-status').textContent.includes('采用') && !$('observation-status').textContent.includes('已变化'),
      '候选尚未采用时提示了错误的下一步');
    assert(queries===1 && $('observation-market').textContent.includes('130 CNY') &&
      $('observation-market').textContent.includes('合成数据') && !$('observation-save'),'候选标记或重复触发');
    await shot('review-market');
    $('observation-preview').click();
    assert($('observation-status').textContent.includes('明确采用'),'未采用即可预览');
    $('observation-adopt').click(); $('observation-preview').click();
    await wait(()=>$('observation-save'),'行情预览');
    assert($('observation-result').textContent.includes('绝对误差：20 CNY') &&
      (await apiRead('tasks/browser-due/forecast')).evaluations.length===1,'候选预览误写归档或评分不符');
    assert($('observation-result').textContent.includes('本次日线查询') &&
      $('observation-result').textContent.includes('采集时间'),'行情预览缺少采集依据');
    await shot('review-daily-preview');
    $('observation-save').click();
    await wait(()=>detail.querySelectorAll('.forecast-receipt').length===2 && !$('forecast-refresh').disabled,'正式追加行情回执');
    const history=(await apiRead('tasks/browser-due/forecast')).evaluations;
    assert(history.length===2 && history[0].evaluation_id===s.receipt && history[1].observation.value===130 &&
      history[1].observation.source.includes('授权日线核对') && queries===1,'行情核对覆盖手工回执或重复查询');
    assert(history[0].schema_version==='1' && !history[0].market_evidence &&
      history[1].schema_version==='2' && history[1].market_evidence?.source_id==='market_tencent',
      '手动观测与授权行情回执没有按来源区分');
    const price=q('.forecast-receipt'), proof=history[1].market_evidence;
    price.querySelector('summary').click();
    assert(price.textContent.includes('首次保存的日线查询') && price.textContent.includes('首选来源') &&
      price.textContent.includes(proof.collected_at) && price.textContent.includes(proof.queried_at) &&
      price.textContent.includes(ForecastReview.stamp(proof.collected_at)) && price.querySelector('.mono').checkVisibility(),
      '日线回执缺少来源与原始采集时点');
    await shot('review-daily-receipt');
    s.checks.push('显式行情授权、采用、预览、确认、采集依据和两条回执并存');
    enter();
    await wait(()=>counts()==='1,20,3','回到首页');
    hold=true; $('home-refresh').click(); await wait(()=>release,'挂起汇总');
    const other=await api('memory/access','POST',{},undefined,scope);
    await useMemoryKey(other.key,{owner:other.owner});
    release();
    if (document.body.dataset.view!=='home') enter();
    await wait(()=>counts()==='0,0,0','切换身份');
    assert(!list.childElementCount && !detail.childElementCount && !summary.querySelector('.review-recent'),'其他身份泄露回执');
    s.checks.push('反复打开和返回、最近评价入口及身份切换后迟到响应');
    s.stage='passed';
  })().catch(e=>{s.stage='failed';s.error=String(e);s.stack=e.stack;}).finally(()=>{window.fetch=original;});
})();
