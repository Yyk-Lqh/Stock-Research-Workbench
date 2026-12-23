/* 每份本地文件单独声明原文时刻，远程快照继续由服务记录抓取时刻。 */
window.KnowledgeTime = (() => {
  const today = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0,10);
  function fields(host, item, label, persist) {
    const group = document.createElement('details');
    group.className = 'kb-publication';
    const heading = document.createElement('summary'), help = document.createElement('p');
    help.className = 'hint';
    help.textContent = '请核对原文和获取记录，再按北京时间（UTC+08:00）填写两项。系统仅校验格式和先后顺序。';
    group.append(heading, help);
    const field = (key, name) => {
      const input = label(group, name, document.createElement('input'));
      input.type = 'datetime-local';
      input.step = 1;
      input.max = '9999-12-31T23:59:59';
      input.dataset.publicationField = key;
      input.value = item.timing?.[key] || '';
      input.addEventListener('invalid', () => { group.open = true; });
      return input;
    };
    const published = field('published', '原文发布时间'), available = field('available', '实际可用时间');
    const note = document.createElement('p');
    note.className = 'hint';
    note.setAttribute('role', 'status');
    group.append(note);
    host.append(group);
    function sync() {
      const filled = !!(published.value || available.value);
      published.required = available.required = filled;
      const reversed = available.valueAsNumber < published.valueAsNumber;
      const issue = reversed ? '实际可用时间不得早于发布时间。' : filled && (!published.value || !available.value) ? '请同时填写发布和可用时间。' : '';
      available.setCustomValidity(reversed ? issue : '');
      item.timing = {published:published.value, available:available.value};
      heading.textContent = filled ? (issue || '已声明可用时刻 · ' + available.value.replace('T', ' ')) :
        '声明资料时刻（可选）';
      note.textContent = issue || (filled ? '按可用时刻筛选同日资料。' : '留空仅记录可用日期 ' + item.metadata.available_date + '，无法用于当天的时点回看。');
      note.classList.toggle('error-text', !!issue);
    }
    group.addEventListener('input', () => { sync(); persist(); });
    sync();
    group.open = !!(published.required || available.required);
  }
  function metadata(item) {
    const {published, available} = item.timing || {};
    if (!published && !available) return {...item.metadata};
    if (!published || !available) throw Error('请同时填写发布和可用时间。');
    return {...item.metadata, document_date:published.slice(0, 10), available_date:available.slice(0, 10),
      published_at:published + '+08:00', available_at:available + '+08:00'};
  }
  function cutoff(day, field) {
    const time = field.value.trim();
    // 保留 API 记录中的原始偏移与微秒，避免回填历史时扩大可见窗口。
    const match = /^((?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?)(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?$/.exec(time);
    field.setCustomValidity(time && !day ? '请先选择截止日期。' :
      time && !match ? '请填写有效的时刻，例如 15:00 或 15:00:30+08:00。' : '');
    if (time && match && day) return day + 'T' + match[1] + (match[2] || '+08:00');
  }
  function boundary({cutoff_at, as_of, prior_day_only}) {
    // Only an implicit close of day can be abbreviated. Explicit cutoffs also control same-day visibility.
    if (prior_day_only === false && cutoff_at?.endsWith('T23:59:59.999999+08:00'))
      return cutoff_at.slice(0,10) + '（北京时间当日结束）';
    return cutoff_at || as_of || '今天';
  }
  function describe(meta) {
    const source = meta?.legacy || meta;
    if (source?.available_at) return '声明可用 ' + source.available_at;
    if (meta?.origin?.fetched_at) return '抓取于 ' + meta.origin.fetched_at;
    return '可用日期 ' + (meta?.available_date || '未知');
  }
  return {fields, metadata, cutoff, describe, today, boundary};
})();
