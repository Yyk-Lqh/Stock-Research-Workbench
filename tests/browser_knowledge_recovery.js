// Real control server, SQLite and worker. Only the loopback embedding provider is synthetic.
(() => {
  const key='qa.kb.recovery', prior=JSON.parse(sessionStorage.getItem(key)||'null');
  const qa=window.kbRecoveryQA={stage:'running',checks:prior?.checks||[]};
  const before=window.confirm, nativeFetch=window.fetch, log=console.error;
  const errors=[], calls=[], address='http://127.0.0.1:19698/v1';
  window.confirm=()=>true;
  const onError=()=>errors.push('浏览器脚本异常');
  addEventListener('error',onError);addEventListener('unhandledrejection',onError);
  console.error=(...args)=>{errors.push('控制台错误');log.apply(console,args);};
  window.fetch=async(url,options)=>{
    const response=await nativeFetch(url,options), path=new URL(url,location.href).pathname;
    if(path.startsWith('/api/knowledge/') && ['POST','PUT'].includes(options?.method)){
      const {model,allow_external,clear_api_key}=JSON.parse(options.body||'{}');
      calls.push({path:path.slice(15),status:response.status,model,allow_external,clear_api_key});
    }
    return response;
  };
  const one=(q,root=document)=>root.querySelector(q), all=(q,root=document)=>[...root.querySelectorAll(q)];
  const visible=el=>el?.checkVisibility()&&!el.closest('[inert]');
  const check=(value,message)=>{if(!value)throw Error(message);};
  const pass=label=>{check(!errors.length,errors.join(' / '));qa.checks.push(label);};
  async function wait(read,label){
    qa.current=label;
    for(const end=performance.now()+18000;performance.now()<end;){
      const value=await read();
      if(value)return value;
      await new Promise(resolve=>setTimeout(resolve,80));
    }
    throw Error('等待超时 · '+label);
  }
  async function click(target,label) {
    const el=await wait(()=>{
      const node=typeof target==='function'?target():one(target);
      return visible(node)&&!node.disabled&&node;
    },label||String(target));
    el.scrollIntoView({block:'center',behavior:'instant'});el.click();
  }
  const button=(root,label)=>click(()=>all('button',root).find(b=>visible(b)&&b.textContent.trim()===label),label);
  const tab=mode=>click(`[data-dify-kb-tab="${mode}"]`);
  async function screenshot(stage) {
    qa.stage=stage;
    await wait(()=>window.kbRecoveryContinue===stage,'截图 '+stage);
    qa.stage='running';
  }
  const request=(path,body)=>api('knowledge/'+path,body?'POST':'GET',body,undefined,
    {...AnalysisMode.capture(),knowledgeScope:'local',knowledgeLibrary:'default'});
  const config=()=>$('knowledge-configs'), info=()=>$('knowledge-verify-result').textContent;
  const field=name=>one(`[name="${name}"]`,config());
  function input(el,value) {
    el.value=value;
    for(const name of ['input','change'])el.dispatchEvent(new Event(name,{bubbles:true}));
  }
  async function settings(){
    await tab('processing');
    $('knowledge-advanced').open=true;
    await wait(()=>field('model')&&!one('#knowledge-profile [type=submit]').disabled,'模型设置');
    one('details',config()).open=true;
  }
  async function save(model,{add=false,clear=false}={}) {
    const initial=field('model'), n=calls.length;
    one('details',config()).open=true;
    if(field('provider').value!=='openai_compatible')input(field('provider'),'openai_compatible');
    if(field('base_url').value!==address)input(field('base_url'),address);
    input(initial,model);input(field('timeout_seconds'),'4');
    if(add)input(one('input[type=password]',config()),'synthetic-browser-only');
    if(clear)await click(()=>field('clear_api_key'),'清除密钥');
    await button(config(),'保存配置');
    await wait(()=>!initial.isConnected && field('model')?.value===model && config().textContent.includes('配置已保存'),'保存 '+model);
    const sent=calls.slice(n).find(item=>item.path==='config');
    check(sent?.model===model&&sent.status===200&&sent.allow_external===false,'配置回执或外发范围异常');
    const cfg=await request('config');
    check(cfg.model===model && cfg.timeout_seconds===4 && !('api_key' in cfg),'模型或密钥回显异常');
    if(add||clear)check(cfg.has_secret===add && !!sent.clear_api_key===clear,'密钥保存或撤回失败');
    return cfg;
  }
  async function rebuild(expect,action) {
    const i=calls.length;
    await click('#knowledge-rebuild');
    if(action)await action();
    await wait(()=>calls.slice(i).some(c=>c.path==='rebuild') && info().includes(expect) && !$('knowledge-rebuild').disabled,'重建 '+expect);
    return (await request('indexes'))[0];
  }
  async function upload(filename,raw){
    const data=btoa(String.fromCharCode(...new TextEncoder().encode(raw)));
    const doc=await request('documents',{filename,data,metadata:{available_date:'2024-02-09'}});
    return doc.id;
  }
  const settled=id=>wait(async()=>{
    const doc=await request('documents/'+id);
    return !['pending','processing'].includes(doc.status)&&doc;
  },'发布或显示失败');
  const search=()=>request('search',{query:'MarginRisk',retrieval:'auto',preset:'general',as_of:'2025-03-17',limit:2});
  async function initial(){
    const old=await upload('receipt.txt',Array.from({length:33},(_,i)=>i===29?'TriggerIncomplete':i===0?'MarginRisk original':`row ${i}`).join('\n'));
    check((await settled(old)).enabled,'未发布初版');
    await settings();
    await click(()=>field('allow_external'),'检查更换地址前的授权');
    input(field('base_url'),address);
    check(!field('allow_external').checked,'更换服务沿用授权');
    const n=calls.length;
    await button(config(),'测试连接');
    check(calls.length===n && config().textContent.includes('尚未保存'),'未保存的配置发出测试');
    await save('qa-ok',{add:true});
    await button(config(),'测试连接');
    await wait(()=>config().textContent.includes('3 维'),'兼容接口连接');
    const active=await rebuild('重建完成');
    check(active.status==='active'&&active.total===33&&active.dimension===3,'活动索引错误');
    check((await search()).retrieval_mode==='hybrid','本地兼容服务未实际使用');
    one('details',config()).open=true;
    input(field('base_url'),address+'/embeddings/');
    check(config().textContent.includes('已保存，留空保留'),'同一个接口的完整路径与服务根地址凭据提示不一致');
    input(field('base_url'),address+'-other');
    check(config().textContent.includes('服务变更，不沿用原密钥'),'修改服务后未显示密钥失效');
    await save('qa-offline',{clear:true});
    await button(config(),'测试连接');
    await wait(()=>config().textContent.includes('测试失败'),'连接不可用');
    const offline=await rebuild('重建未发布');
    check(offline.status==='failed'&&offline.error==='EMBEDDING_UNAVAILABLE','停服错误状态');
    const found=await search();
    check(found.retrieval_mode==='lexical' && found.results[0]?.document_id===old &&
       found.warnings.some(w=>w.includes('降级')),'改用失效配置后未提示降级或丢失原件');
    pass('配置回执、授权重置、密钥撤回、连接与重建失败、关键词降级');
    await screenshot('offline');
    await save('qa-incomplete');
    const bad=await rebuild('重建未发布');
    check(bad.status==='failed'&&bad.error==='EMBEDDING_INVALID'&&bad.completed===16,'不完整批次应在提交后续索引前中止');
    check((await request('config')).active_index===active.id,'错误索引替换原版本');
    await save('qa-slow');
    const halted=await rebuild('重建未发布',async()=>button($('knowledge-indexes'),'取消重建'));
    check(halted.status==='cancelled' && (await request('config')).active_index===active.id,'取消后错误切换索引');
    await save('qa-ok');
    const next=await upload('receipt.txt','MarginRisk updated TriggerRetry');
    const damaged=await upload('damaged.json','{bad');
    const safe=await upload('ready.txt','HealthyReceipt');
    const fault=await settled(next), parse=await settled(damaged);
    check(fault.status==='failed'&&fault.error==='EMBEDDING_UNAVAILABLE','单文件服务中断');
    check(parse.status==='failed'&&parse.error_message&& (await settled(safe)).enabled,'解析异常阻塞其他文档');
    check((await search()).results[0]?.document_id===old,'失败更新覆盖旧版');
    pass('第二批向量缺失、运行中取消、单文件解析失败、旧版保留与其他任务正常发布');
    sessionStorage.setItem(key,JSON.stringify({old,next,active:active.id,checks:qa.checks}));
    qa.stage='reload';
  }
  async function restore(){
    const cfg=await request('config');
    check(cfg.model==='qa-ok'&&!cfg.has_secret&&cfg.active_index===prior.active,'刷新后配置变化');
    await tab('pipeline');
    const job=()=>all('.kb-job',$('knowledge-jobs')).find(el=>el.textContent.includes(prior.next.slice(0,8)));
    await wait(()=>job()?.textContent.includes('服务不可用') && $('knowledge-jobs').textContent.includes('damaged.json'),'失败任务和恢复入口');
    await screenshot('recoverable');
    await button(job(),'重试');
    await wait(async()=>(await request('documents/'+prior.next)).enabled,'重试发布');
    const searchResult=await search();
    check(searchResult.results[0]?.document_id===prior.next&&searchResult.retrieval_mode==='hybrid','重试后未使用新版本');
    await settings();
    const current=await rebuild('重建完成');
    check(current.id!==prior.active && current.status==='active','重建后未切换新索引');
    await click('#knowledge-verify');
    await wait(()=>info().includes('校验通过'),'修复后完整性检查');
    const verified=await request('indexes/verify',{});
    check(verified.ok && verified.fts===35 && verified.vectors===35,'历史或当前向量覆盖不完整');
    qa.coverage={chunks:verified.chunks,fts:verified.fts,vectors:verified.vectors};
    pass('页面刷新后重试正确版本、发布新结果、完整重建并核验历史与当前覆盖');
    sessionStorage.removeItem(key);qa.stage='passed';
  }
  (async()=>{
    await wait(()=>history.state?.analysisMode&&memoryKey,'工作区');
    ConsoleNavigation.navigate('knowledge');
    await wait(()=>visible($('knowledge-open-card')),'默认库');
    if($('knowledge-scope').value!=='local')input($('knowledge-scope'),'local');
    await click('#knowledge-open-card');
    if(prior)await restore();else await initial();
  })().catch(e=>{qa.error=String(e);qa.stack=e.stack;qa.stage='failed';}).finally(()=>{
    window.confirm=before;window.fetch=nativeFetch;console.error=log;
    removeEventListener('error',onError);removeEventListener('unhandledrejection',onError);
  });
})();
