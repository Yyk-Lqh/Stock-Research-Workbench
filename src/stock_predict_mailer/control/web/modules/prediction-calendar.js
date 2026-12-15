/* Local-only import into the editable copy. Admission remains authoritative. */
window.PredictionCalendar = (() => {
  function day(text) {
    if (typeof text !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(text) || text.startsWith('0000')) return false;
    const value = new Date(text + 'T00:00:00Z');
    return Number.isFinite(+value) && value.toISOString().slice(0,10) === text;
  }

  function clock(timezone) {
    const formatter = new Intl.DateTimeFormat('sv-SE', {
      timeZone:timezone, year:'numeric', month:'2-digit', day:'2-digit',
      hour:'2-digit', minute:'2-digit', second:'2-digit', hourCycle:'h23', timeZoneName:'shortOffset'
    });
    return stamp => {
      if (typeof stamp !== 'string' || !day(stamp.slice(0,10)) || !/(Z|[+-]\d\d:\d\d)$/.test(stamp) ||
          !Number.isFinite(Date.parse(stamp))) throw Error('请核对带时区的时间。');
      const parts = Object.fromEntries(formatter.formatToParts(new Date(stamp)).map(x=>[x.type,x.value]));
      return [parts.year,parts.month,parts.day].join('-') + ' ' +
        [parts.hour,parts.minute,parts.second].join(':') + ' ' + parts.timeZoneName;
    };
  }

  function parse(text, extension, source, period, first, last) {
    text = text.replace(/^\uFEFF/,'').trim();
    let sessions;
    if (extension === 'json') {
      let data;
      try { data = JSON.parse(text); } catch { throw Error('无法解析日历 JSON。'); }
      if (!data || Object.keys(data).sort().join(',') !== 'sessions,source' || !Array.isArray(data.sessions))
        throw Error('日历 JSON 只接受 source 和 sessions 数组。');
      ({source,sessions} = data);
    } else {
      if (!['txt','csv'].includes(extension)) throw Error('请选择 JSON、单列 CSV 或 TXT 文件。');
      sessions = text.split(/\r\n?|\n/).map(line=>line.trim());
      if (/^(date|日期)$/i.test(sessions[0])) sessions.shift();
    }
    if (typeof source !== 'string' || !source.trim() || source.length > 1000 || /[\x00-\x1f]/.test(source))
      throw Error('请先填写日历来源，或使用自带来源的 JSON。');
    if (!Number.isInteger(period) || period < 1 || period > 365 || sessions.length !== period)
      throw Error('请核对预测周期，文件须包含等量的后续交易日。');
    let previous = first;
    for (const [i,value] of sessions.entries()) {
      if (!day(value)) throw Error('第 ' + (i+1) + ' 项不是有效的 YYYY-MM-DD 日期。');
      if (value <= previous) throw Error('第 ' + (i+1) + ' 项须晚于生成日和前一个交易日。');
      previous = value;
    }
    if (previous !== last) throw Error('最后一个交易日须与所选时区的目标日一致。');
    return {source:source.trim(), sessions};
  }

  function describe(obj) {
    const p=obj?.prediction || obj, d=obj?.evaluation_definition;
    const units = {hours:'小时',calendar_days:'自然日',trading_days:'交易日'};
    const h=p?.horizon;
    if (!p?.prediction_id || !Number.isInteger(h?.value) || !Object.hasOwn(units,h.unit)) return [];
    const title = '复盘口径 · ' + h.value + ' ' + units[h.unit];
    if (!d) return [title + ' · 未指定归档定义'];
    try {
      const local = clock(d.timezone || '');
      const rows = [title + ' · ' + d.timezone, '生成　' + local(p.generated_at),
        '目标　' + local(d.target_at), '基准可用　' + local(d.reference?.available_at),
        '指标　' + d.metric + ' · ' + d.unit + ' · 平盘阈值 ' + d.flat_tolerance,
        '基准　' + d.reference.value + ' · ' + d.reference.source];
      if (h.unit === 'trading_days') {
        const dates=d.calendar?.sessions;
        if (!Array.isArray(dates) || !dates.length) return [title,'请核对交易日清单。'];
        rows.push('日历　' + d.calendar.source + ' · ' + dates.length + ' 日 · ' + dates[0] + ' 至 ' + dates.at(-1));
      }
      return rows;
    } catch { return [title,'请核对时区、目标时点和基准可用时间。']; }
  }

  function summarize(host, raw) {
    let rows;
    try { rows=describe(JSON.parse(raw)); } catch { rows=[]; }
    host.hidden=!rows.length;
    host.replaceChildren(...rows.map((value,i)=>{
      const line=document.createElement(i?'span':'strong');
      line.textContent=value;
      return line;
    }));
  }

  function attach(form,p,active) {
    const f=form.elements, box=form.querySelector('[data-calendar-file]');
    const file=box.querySelector('input'), note=box.querySelector('[role=status]');
    const apply=box.querySelector('[data-use-calendar]'), dismiss=box.querySelector('[data-dismiss-calendar]');
    let revision=0, candidate, reading=false;
    function reset() {
      revision++;
      reading=false;
      candidate=null;
      apply.hidden=dismiss.hidden=true;
      note.textContent='';
    }
    form.addEventListener('input',reset);
    dismiss.onclick=reset;
    file.onchange=async()=>{
      reset();
      const selected=file.files[0], ticket=revision;
      file.value='';
      if(!selected)return;
      reading=true;
      note.textContent='正在读取本地日历…';
      try {
        if(selected.size>65536)throw Error('日历文件不能超过 64 KiB。');
        const bytes=await selected.arrayBuffer();
        if(ticket!==revision || !active() || file.disabled)return;
        let content;
        try { content=new TextDecoder('utf-8',{fatal:true}).decode(bytes); }
        catch { throw Error('请将文件保存为 UTF-8。'); }
        const local=clock(f.timezone.value.trim());
        candidate=parse(content,selected.name.split('.').pop().toLowerCase(),f.calendar.value,Number(f.period.value),
          local(p.generated_at).slice(0,10),local(f.target.value.trim()).slice(0,10));
        const days=candidate.sessions;
        note.textContent='待导入 · ' + candidate.source + ' · ' + days.length + ' 日\n' + days.join('、');
        apply.hidden=dismiss.hidden=false;
        apply.focus({preventScroll:true});
        box.scrollIntoView({block:'center'});
      } catch(error) {
        if(ticket===revision && active())note.textContent=error instanceof RangeError?'请先填写有效时区。':error.message;
      } finally {
        if(ticket===revision)reading=false;
      }
    };
    apply.onclick=()=>{
      if(!candidate || !active() || file.disabled)return;
      f.calendar.value=candidate.source;
      f.sessions.value=candidate.sessions.join('\n');
      f.sessions.dispatchEvent(new Event('input',{bubbles:true}));
      note.textContent='已填入表单，请复核日历来源和日期后应用。';
      f.sessions.focus();
    };
    return ()=>reading || !!candidate;
  }
  return {attach,summarize,describe,parse,clock};
})();
