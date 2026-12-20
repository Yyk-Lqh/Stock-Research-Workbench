/* Check prediction settings from the current catalog in a disposable gstack console. */
(() => {
  if(location.hostname!=='127.0.0.1')throw Error('Use the disposable workflow fixture');
  const wait=async (check,message)=>{
    for(let i=0;i<180;i++){
      const value=check();if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,80));
    }
    throw Error(message);
  };
  window.predictionPanelsQA={stage:'starting'};
  (async()=>{
    await wait(()=>window.WorkflowChat && memoryKey,'Console not ready');
    const model=await api('models','POST',{name:'预测面板 Mock',provider:'mock'});
    const settings=await api('settings');
    await api('settings','PUT',{...settings,default_model_id:model.id});
    DesktopWorkbench.setMode('focus');
    const c=await api('workflows/catalog');
    $('workflow-canvas-nav').click();
    const systemCard=await wait(()=>[...document.querySelectorAll('.wfcat-card')]
      .find(card=>!card.closest('.workflow-catalog').hidden && card.querySelector('h3')?.textContent==='系统分析流程'),
      'System workflow card missing');
    systemCard.click();
    const graph=structuredClone(c.system);
    const original=DesktopWorkbench.canvasSnapshot().graph;
    const selectors={retrieval:'[name=binding]',merge:'[name=model]',chart:'[name=renderer]',report:'[name=renderer]',
      database:'[name=source]',tool:'[name=tool]'};
    const titles={input:'本轮资料',validation:'校验范围',forecast:'归档条件',knowledge:'检索条件',delivery:'发送条件'};
    async function checkPanel(node){
      const card=await wait(()=>document.querySelector(`[data-workflow-node="${node.id}"]`),'Missing card '+node.id);
      card.click();$('workflow-node-config-tab').click();
      const config=$('desktop-node-config'), kind=node.data.type;
      const inspector=$('desktop-workflow-inspector');
      await wait(()=>inspector.dataset.node===node.id && config.textContent.trim(),'Missing panel '+node.id);
      const variant=kind==='analysis'?'agent':'prediction';
      if(card.dataset.variant!==variant || inspector.dataset.variant!==variant || config.querySelector('select[name=type]'))
        throw Error('Legacy prediction editor is still visible for '+node.id);
      const selector=selectors[kind];
      if(selector && !config.querySelector(selector)?.getClientRects().length)throw Error('Missing control '+node.id+': '+selector);
      if(titles[kind] && ![...config.querySelectorAll('h4')].some(heading=>heading.textContent===titles[kind]))
        throw Error('Missing node settings '+node.id);
      const debug=$('desktop-node-test'), reason=config.querySelector('[data-debug-reason]');
      if(['forecast','delivery'].includes(kind)){
        if(!debug.hidden || !debug.disabled || !reason?.textContent.includes(kind==='forecast'?'归档':'投递'))
          throw Error('受限节点缺少单步说明 '+kind);
        debug.click();
        if(document.querySelector('dialog.workflow-run-dialog[open]'))throw Error('隐藏的调试入口仍能启动 '+kind);
      }else if(kind==='report'){
        if(debug.disabled || reason)throw Error('报告节点不可单步');
        debug.click();
        const modal=await wait(()=>document.querySelector('dialog.workflow-run-dialog[open]'),'未打开报告调试');
        const preview=modal.querySelector('[data-debug-scope]');
        const includes=type=>preview?.querySelector('[data-upstream="'+graph.nodes.find(n=>n.data.type===type).id+'"]');
        if(!includes('input') || !includes('analysis') || !includes('forecast')?.textContent.includes('跳过') ||
            includes('delivery') || !preview.textContent.includes('模型'))throw Error('单步预览未正确区分上游、跳过步骤和外部调用');
        window.predictionPanelsQA={stage:'debug-scope'};
        await wait(()=>window.predictionPanelsContinue==='debug-scope','未采集调试范围');
        modal.close();await wait(()=>!modal.isConnected,'调试窗口未关闭');
      }
      if(['input','chart','forecast'].includes(kind)){
        const action={input:'编辑流程输入',chart:'核对本轮序列',forecast:'设置本轮归档口径'}[kind];
        const open=[...config.querySelectorAll('button')].find(b=>b.textContent===action);
        if(!open?.offsetWidth || open.disabled)throw Error('未提供快捷入口 '+kind);
        open.click();
        const outer=await wait(()=>document.querySelector('[data-workflow-prediction-input][open]'),'未打开输入');
        if(kind==='input'){
          outer.querySelector('[data-sample]').click();
          outer.querySelector('form').requestSubmit();
        }else{
          const inner=await wait(()=>document.querySelector(kind==='forecast'?'[data-prediction-basis][open]':
            '[data-prediction-material][open]'),'未打开当前节点的资料表单 '+kind);
          if(kind==='chart' && inner.querySelector('[name=group]').value!=='observed')throw Error('未进入观测序列');
          inner.close();outer.close();
        }
        await wait(()=>!outer.isConnected,'输入对话框未收起');
      }
      window.predictionPanelsQA={stage:node.id};
      await wait(()=>window.predictionPanelsContinue===node.id,'Screenshot timed out '+node.id);
    }
    for(const node of graph.nodes)await checkPanel(node);
    const geometry=checkWorkflowGeometry('系统预测画布',{fit:true});
    document.querySelector('[data-workflow-node="charts"]').click();
    const form=$('workflow-node-editor'), renderer=form.elements.renderer;
    renderer.value='chart_bar';renderer.dispatchEvent(new Event('input',{bubbles:true}));form.requestSubmit();
    const saved=DesktopWorkbench.canvasSnapshot().graph;
    if(saved.nodes.find(node=>node.id==='charts')?.data.config.renderer!=='chart_bar' ||
        JSON.stringify(saved.edges)!==JSON.stringify(original.edges))
      throw Error('Renderer edit failed or changed the template connections');
    for(const [kind,config] of [['database',{source:'tasks',query:'archived'}],['tool',{tool:'facts_audit'}]]){
      graph.nodes.push({id:kind,position:{x:60,y:750+graph.nodes.length*50},data:{type:kind,label:c.nodes[kind].label,config}});
    }
    DesktopWorkbench.useDefinition({id:'prediction-panels',revision:'fixture',name:'预测设置验收',mode:'custom',graph});
    WorkflowChat.showCanvas();
    for(const node of graph.nodes.slice(-2))await checkPanel(node);
    window.predictionPanelsQA={stage:'passed',panels:graph.nodes.length,geometry};
  })().catch(error=>{window.predictionPanelsQA={stage:'failed',error:error.message};});
})();
