/* Run only through gstack /browse in the temporary recovery workspace. */
(() => {
  if(location.origin!=='http://127.0.0.1:19593')throw Error('仅限本地回放夹具');
  const qa=window.replayQA={stage:'running',checks:[],restores:0,runs:0};
  const assert=(ok,msg)=>{if(!ok)throw Error(msg);};
  const layer=()=>document.querySelector('dialog.workflow-chat-dialog[open]');
  const wait=async (fn,name,ms=20000)=>{
    const end=performance.now()+ms;
    while(performance.now()<end){
      const value=await fn();
      if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,65));
    }
    throw Error(name+' · '+($('notice')?.textContent || '')+' · '+(layer()?.textContent.slice(-240) || ''));
  };
  const button=(host,name)=>[...host.querySelectorAll('button')].find(el=>el.textContent.startsWith(name) && !el.disabled);
  const press=(host,name)=>{
    const control=button(host,name);
    assert(control,'未找到 '+name);
    control.click();
    return control;
  };
  const request=(path='',method='GET',body)=>api('workflows/definitions'+path,method,body,undefined,
    {...AnalysisMode.capture(),mode:'professional'});
  const change=(el,value)=>{el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}));};
  const shots=async name=>{
    qa.stage=name;
    await wait(()=>window.replayContinue===name,'等待布局取证 '+name,130000);
  };
  window.measureReview=()=>{
    applyTheme(qa.stage==='replay-restore'?'light':'dark',{animate:false});
    const host=layer();
    const controls=[...host.querySelectorAll('button,summary,input,select')].filter(el=>el.checkVisibility() && !el.disabled);
    const blocked=[];
    for(const el of controls){
      el.scrollIntoView({block:'center',behavior:'instant'});
      const r=el.getBoundingClientRect();
      const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
      if(r.left< -1 || r.right>innerWidth+1 || r.width<1 || !el.contains(hit))
        blocked.push(el.getAttribute('aria-label') || el.textContent.slice(0,32));
    }
    const focus=qa.stage==='replay-restore'?button(host,'确认恢复'):host.querySelector('[data-diagnostic=each]');
    focus.scrollIntoView({block:'center',behavior:'instant'});
    return JSON.stringify({controls:controls.length,blocked,overflow:Math.max(host.scrollWidth-host.clientWidth,
      document.documentElement.scrollWidth-innerWidth)});
  };
  const fetch=window.fetch;
  window.fetch=(url,opts)=>{
    if(opts?.method==='POST'){
      if(String(url).endsWith('/restore'))qa.restores++;
      if(String(url).endsWith('/runs'))qa.runs++;
    }
    return fetch(url,opts);
  };
  (async()=>{
    const invalid=await wait(()=>document.querySelector('[data-invalid-flow]'),'损坏版本卡片');
    assert(!invalid.textContent.includes('PRIVATE') && invalid.querySelectorAll('button').length===1,'损坏卡片暴露内容或操作');
    const item=(await request()).items.find(row=>row.invalid);
    assert(item && !item.runnable && !item.graph.nodes.length,'损坏版本可执行');
    const path='/'+item.id;
    const [broken,good,first]=(await request(path+'/revisions')).items;
    press(invalid,'查看版本记录');
    const panel=layer();
    const source=await wait(()=>button(panel,'版本 · '+good.revision.slice(0,8)),'可恢复的版本');
    assert(panel.querySelector('[data-invalid-revision]') && !panel.textContent.includes('PRIVATE'),'缺少版本损坏说明');
    press(panel,'对比两个版本');
    const to=panel.querySelector('[data-revision=to]');
    assert(to.options.length===2 && to.value===good.revision && to.options[0].text.includes('最新可用') &&
      panel.querySelector('[data-revision=from]').value===first.revision,'误选损坏版本');
    press(panel,'查看版本');
    source.click();
    const restore=await wait(()=>button(panel,'恢复此版本'),'可用版本恢复');
    assert(!panel.querySelector('.wfcat-revision-diff'),'不应对比损坏版本');
    restore.click();
    assert(restore.textContent==='确认恢复' && !qa.restores,'恢复前未确认');
    await shots('replay-restore');
    restore.click();restore.click();
    const card=await wait(()=>document.querySelector('.wfcat-card[aria-label="并行样本核算"]'),'恢复后目录');
    const [saved,kept,original,oldest]=(await request(path+'/revisions')).items;
    assert(qa.restores===1 && saved.restored_from===good.revision && kept.invalid && kept.revision===broken.revision &&
      original.revision===good.revision && oldest.revision===first.revision && !qa.runs,'未保留版本顺序或意外执行');
    qa.checks.push('损坏版本只读，排除对比，双击恢复只新增一版');
    const run=async items=>{
      const task=await request(path+'/runs','POST',{revision:saved.revision,key:crypto.randomUUID(),message:'PRIVATE_INPUT',
        parameters:{items},conversation:false});
      await wait(async()=>{
        const receipt=await request(path+'/runs/'+task.id);
        const state=receipt.task.status.state;
        assert(!['failed','canceled'].includes(state),'任务未完成 '+state);
        return state==='completed';
      },'等待本机并行核算');
      return task.id;
    };
    const regular=await run([2,3,6]), recovered=await run([3,0,'PRIVATE_TYPE']);
    press(card,'版本记录');
    const current=await wait(()=>button(layer(),'当前 · '+saved.revision.slice(0,8)),'新版本记录');
    current.click();
    const host=await wait(()=>layer().querySelector('.revision-runs'),'历史回放');
    press(host,'对照历史运行');
    const select=host.querySelector('select');
    await wait(()=>select.options.length===3,'两次历史运行');
    change(select,regular);
    await wait(()=>host.querySelector('[data-diagnostic=each]')?.textContent.includes('完成 3'),'三项成功');
    press(host,'设为对照');
    change(select,recovered);
    const each=await wait(()=>host.querySelector('[data-diagnostic=each]'),'异常子流程证据');
    assert(['子流程执行有变化','原重试 0 次','重试 1','轮次 3','完成 2','失败 1','采用默认值 1'].every(x=>each.textContent.includes(x)),
      '子流程证据不完整 '+each.textContent);
    const scope=host.querySelector('select[aria-label="筛选运行节点"]');
    for(const filter of ['attention','changed']){
      change(scope,filter);
      assert(!each.hidden && host.querySelector('[data-diagnostic=start]').hidden,'过滤错误 '+filter);
    }
    each.open=true;
    assert(!layer().textContent.includes('PRIVATE'),'诊断泄漏了输入');
    await shots('replay-subgraph');
    qa.checks.push('两次运行并排核对，轮次、重试、默认值和失败数可检索');
    layer().close();
    card.click();
    await wait(()=>DesktopWorkbench.canvasSnapshot()?.definition?.id===item.id,'打开已恢复画布');
    await DesktopWorkbench.openRecordedRun(item.id,recovered);
    const find=await wait(()=>document.querySelector('[data-canvas-tool=find]'),'历史查找入口');
    find.click();
    const search=await wait(()=>document.querySelector('dialog.workflow-node-find[open]'),'只读查找');
    assert(search.textContent.includes('本次运行'),'查找对象错误');
    const query=search.querySelector('input');
    change(search.querySelector('select'),'iteration');
    query.value='并行 each';
    query.dispatchEvent(new Event('input'));
    const hit=search.querySelector('[data-find-node=each]');
    assert(hit && search.querySelectorAll('[data-find-node]').length===1,'类型与关键字未共同过滤');
    const status=hit.textContent.split(' · ').at(-1);
    assert(['已完成','降级完成'].includes(status),'缺少历史状态 '+status);
    query.value=status;
    query.dispatchEvent(new Event('input'));
    query.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
    await wait(()=>!search.open && document.activeElement?.dataset.workflowNode==='each','定位历史节点焦点');
    const banner=await wait(()=>document.querySelector('#desktop-node-runtime .workflow-agent-run-banner'),'运行状态摘要');
    function luminance(color){
      const linear=color.match(/[\d.]+/g).slice(0,3).map(part=>{
        const n=Number(part)/255;
        return n<=.04045?n/12.92:((n+.055)/1.055)**2.4;
      });
      return .2126*linear[0]+.7152*linear[1]+.0722*linear[2];
    }
    qa.contrast={};
    for(const theme of ['light','dark']){
      applyTheme(theme,{animate:false});
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const bg=luminance(getComputedStyle(banner).backgroundColor);
      const ratios=[...banner.querySelectorAll('small,strong')].map(el=>{
        const fg=luminance(getComputedStyle(el).color);
        return (Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
      });
      qa.contrast[theme]=Math.min(...ratios);
      assert(ratios.length>=4 && qa.contrast[theme]>=4.5,theme+' 运行状态信息对比度不足');
    }
    assert(qa.restores===1 && qa.runs===2,'查看或定位产生新运行');
    qa.checks.push('只读运行按状态、类型和名称查找，键盘跳转，全程没有重跑');
    qa.stage='passed';
  })().catch(error=>{qa.stage='failed';qa.error=String(error);qa.stack=error.stack;}).finally(()=>{window.fetch=fetch;});
})();
