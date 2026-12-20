/* gstack /browse · 从模板库创建独立副本，只提交合成的公告与收盘明细。 */
(() => {
  if(location.origin!=='http://127.0.0.1:20432')throw Error('仅供一次性同业与市场验收夹具');
  const marker='workflow-node-samples-reload', prior=JSON.parse(sessionStorage.getItem(marker)||'null');
  const qa=window.workflowNodeSamplesQA={stage:'starting',checks:prior?.checks||[],runs:prior?.runs||[],gaps:prior?.gaps||[]};
  const expect=(ok,why)=>(ok?qa.checks:qa.gaps).push(why);
  const one=(selector,host=document)=>host.querySelector(selector);
  const all=(selector,host=document)=>[...host.querySelectorAll(selector)];
  const panel=()=>$('desktop-node-config'),runtime=()=>$('desktop-node-runtime');
  const snap=()=>DesktopWorkbench.canvasSnapshot();
  const config=(id,graph=snap().graph)=>graph.nodes.find(node=>node.id===id).data.config;
  const card=id=>one('[data-workflow-node="'+id+'"]');
  const button=(host,label)=>all('button',host).find(el=>!el.disabled&&el.textContent.trim()===label);
  const control=(name,host=panel())=>one('[aria-label="'+name+'"]',host);
  const catalog=name=>all('.wfcat-card').find(el=>one('h3',el)?.textContent===name&&el.checkVisibility());
  const path=flow=>'workflows/definitions/'+flow.id+'/runs';
  const get=endpoint=>api(endpoint,'GET',undefined,undefined,{...AnalysisMode.capture(),mode:'professional'});
  const records=async flow=>(await get(path(flow))).items;
  const events=async id=>(await get('tasks/'+id+'/events?after=0')).events;
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const assert=(ok,why)=>{if(!ok)throw Error(why);};
  const check=(ok,why)=>{assert(ok,why);qa.checks.push(why);};
  const ordered=(_,value)=>value&&typeof value==='object'&&!Array.isArray(value)?
    Object.fromEntries(Object.keys(value).sort().map(key=>[key,value[key]])):value;
  const eq=(left,right)=>JSON.stringify(left,ordered)===JSON.stringify(right,ordered);
  async function wait(read,why){
    for(let n=0;n<300;n++){
      const result=read();if(result)return result;
      await sleep(70);
    }
    throw Error(why);
  }
  async function shot(name){
    qa.stage=name;
    await wait(()=>window.workflowNodeSamplesContinue===name,'截图未完成 '+name);
  }
  function reveal(el){
    assert(el,'找不到控件');
    for(let group=el.closest('details');group;group=group.parentElement.closest('details')){
      if(!group.open)one('summary',group).click();
    }
    el.scrollIntoView({block:'center',behavior:'instant'});
    assert(el.checkVisibility()&&!el.disabled,'无法操作 '+(el.ariaLabel||el.textContent));return el;
  }
  function click(host,label){
    const el=button(host,label);assert(el,'缺少按钮 '+label);reveal(el).click();
  }
  function set(el,value){
    reveal(el);el.value=value;assert(el.value===value,'无法设置 '+value);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if(el.tagName==='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  const industry={node:'compare',group:'协同研究',template:'stock-industry-review',title:'同业营收比较',sheet:'samples',
    fields:['target','period','classification','samples'],key:'comparison',time:'披露时间'};
  const market={node:'breadth',group:'行情分析',template:'stock-daily-review',title:'每日市场复盘',sheet:'quotes',
    fields:['universe','previous','session','basis','quotes'],key:'breadth',time:'快照时间'};
  const metrics={status:'text',valid_count:'number',missing_count:'number',excluded_count:'number'};
  async function directory(){
    $('workflow-canvas-nav').click();await wait(()=>$('wfcat-new')?.checkVisibility(),'流程目录未打开');
  }
  async function select(id){
    const edit=one('[data-workflow-surface=edit]');if(edit.getAttribute('aria-pressed')!=='true')edit.click();
    card(id).click();$('workflow-node-config-tab').click();
    await wait(()=>$('desktop-workflow-inspector').dataset.node===id&&panel().checkVisibility(),'未选中 '+id);
  }
  async function createCopy(spec){
    await directory();
    const choose=await wait(()=>all('.wfcat-create [data-choose-template]').find(el=>el.checkVisibility()&&!el.disabled),'模板入口未就绪');
    reveal(choose).click();
    const dialog=await wait(()=>one('.wfcat-template-dialog[open]'),'模板库未打开');
    await wait(()=>button(dialog,spec.group),'模板分类未就绪');click(dialog,spec.group);
    const item=await wait(()=>one('[data-template="'+spec.template+'"]',dialog),'找不到模板 '+spec.title);
    click(item,'检查依赖');await wait(()=>item.textContent.includes('配置校验通过'),'模板配置未通过');
    click(item,'创建并打开');
    await wait(()=>!dialog.open&&card(spec.node)?.checkVisibility()&&snap().definition?.name.includes(spec.title),'模板副本未打开');
    const {id,name,revision}=snap().definition;
    check(id&&id!==spec.template&&revision&&name.includes('副本'),spec.title+' 已在目录中创建独立副本');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();
    return {...spec,id,name,revision};
  }
  async function inspectReferences(flow,stage){
    await select(flow.node);
    const refs=Object.fromEntries(flow.fields.map(name=>[name,'request.'+name]));
    check(eq(config(flow.node),refs)&&flow.fields.every(name=>{
      const field=one('[data-config-key="'+name+'"]',panel());
      return field?.value===refs[name]&&field.getAttribute('aria-invalid')!=='true'&&field.required;
    }),flow.title+' '+stage+'的 '+flow.fields.length+' 个输入引用与表单一致');
    if(stage==='初次打开'){
      const header=control('带时点的完整表头'), contract=one('.workflow-sample-format',panel());
      expect(contract?.open&&contract.innerText.includes(flow.time)&&contract.innerText.includes('旧表')&&
        contract.innerText.includes('时点未经核验'),flow.title+' 配置说明展示'+flow.time+'及旧表核验边界');
      if(header){
        reveal(header).focus();
        const expected=flow.node==='compare'?comparison([]).samples:prices([],[]).quotes.replaceAll('\t',',');
        check(header.readOnly&&header.value===expected&&header.selectionStart===0&&header.selectionEnd===expected.length,
          flow.title+' 所示表头完整且聚焦全选，可直接复制后填写');
      }else qa.gaps.push(flow.title+' 缺少完整表头');
      await shot(flow.node+'-settings');
    }
  }
  async function checkImpact(flow){
    await select('request');
    const downstream=snap().graph.nodes.find(n=>n.id===flow.node).data.label;
    for(const name of flow.fields){
      const field=all('[data-config-key=fields]',panel()).find(el=>el.value===name);
      const row=reveal(field).closest('details'), used=one('[data-field-usage]',row);
      const original=window.confirm, messages=[];
      try{
        window.confirm=msg=>{messages.push(msg);return false;};
        click(row,'删除');
      }finally{window.confirm=original;}
      check(used?.textContent.includes(downstream)&&used.textContent.includes(name)&&messages.length===1&&
        messages[0].includes(downstream)&&messages[0].includes(name)&&row.isConnected&&field.value===name,
        '取消删除 request.'+name+' 后保留输入，提示引用节点与字段位置');
    }
  }
  async function addMetrics(){
    await select('receipt');
    for(const [name,type] of Object.entries(metrics)){
      reveal(control('添加输出变量')).click();
      const field=all('[aria-label="输出变量名"]',panel()).at(-1), row=field.closest('.workflow-review-row');
      set(field,name);
      reveal(control('选择输出变量来源',row)).click();
      const choice=one('.workflow-knowledge-popup:popover-open [data-ref="breadth.'+name+'"]');
      assert(choice,'市场统计端口不可引用 '+name);reveal(choice).click();
      const required=control('输出字段必填',row);
      if(required&&!required.checked)reveal(required).click();
      const kind=control('输出字段类型',row);
      if(kind)assert(kind.value===type,'市场统计字段类型错误 '+name);
    }
    click(panel(),'保存节点');checkMetrics();
  }
  function checkMetrics(){
    const fields=config('receipt').fields;
    check(Object.entries(metrics).every(([name,type])=>fields.some(field=>
      field.name===name&&field.type===type&&field.source==='breadth.'+name)),
      '状态与三种覆盖数量均可从市场节点直接引用到命名输出');
  }
  async function open(flow,stage){
    if(!catalog(flow.name))await directory();
    (await wait(()=>catalog(flow.name),'目录找不到 '+flow.name)).click();
    await wait(()=>card(flow.node)?.checkVisibility()&&snap().definition?.revision===flow.revision,'打开的版本不符');
    if($('workflow-node-library')?.checkVisibility())$('workflow-library-toggle').click();
    DesktopWorkbench.fitCanvas();await inspectReferences(flow,stage);
    if(flow.node==='breadth')checkMetrics();
  }
  async function prepare(spec){
    const flow=await createCopy(spec);await checkImpact(flow);await inspectReferences(flow,'初次打开');
    set($('desktop-node-description'),'仅限合成数据，核对时点与排除明细');click(panel(),'保存节点');
    if(flow.node==='breadth')await addMetrics();
    click($('desktop-focus'),'校验流程');
    const dialog=await wait(()=>one('dialog.workflow-issues[open]'),'校验面板未打开');
    assert(!one('.desktop-flow-issue[data-severity=error]',dialog)&&dialog.textContent.includes('校验通过'),'校验失败 '+dialog.textContent);
    click(dialog,'关闭');$('desktop-workflow-save').click();
    await wait(()=>catalog(flow.name)&&button(catalog(flow.name),'在对话中使用')&&snap().definition?.revision!==flow.revision,
      '未保存可运行版本 '+flow.name);
    check(snap().definition.id===flow.id&&snap().definition.revision,flow.title+' 修改后保存为同一副本的新版本');
    flow.revision=snap().definition.revision;await open(flow,'保存重开');return flow;
  }
  async function run(flow,label,parameters,{error,stage}={}){
    await select(flow.node);
    const before=await records(flow);
    click($('desktop-focus'),'运行流程');
    const form=await wait(()=>one('[data-workflow-run-form][open] form'),'运行表单未打开');
    const sheet=form.elements[flow.sheet];
    assert(sheet?.tagName==='TEXTAREA','样本应支持多行粘贴');
    if(!before.length){
      check(sheet.value.includes(flow.node==='compare'?'合成公告':'合成日线'),flow.title+' 预置样本可在运行前查看和替换');
      expect(sheet.parentElement.textContent.includes(flow.time),flow.title+' 录入表格提示'+flow.time);
    }
    for(const name of flow.fields)set(form.elements[name],parameters[name]);
    set(form.elements.message,'合成验收 · '+label);
    if(stage){reveal(sheet);await shot(stage+'-input');}
    click(form,'开始运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&!form.closest('dialog')?.open,'运行表单未提交');
    await wait(()=>card('receipt')?.dataset.status==='completed'||card(flow.node)?.dataset.status==='failed','节点未收到终态');
    await wait(()=>button(runtime(),'删除此运行记录'),'画布未同步任务终态');
    const rows=await records(flow), id=rows[0]?.id;
    assert(id&&rows.length===before.length+1&&!before.some(row=>row.id===id)&&rows[0].version===flow.revision,
      label+' 提交数量或版本错误');
    const details=await get(path(flow)+'/'+id), logs=await events(id), {task}=details;
    assert(details.version===flow.revision&&task.metadata.workflow.flow.revision===flow.revision&&eq(details.input.parameters,parameters),
      label+' 运行快照版本或表格参数不符');
    const result=step=>logs.find(e=>e.kind==='node_result'&&e.step===step);
    const artifact=task.artifacts?.[0]?.parts?.[0]?.data;
    const info={id,label,version:flow.revision.slice(0,8),state:task.status.state,
      columns:parameters[flow.sheet].split('\n')[0].split(/[,\t]/).length};
    qa.runs.push(info);
    if(error){
      const failed=result(flow.node);
      info.error=failed?.code;
      check(task.status.state==='failed'&&info.error==='WORKFLOW_VALUE'&&JSON.stringify(failed).includes(error)&&
        !result('summary')&&!result('answer')&&!result('receipt')&&!artifact?.workflow_outputs?.length&&!artifact?.workflow_replies?.length,
        label+' 被拒绝，未生成研究结论');
      card(flow.node).click();$('workflow-node-runtime-tab').click();
      await wait(()=>runtime().textContent.includes(error),'未展示拒绝原因 '+error);
      info.reason=failed.reason;
      await shot(flow.node+'-rejected');
      click(runtime(),'在编辑画布检查');
      await wait(()=>one('[data-workflow-surface=edit][aria-pressed=true]')&&
        $('desktop-workflow-inspector').dataset.node===flow.node&&panel().checkVisibility(),'未返回出错节点');
      check(snap().definition.revision===flow.revision&&one('[data-config-key="'+flow.sheet+'"]',panel())?.value==='request.'+flow.sheet,
        flow.title+' 出错后定位到原节点，保留原流程及输入引用');
      return;
    }
    const final=artifact?.workflow_outputs?.[0], reply=artifact?.workflow_replies?.[0], value=final?.value?.[flow.key];
    assert(info.state==='completed'&&final?.node==='receipt'&&reply?.node==='answer'&&value&&
      reply.value===final.value.summary&&result('summary')?.summary?.output===reply.value,
      label+' 节点输出、摘要和正式回执不一致');
    Object.assign(info,{status:value.status,timing:value.timing_status,excluded:value.excluded_count});
    if(value.excluded_count)info.exclusions=value.excluded.map(item=>item.reason);
    if(flow.node==='breadth'){
      Object.assign(info,{expected:value.expected,valid:value.valid_count,missing:value.missing_count,outside:value.outside_count,counts:value.counts});
      assert(Object.keys(metrics).every(name=>final.value[name]===value[name]),label+' 命名输出统计与完整对象不一致');
    }else Object.assign(info,{peers:value.peer_count,median:value.median_pct,difference:value.difference_pp});
    expect(Boolean(value.timing_note)&&reply.value.includes(value.timing_note),label+' 可见摘要说明核验时点及范围');
    return {id,output:final.value,value,summary:reply.value,logs};
  }
  async function report(flow,output,stage){
    click(runtime(),'查看流程输出');
    const dialog=await wait(()=>one('dialog[aria-label="流程输出"][open]'),'未打开流程输出');
    const text=one('.wfchat-answer',dialog), raw=one('.wfchat-output:last-child pre',dialog);
    check(text?.textContent===output.summary&&raw&&eq(JSON.parse(raw.textContent),output),stage+' 可见摘要和完整结构化回执与真实输出一致');
    if(flow.node==='breadth'){
      const data=output.breadth, bar=one('.breadth-bar',dialog), rows=all('.breadth-row',dialog);
      check(rows.length===data.valid_count&&rows.every((row,i)=>row.textContent.includes(data.valid[i].symbol)&&
        row.textContent.includes(data.valid[i].source))&&(data.counts?
        bar?.children.length===Object.values(data.counts).filter(Boolean).length:!bar),
        stage+' 仅展示清单内有效明细，零有效报价不绘制图表');
    }
    await shot(stage);click(dialog,'关闭');
  }
  const symbols=['600001.SH','000002.SZ','920003.BJ','600004.SH','000005.SZ','000006.SZ','000007.SZ','000008.SZ','000009.SZ'];
  const cutoff='2025-04-30T20:00:00+08:00';
  function disclosure(index,growth,options={}){
    const {sector='设备',period='2024-12-31',basis='合并累计',source='合成公告 '+(index+1),
      when='2025-04-12T15:00:00+08:00',until=cutoff}=options;
    return [symbols[index],sector,period,basis,growth,source,when,until];
  }
  function comparison(rows,timed=true){
    const header=['代码','行业','报告期','口径','营收同比(%)','来源','披露时间','比较截止时间'];
    return {target:symbols[0],period:'2024-12-31',classification:'合成分类 2024.3 版',
      samples:[header,...rows].map(row=>row.slice(0,timed?8:6).join(',')).join('\n')};
  }
  async function peers(){
    const flow=await prepare(industry);
    const base=[disclosure(0,'10%'),disclosure(1,0,{when:'2025-04-30T12:00:00Z'}),disclosure(2,'-6.4%')];
    const old=await run(flow,'旧版同业',comparison(base,false));
    check(old.value.timing_status==='unverified'&&old.value.cutoff_at===null&&old.value.timing_note.includes('未提供披露')&&
      old.value.peer_count===2&&old.value.median_pct===-3.2,'旧六列可计算，但不证明时点');
    await report(flow,old.output,'legacy-industry');
    const duplicate=await run(flow,'目标记录重复',comparison([...base,disclosure(0,15)]));
    check(duplicate.value.status==='unavailable'&&duplicate.value.reason.includes('重复')&&duplicate.value.subject===null&&
      duplicate.value.median_pct===null&&duplicate.value.difference_pp===null&&duplicate.summary.includes('不计算中位数'),
      '目标记录重复时不选择任一行，也不输出伪造的差值');
    const late=disclosure(2,-6.4,{when:'2025-04-30T20:00:01+08:00'});
    const small=await run(flow,'晚披露导致同业不足',comparison([...base.slice(0,2),late]));
    check(small.value.status==='insufficient'&&small.value.peer_count===1&&small.value.median_pct===null&&
      small.value.difference_pp===null&&small.value.excluded[0].reason.includes('晚于比较截止时间')&&
      small.summary.includes('有效同业不足两家'),'截止时已披露纳入，当晚超一秒剔除，少于两家不做比较');
    await report(flow,small.output,'too-few-peers');
    await run(flow,'截止时间不统一',comparison([...base,disclosure(3,20,{until:'2025-04-30T20:00:01+08:00'})]),
      {error:'比较截止时间与其他行不一致'});
    const table=comparison([...base,disclosure(1,90,{when:'2025-05-01T09:00:00+08:00'}),
      disclosure(3,100,{period:'2024-09-30'}),disclosure(4,5,{basis:'母公司累计'}),disclosure(5,10,{sector:'材料'}),
      disclosure(6,15),disclosure(6,18),disclosure(7,'4万元')]);
    const latest=await run(flow,'修复时点并排除异常行',table,{stage:'timed-industry'});
    const {value,summary}=latest;
    check(value.status==='ok'&&value.timing_status==='verified'&&value.cutoff_at===cutoff&&value.classification===table.classification&&
      value.subject.symbol===table.target&&value.subject.period===table.period&&value.subject.basis==='合并累计'&&
      value.subject.growth_pct===10&&value.peer_count===2&&value.input_count===10&&value.excluded_count===7&&
      eq(value.peers.map(peer=>peer.symbol),symbols.slice(1,3))&&eq(value.peers.map(peer=>peer.growth_pct),[0,-6.4])&&
      value.median_pct===-3.2&&value.difference_pp===13.2,'八列样本仅比较同一口径的两家同业，目标不计入中位数');
    const reasons=['披露时间晚于比较截止时间','报告期不同或无效','报表口径不同','行业不同',
      '同一证券当期重复','同一证券当期重复','同比格式无效'];
    check(value.excluded.every((row,i)=>row.line===5+i&&row.reason===reasons[i]&&summary.includes(row.reason))&&
      summary.includes(cutoff)&&summary.includes('同业中位数 -3.2%')&&summary.includes('13.2 个百分点'),
      '排除原因逐行可查，晚披露重复记录未污染截止时的有效同行');
    await report(flow,latest.output,'timed-industry');
    return {flow,id:latest.id,output:latest.output,logs:latest.logs};
  }
  const previous='2025-11-25',session='2025-11-26',basis='前复权';
  function quote(index,close,options={}){
    const {adjust=basis,at=session+'T15:05:00+08:00',before=previous+'T07:00:00Z'}=options;
    return [symbols[index],previous,10,session,close,adjust,'合成日线 '+(index+1),before,at];
  }
  function prices(members,rows,timed=true){
    const header=['代码','对照日','对照收盘','复盘日','当日收盘','复权','来源','对照快照时间','复盘快照时间'];
    return {universe:members.join('\n'),previous,session,basis,
      quotes:[header,...rows].map(row=>row.slice(0,timed?9:7).join(timed?'\t':',')).join('\n')};
  }
  const directions={up:1,flat:1,down:1};
  async function breadth(){
    const flow=await prepare(market);
    const valid=[quote(2,9),quote(0,10.5),quote(1,10)], list=symbols.slice(0,8);
    const old=await run(flow,'旧版市场',prices(list.slice(0,3),valid,false));
    check(old.value.status==='complete'&&old.value.timing_status==='unverified'&&old.value.timing_note.includes('未提供快照')&&
      old.value.scope==='declared_universe'&&eq(old.value.counts,directions),'旧七列可复盘，但不核验精确快照');
    await report(flow,old.output,'legacy-breadth');
    const wrong=quote(3,15,{at:'2025-11-27T15:05:00+08:00'});
    const empty=await run(flow,'全部缺报或错日',prices([symbols[3],symbols[7]],[wrong,quote(8,20)]));
    check(empty.value.status==='unavailable'&&empty.value.timing_status==='unverified'&&empty.value.valid_count===0&&
      empty.value.counts===null&&empty.value.excluded_count===1&&empty.value.missing_count===1&&empty.value.outside_count===1&&
      empty.summary.includes('没有可比收盘价'),'零有效报价不产生涨跌统计，清单外证券不能填补缺报');
    await report(flow,empty.output,'no-valid-quotes');
    const quotes=[...valid,wrong,quote(4,10),quote(4,12),quote(5,10,{adjust:'不复权'}),
      quote(6,14,{at:session+'T14:59:59+08:00'}),quote(8,20)];
    const partial=await run(flow,'部分报价可核验',prices(list,quotes),{stage:'timed-breadth'});
    const {value,summary}=partial;
    check(value.status==='partial'&&value.timing_status==='verified'&&value.timing_note.includes('未核验交易日历')&&
      value.scope==='declared_universe'&&eq(value.universe,list)&&value.expected===8&&value.valid_count===3&&
      value.missing_count===1&&value.excluded_count===4&&value.outside_count===1&&value.basis===basis&&
      eq(value.counts,directions)&&eq(value.valid.map(row=>row.line),[3,4,2])&&eq(value.valid.map(row=>row.change_pct),[5,0,-10]),
      '九列制表符行情按清单顺序统计涨平跌，分母只含预期证券');
    check(value.missing[0]===symbols[7]&&value.outside[0].symbol===symbols[8]&&value.outside[0].reason==='不在清单'&&
      eq(value.excluded.map(item=>item.reason),['复盘快照日期与收盘日期不一致','报价重复','复权口径不同或未知','复盘快照时间早于收盘'])&&
      eq(value.excluded[1].rows.map(row=>row.line),[6,7])&&value.excluded.every(item=>summary.includes(item.reason))&&
      summary.includes('有效 3 / 8')&&summary.includes('未核实全市场覆盖')&&summary.includes('未提供行情'),
      '错日、重复、复权不符、收盘前快照、缺报与清单外分别标明，限定统计范围');
    await report(flow,partial.output,'timed-breadth');
    const fixed=[...valid,quote(3,11),quote(4,10),quote(5,8),quote(6,11),quote(7,10)];
    await run(flow,'预期清单重复',prices([...list,list[0].toLowerCase()],fixed),{error:'证券清单有重复代码'});
    const latest=await run(flow,'清单去重及补齐报价',prices(list,fixed));
    check(latest.value.status==='complete'&&latest.value.valid_count===8&&latest.value.expected===8&&
      !latest.value.excluded_count&&!latest.value.missing_count&&!latest.value.outside_count&&
      eq(latest.value.counts,{up:3,flat:3,down:2})&&latest.summary.includes('仅统计清单内有效样本'),
      '修复后有效八只，涨三平三跌二，覆盖完整仍然只代表声明范围');
    await report(flow,latest.output,'breadth-repaired');
    return {flow,id:latest.id,output:latest.output,logs:latest.logs};
  }
  async function replay({flow,id,output,logs}){
    await open(flow,'刷新重开');$('workflow-node-runtime-tab').click();
    await wait(()=>runtime().dataset.node===flow.node&&button(runtime(),'查看此运行'),'未找到上次运行');
    click(runtime(),'查看此运行');
    await wait(()=>one('[data-workflow-surface=run][aria-pressed=true]')&&card('receipt')?.dataset.status==='completed'&&
      button(runtime(),'查看流程输出'),'未打开原运行');
    const rows=await records(flow);
    check(rows.length===5&&rows[0].id===id&&eq(logs,await events(id)),flow.title+' 刷新回放未新建任务或改写历史明细');
    const priorFailure=qa.runs.find(row=>row.version===flow.revision.slice(0,8)&&row.state==='failed');
    const rejected=await get(path(flow)+'/'+priorFailure.id);
    check(rejected.task.status.state==='failed'&&rejected.version===flow.revision&&
      (await events(priorFailure.id)).some(e=>e.kind==='node_result'&&e.step===flow.node&&e.reason===priorFailure.reason),
      flow.title+' 修复输入后，旧失败记录仍以原版本显示当时的拒绝原因');
    await report(flow,output,flow.node+'-replay');
  }
  async function verify(){
    await wait(()=>memoryKey&&window.WorkflowChat&&consoleConfigState==='ready','专业工作台未就绪');
    applyTheme(prior?'dark':'light',false);await DesktopWorkbench.setMode('focus');
    if(prior){
      await replay(prior.industry);await replay(prior.market);
      assert(!qa.gaps.length,qa.gaps.join('、'));
      sessionStorage.removeItem(marker);qa.stage='completed';return;
    }
    const savedIndustry=await peers(),savedMarket=await breadth();
    sessionStorage.setItem(marker,JSON.stringify({industry:savedIndustry,market:savedMarket,checks:qa.checks,runs:qa.runs,gaps:qa.gaps}));
    qa.stage='reload';
  }
  verify().catch(error=>Object.assign(qa,{phase:qa.stage,stage:'failed',message:error.message,stack:error.stack,
    status:$('desktop-workflow-message')?.textContent,content:(one('dialog[open]')||
      (runtime()?.checkVisibility()?runtime():panel()))?.innerText.slice(0,1300)}));
  return '验收同业与市场样本';
})()
