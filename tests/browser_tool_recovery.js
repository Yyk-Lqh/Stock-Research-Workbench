/* Run only with the isolated recovery fixture and gstack /browse. */
(()=>{
  if(location.origin!=='http://127.0.0.1:19614')throw Error('Use the recovery fixture');
  const assert=(value,message)=>{if(!value)throw Error(message);};
  const wait=async(fn,label)=>{
    for(let i=0;i<310;i++){
      const value=await fn();
      if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,65));
    }
    throw Error('Timed out: '+label);
  };
  const stage=async name=>{
    window.recoveryQA={stage:name};
    await wait(()=>window.recoveryContinue===name,'capture '+name);
  };
  const set=(field,value)=>{
    field.value=value;
    assert(field.value===value,'Missing '+value);
    field.dispatchEvent(new Event('input',{bubbles:true}));
  };
  const click=(host,title)=>{
    const el=[...host.querySelectorAll('button')].find(b=>b.textContent.trim()===title && !b.disabled && b.offsetWidth);
    assert(el,'Missing '+title);
    el.click();
  };
  const editor=()=>$('desktop-node-config');
  const field=key=>editor().querySelector('[data-config-key="recovery.'+key+'"]');
  const card=id=>document.querySelector('[data-workflow-node="'+id+'"]');
  const trace=()=>$('desktop-node-runtime').querySelector('.tt-panel');
  const select=id=>card(id).dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));
  const run=async value=>{
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>document.querySelector('[data-workflow-run-form][open] form'),'run form');
    set(form.elements.message,value);
    form.requestSubmit();
    await wait(()=>document.querySelector('[data-workflow-surface=run][aria-pressed=true]'),'timeline');
    select('fetch');
  };
  window.recoveryQA={stage:'starting'};
  (async()=>{
    await wait(()=>memoryKey && consoleConfigState==='ready','identity');
    applyTheme('light',false);
    const services=await api('mcp');
    const read=name=>({binding:services.find(s=>s.name===name).id+':get_context',bindings:[{name:'subject',source:'start.message'}]});
    const node=(id,type,label,config)=>({id,data:{type,label,config}});
    const edge=(source,target,output='value')=>({source,target,output});
    const graph={version:2,nodes:[
      node('start','input','研究问题',{fields:[]}),
      node('fetch','tool','主资料查询',{...read('演示资料'),recovery:{empty:true,error:true}}),
      node('normal','output','正常输出',{source:'fetch.value',format:'json'}),
      node('empty','output','提示补充资料',{source:'fetch.empty',format:'json'}),
      node('backup','tool','备用资料查询',read('备用资料')),
      node('summary','template','整理备用事实',{mode:'jinja2',bindings:[{name:'data',source:'backup.value'}],
        template:'备用资料 · {{ data.subject }}{% for fact in data.facts %}\n{{ fact.name }} {{ fact.value }} {{ fact.unit }} [{{ fact.id }} · {{ fact.source }}]{% else %}\n无可用事实{% endfor %}'}),
      node('reply','answer','备用资料报告',{template:'{{summary.value}}'}),
      node('other','output','报告存档',{format:'json',fields:[{name:'summary',type:'text',required:true,source:'summary.value'}]})],
      edges:[edge('start','fetch'),edge('fetch','normal'),edge('fetch','empty','empty'),edge('fetch','backup','error'),edge('backup','summary'),edge('summary','reply'),edge('reply','other')]};
    const positions=[[40,220],[320,220],[620,80],[620,250],[620,430],[905,430],[1190,430],[1475,430]];
    graph.nodes.forEach((n,i)=>{const [x,y]=positions[i];n.position={x,y};});
    const flow=await api('workflows/definitions','POST',{graph,name:'研究资料故障恢复'},undefined,{...AnalysisMode.capture(),mode:'professional'});
    ConsoleNavigation.navigate('workflow-canvas');
    assert(DesktopWorkbench.useDefinition(flow) && DesktopWorkbench.focusReference('fetch'),'open graph');
    await wait(()=>editor().querySelector('.tm-schema')?.textContent.includes('subject'),'tool schema');
    set(field('empty'),'normal');
    assert(field('path').disabled,'hidden path still active');
    set(field('empty'),'branch');
    set(field('path'),'facts');
    set(field('timeout'),'10');
    set(field('retries'),'1');
    set(field('interval_ms'),'200');
    set(field('error'),'branch');
    editor().querySelector('[type=submit]').click();
    const rule=()=>DesktopWorkbench.canvasSnapshot().graph.nodes.find(n=>n.id==='fetch').data.config.recovery;
    await wait(()=>rule().interval_ms===200 && rule().path==='facts','save policy');
    assert(await DesktopWorkbench.checkWorkflow({requireClean:true}),'invalid recovery graph');
    assert(card('fetch').querySelector('.out[data-port=error]') && card('fetch').querySelector('.out[data-port=empty]'),'missing ports');
    DesktopWorkbench.fitCanvas();
    assert(card('fetch').textContent.includes('成功'),'success outlet label');
    field('timeout').scrollIntoView({block:'center'});
    await stage('recovery-editor');
    $('desktop-node-test').click();
    const debug=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open]'),'debug dialog');
    assert(debug.textContent.includes('最多重试 1 次'),'retry disclosure');
    await stage('recovery-debug');
    click(debug,'关闭');
    await run('FIXTURE.SZ');
    await wait(()=>trace()?.textContent.includes('异常出口'),'failure route');
    assert(trace().textContent.includes('2 次调用') && trace().textContent.includes('等待 200 ms') &&
      trace().textContent.includes('连接失败') && $('desktop-node-runtime').textContent.includes('MCP_UNAVAILABLE'),'missing attempts');
    await wait(()=>trace()?.querySelector('.tr-route button'),'downstream link');
    trace().scrollIntoView({block:'start'});
    await stage('recovery-retry');
    trace().querySelector('.tr-route button').click();
    await wait(()=>trace()?.textContent.includes('FIXTURE.SZ') && $('desktop-node-runtime').querySelector('.tm-json')?.textContent.includes('mcp-close'),'backup output');
    assert(trace().textContent.includes('1 次调用'),'backup called more than once');
    trace().scrollIntoView({block:'start'});
    await stage('recovery-backup');
    select('other');
    const report=await wait(()=>[...$('desktop-node-runtime').querySelectorAll('details[open]')].find(node=>
      node.textContent.includes('备用资料 · FIXTURE.SZ') && node.textContent.includes('10.2 CNY [mcp-close · mock]')),'backup report');
    report.scrollIntoView({block:'center',behavior:'instant'});
    await wait(()=>[...$('desktop-node-runtime').querySelectorAll('button')].find(node=>
      node.textContent==='查看流程输出' && node.offsetWidth),'show outputs');
    click($('desktop-node-runtime'),'查看流程输出');
    const output=await wait(()=>document.querySelector('dialog[open] .wfchat-answer'),'rendered fallback report');
    assert(output.textContent.includes('备用资料 · FIXTURE.SZ') && output.textContent.includes('10.2 CNY [mcp-close · mock]'),'missing citation');
    await stage('recovery-report');
    output.closest('dialog').close();
    document.querySelector('[data-workflow-surface=edit]').click();
    await run('NO-DATA');
    await wait(()=>trace()?.textContent.includes('空结果出口'),'empty route');
    assert(trace().textContent.includes('1 次调用') && trace().textContent.includes('未取得数据') && $('desktop-node-runtime').textContent.includes('TOOL_EMPTY'),'empty retry');
    trace().scrollIntoView({block:'start'});
    await stage('recovery-empty');
    select('backup');
    assert(!trace(),'backup was called for empty result');
    const scope={...AnalysisMode.capture(),mode:'professional'};
    const call=(path,method='GET',body)=>api(path,method,body,undefined,scope);
    graph.nodes[1].data.config.recovery=rule();
    const saved=await call('workflows/definitions','POST',{name:'重试时间线验收',graph});
    ConsoleNavigation.navigate('tools');
    await wait(()=>$('history-toggle').getClientRects().length,'history toggle');
    $('history-toggle').click();
    const panel=$('tool-history'), form=panel.querySelector('form');
    async function inspect(message,recovered) {
      const task=await call('workflows/definitions/'+saved.id+'/runs','POST',{
        key:crypto.randomUUID(),revision:saved.revision,message,parameters:{}});
      const data=await wait(async()=>{
        const run=await call('tasks/'+task.id);
        return run.status.state==='completed' && run.artifacts[0].parts[0].data;
      },'saved retry task');
      const [output]=data.workflow_outputs;
      assert(data.workflow_outputs.length===1 && output.node===(recovered?'normal':'other'),'wrong report route');
      if(!recovered) assert(output.value.summary.includes('备用资料 · '+message) && output.value.summary.includes('[mcp-close · mock]') &&
        data.workflow_replies.length===1 && data.workflow_replies[0].value===output.value.summary,'missing backup citation');
      else assert(!data.workflow_replies?.length,'fallback answer appeared on successful retry');
      form.elements.task.value=task.id;
      form.elements.step.value='fetch';
      form.requestSubmit();
      const calls=await wait(()=>{
        const buttons=panel.querySelectorAll('[data-call]');
        if (buttons.length===2) return buttons;
      },'two attempts in history');
      const locate=calls[1];
      locate.closest('details').open=true;
      const original=window.fetch;
      let reads=0;
      window.fetch=(url,options)=>{
        if (String(url).includes('/runs/'+task.id+'?call=')) reads++;
        return original(url,options);
      };
      try {
        locate.click();
        const dialog=await wait(()=>document.querySelector('dialog.workflow-call-location[open]:has(.call-timeline)'),'timeline dialog');
        const list=dialog.querySelector('.call-timeline'), info=dialog.querySelector('.revision-node');
        const buttons=list.querySelectorAll('button');
        const selected=i=>buttons[i].getAttribute('aria-pressed')==='true' &&
          info.textContent.includes('调用 #'+calls[1-i].dataset.call+' · ');
        assert(list.open && buttons.length===2 && selected(0),'initial selection');
        assert(buttons[0].parentNode.textContent.includes('重试间隔 200 ms') &&
          buttons[1].parentNode.textContent.includes(recovered?'重试调用成功 · 正常出口':'异常出口'),'wrong decisions');
        buttons[1].click();
        assert(selected(1) && info.textContent.includes('重试自 #'+locate.dataset.call),'missing retry link');
        buttons[0].click();
        assert(selected(0) && !info.textContent.includes('重试自') && reads===1,'selection caused a request');
        assert(!dialog.textContent.includes(message) && !dialog.textContent.includes('PRIVATE_FIXTURE') && info.textContent.includes('MCP_UNAVAILABLE'),'redaction');
        if (recovered) {
          buttons[1].click();
          assert(info.textContent.includes('节点已完成') && !info.textContent.includes('MCP_UNAVAILABLE'),'stale failure');
        }
        await stage(recovered?'call-recovered':'call-timeline');
        const jump=dialog.querySelector('[data-chain-node=backup]');
        if (recovered) assert(!jump && dialog.textContent.includes('已跳过'),'跳过的备用工具不应有调用');
        else {
          buttons[1].click();
          assert(jump && jump.parentNode.textContent.includes('已命中上游分支'),'缺少备用调用');
          jump.scrollIntoView({block:'center'});

          jump.click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('备用资料查询'),'备用节点');
          assert(dialog.querySelector('[data-chain-node=fetch]') && dialog.textContent.includes('原始调用 #'+locate.dataset.call),'未保留上游或原记录');
          await stage('call-chain');
          dialog.querySelector('[data-chain-back]').click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('重试自 #'+locate.dataset.call),'返回重试');
          assert(dialog.querySelector('.call-timeline').open && form.elements.task.value===task.id,'展开或筛选状态丢失');
          const next=dialog.querySelector('[data-chain-node=backup]');
          next.scrollIntoView({block:'center'});
          const offset=dialog.scrollTop;
          next.click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('备用资料查询'),'再次定位');
          dialog.querySelector('[data-chain-back]').click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('重试自 #'+locate.dataset.call),'窄屏返回');
          assert(offset>0 && Math.abs(offset-dialog.scrollTop)<2,'窄屏返回滚动位置变化 '+offset+' / '+dialog.scrollTop);
          dialog.querySelector('[data-chain-node=backup]').click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('备用资料查询'),'恢复前重新进入备用');
          [...dialog.querySelectorAll('button')].find(btn=>btn.textContent==='恢复原调用').click();
          await wait(()=>dialog.querySelector('.revision-node')?.textContent.includes('调用 #'+locate.dataset.call+' · '),'原始调用');
          assert(reads===7,'额外读取');
        }
        dialog.close();
      } finally {
        window.fetch=original;
      }
      const reloaded=await call('tasks/'+task.id);
      assert(JSON.stringify(reloaded.artifacts[0].parts[0].data.workflow_outputs)===JSON.stringify(data.workflow_outputs),'history changed report');
      return {task:task.id,report:recovered?undefined:output.value.summary,calls:[...calls].reverse().map(el=>el.dataset.call),reads};
    }
    const fallback=await inspect('FIXTURE.SZ',false);
    const recovered=await inspect('TRANSIENT',true);
    window.recoveryQA={stage:'passed',primaryAttempts:2,backupAttempts:1,emptyAttempts:1,emptyBackup:false,fallback,recovered};
  })().catch(error=>{window.recoveryQA={stage:'failed',error:error.stack};});
})()
