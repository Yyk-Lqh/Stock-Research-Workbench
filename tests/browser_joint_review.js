/* Browser evidence from a temporary workspace. Only the loopback test provider may receive the synthetic packet. */
(() => {
  if (location.origin !== 'http://127.0.0.1:19592') throw Error('仅限本地联合复核夹具');
  const qa=window.jointQA={stage:'running',checks:[],submitted:[],actions:[]};
  const messages=()=>$('workflow-chat-messages');
  const input=key=>$('workflow-chat-input-'+key);
  const action=(host,name)=>[...host.querySelectorAll('button')].find(b=>b.textContent.trim()===name && b.checkVisibility());
  const pending=()=>messages()?.querySelector('form.workflow-human-action');
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const wait=async (fn,label,ms=30000)=>{
    const end=performance.now()+ms;
    while(performance.now()<end){
      const found=fn();
      if(found)return found;
      await new Promise(resolve=>setTimeout(resolve,60));
    }
    throw Error([label,$('notice').textContent,$('workflow-chat-feedback')?.textContent,messages()?.textContent.slice(-150)].join(' · '));
  };
  const set=(el,value)=>{
    el.value=value;
    assert(el.value===value,'字段不接受 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
  };
  const shots=async stage=>{
    qa.stage=stage;
    await wait(()=>window.jointContinue===stage,'截图 '+stage,110000);
  };
  const keys={symbol:'600519.SH',as_of:'2025-11-26',source:'合成三季报 · 第 2 页',claim:'回款改善',
    evidence:'合成经营现金流为 120 万元，上期为 100 万元。'};
  const reveal=()=>{$('workflow-chat-inputs').open=true;};
  const realFetch=window.fetch;
  const packets=[];
  window.fetch=async (url,options)=>{
    if(options?.method==='POST'){
      if(String(url).endsWith('/stock-joint-review/runs')){
        const packet=JSON.parse(options.body);
        qa.submitted.push(packet.parameters?.share);
        packets.push(packet);
        if(packets.length===4){
          const response=await realFetch(url,options);
          assert(response.ok,'回执丢失前提交未受理');
          throw Error('模拟已受理但回执中断');
        }
      }
      if(String(url).endsWith('/continue'))qa.actions.push(JSON.parse(options.body).action);
    }
    return realFetch(url,options);
  };
  window.measureReview=()=>{
    applyTheme(qa.stage==='review-decision'?'dark':'light',{animate:false});
    const host=qa.stage==='review-share'?$('workflow-chat-parameters'):pending();
    const blocked=[], controls=[...host.querySelectorAll('input,textarea,button,select')].filter(el=>el.checkVisibility());
    for(const el of controls){
      el.scrollIntoView({behavior:'instant',block:'center'});
      const r=el.getBoundingClientRect();
      if(!r.width || r.left< -1 || r.right>innerWidth+1 || !el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)))
        blocked.push(el.id||el.dataset.action||el.tagName);
    }
    (qa.stage==='review-share'?input('share'):host.querySelector('textarea')).scrollIntoView({behavior:'instant',block:'center'});
    for(const mark of host.querySelectorAll('.workflow-required')){
      const box=mark.closest('label').getBoundingClientRect(), star=mark.getBoundingClientRect();
      if(star.top<box.top-1 || star.bottom>box.bottom+1 || star.right>box.right+1)blocked.push('必填标记错位');
    }
    if(innerWidth<=780 && $('workflow-chat-aside').getBoundingClientRect().bottom>$('workflow-chat-thread').getBoundingClientRect().top)
      blocked.push('历史入口遮挡对话');
    return JSON.stringify({blocked,controls:controls.length,overflow:Math.max(document.documentElement.scrollWidth-innerWidth,host.scrollWidth-host.clientWidth)});
  };
  async function send(){
    $('workflow-chat-inputs').open=false;
    const submit=await wait(()=>!$('workflow-chat-send').disabled && $('workflow-chat-send'),'发送');
    submit.click();
  }
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready','初始化');
    const card=await wait(()=>[...document.querySelectorAll('.wfcat-card')].find(el=>el.querySelector('h3')?.textContent==='研究与风控联合复核'),'联合复核模板');
    const use=await wait(()=>action(card,'在对话中使用'),'进入对话');
    use.click();
    await wait(()=>input('share'),'授权项');
    reveal();
    for(const [key,value] of Object.entries(keys))set(input(key),value);
    assert(input('share').value==='false','授权未默认关闭');
    await send();
    await wait(()=>messages().textContent.includes('本次未授权'),'未授权解释');
    qa.checks.push('默认拒绝时未调用模型');
    reveal();
    set(input('share'),'true');
    set(input('evidence'),keys.evidence+' 补充');
    assert(input('share').value==='false','证据变化沿用了原授权');
    set(input('evidence'),keys.evidence);
    await shots('review-share');
    set(input('share'),'true');
    await send();
    const first=await wait(pending,'退回补证');
    assert(input('share').value==='false','已发送材料的授权沿用到下一轮');
    assert(first.textContent.includes('一次性因素') && first.textContent.includes('增加 20 万元') && first.textContent.includes(keys.source),
      '审批未见独立意见和原始证据');
    set(first.querySelector('textarea'),'请补同期应收账款');
    const reject=first.querySelector('[data-action=more_evidence]');
    reject.click();reject.click();
    await wait(()=>messages().textContent.includes('已退回补证') && !pending(),'退回回执');
    qa.checks.push('证据变更与提交清除授权，连续点击退回仅处理一次');
    reveal();
    assert(input('source').value===keys.source && input('share').value==='false','草稿来源丢失或旧授权恢复');
    set(input('share'),'true');
    await send();
    const decision=await wait(pending,'确认复核');
    const checks=[...decision.querySelectorAll('select')];
    assert(checks.length===2 && checks.every(el=>el.value==='false'),'人工核对项被自动确认');
    for(const field of checks)set(field,'true');
    set(decision.querySelector('textarea'),'现金流增加，回款仍需补证。');
    await shots('review-decision');
    decision.querySelector('[data-action=approve]').click();
    await wait(()=>messages().textContent.includes('已确认本轮复核记录') && !pending(),'确认回执');
    assert(messages().textContent.includes('现金流增加，回款仍需补证。'),'人工意见缺失');
    assert(JSON.stringify(qa.submitted)==='[false,true,true]' && qa.actions.join(',')==='more_evidence,approve','意外重复执行');
    qa.checks.push('主动核对两项、记录意见、确认并回看结果');
    reveal();
    set(input('share'),'true');
    await send();
    await wait(()=>$('workflow-chat-feedback').textContent.includes('模拟已受理') && !$('workflow-chat-resume').hidden,'保留未确认的提交');
    assert(input('share').value==='false','回执中断保留了草稿授权');
    $('workflow-chat-resume').click();
    await wait(pending,'恢复同一提交');
    assert(JSON.stringify(packets[3])===JSON.stringify(packets[4]),'恢复提交更换了原标识或材料');
    action(messages(),'取消运行').click();
    (await wait(()=>action(messages(),'重试此版本'),'取消后重试')).click();
    const layer=await wait(()=>document.querySelector('dialog.workflow-chat-dialog[open]'),'原材料重试确认');
    const shareAgain=layer.querySelector('input[type=checkbox]');
    assert(shareAgain && !shareAgain.checked,'重试沿用了共享选择');
    action(layer,'确认新建任务').click();
    assert(packets.length===5 && layer.open && document.activeElement===shareAgain,'未授权重试执行或未聚焦');
    shareAgain.click();
    action(layer,'确认新建任务').click();
    const retried=await wait(pending,'重新授权后新建任务');
    assert(packets.length===6 && new Set(packets.map(row=>row.key)).size===5 &&
      JSON.stringify(packets[5].parameters)===JSON.stringify(packets[3].parameters),'核准重试未生成独立任务');
    set(retried.querySelector('textarea'),'补充同期资料');
    retried.querySelector('[data-action=more_evidence]').click();
    await wait(()=>!pending() && !$('workflow-chat-send').disabled,'重试任务完成');
    assert(qa.actions.join(',')==='more_evidence,approve,more_evidence','重试审批回执数量错误');
    qa.checks.push('中断恢复复用同一标识，取消后重试需再次授权并使用新标识');
    qa.stage='passed';
  })().catch(err=>{qa.stage='failed';qa.error=String(err);qa.stack=err.stack;}).finally(()=>{window.fetch=realFetch;});
})();
