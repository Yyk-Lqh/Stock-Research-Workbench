/* Preview belongs to the exact paused run. Never fill a detached or superseded form. */
window.PredictionReview = (() => {
  const labels = {900:'15 分钟', 3600:'1 小时', 86400:'24 小时'};
  function configure(container) {
    const label = text(container, 'label', '报告生成后');
    label.dataset.nodeConfig = 'review';
    const select = document.createElement('select');
    select.name = 'review_seconds';
    select.add(new Option('按本轮授权直接投递', ''));
    for (const [seconds, duration] of Object.entries(labels))
      select.add(new Option('等待本人复核 · 最长 ' + duration, seconds));
    label.append(select);
    const hint = text(container, 'p', '仅在本轮授权邮件并填写收件人后生效。等待不超过预测有效期，超时仅保留报告。', 'hint');
    hint.dataset.nodeConfig = 'review';
  }

  function inputs(form) {
    const group = document.createElement('div');
    group.className = 'prediction-review-inputs';
    group.innerHTML = '<label><input type="checkbox" name="reviewNotify"> 本轮生成报告后，请我复核邮件</label>' +
      '<label hidden>已授权收件人（每行一个）<textarea rows="2" name="reviewTo"></textarea></label>';
    form.querySelector('.actions').before(group);
    const {reviewNotify, reviewTo} = form.elements;
    reviewNotify.onchange = () => {
      reviewTo.parentElement.hidden = !reviewNotify.checked;
      reviewTo.required = reviewNotify.checked;
    };
    return request => {
      if (request.notify && !reviewNotify.checked)
        throw Error('请在本轮勾选复核邮件，或从 JSON 中移除 notify 授权。');
      if (!reviewNotify.checked) return;
      const recipients = reviewTo.value.split(/\r?\n/).map(address => address.trim()).filter(Boolean);
      if (!recipients.length) throw Error('请填写已授权的收件人。');
      delete request.recipient;
      Object.assign(request, {notify:true, recipients});
    };
  }

  function show(dialog, task, request, buttons, scope) {
    dialog.classList.add('prediction-review');
    const preview = document.createElement('section');
    buttons.before(preview);
    const send = buttons.querySelector('[data-action="send"]');
    send.disabled = true;
    const status = text(preview, 'p', '正在读取待复核报告…', 'hint');
    status.setAttribute('role', 'status');
    const current = () => dialog.isConnected && AnalysisMode.current(scope);
    const load = async () => {
      preview.replaceChildren(status);
      status.textContent = '正在读取待复核报告…';
      try {
        const detail = await api('tasks/' + encodeURIComponent(task.id) + '/delivery-review',
          'GET', undefined, AbortSignal.timeout(10000), scope);
        if (!current()) return;
        if (detail.request_id !== request.request_id || !detail.report) throw Error('待复核的报告已变化，请重新打开本次运行。');
        const channel = {file:'本地文件模拟', smtp:'SMTP 邮件', mcp:'MCP 邮件'}[detail.transport];
        status.textContent = (detail.synthetic ? '合成数据 · ' : '') + channel +
          (detail.report_source==='original' ? ' · 已核验原件' : ' · 旧任务重建');
        text(preview, 'p', '发件人　' + detail.sender);
        text(preview, 'p', '收件人　' + detail.recipients.join('、'));
        const panel = text(preview, 'div', '', 'review-content');
        if (detail.charts?.length) {
          const charts = text(panel, 'details', '');
          text(charts, 'summary', '查看本轮图表（' + detail.charts.length + '）');
          for (const chart of detail.charts) {
            const figure = text(charts, 'figure', '');
            const image = document.createElement('img');
            image.alt = chart.title;
            image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(chart.svg);
            figure.append(image);
            text(figure, 'figcaption', chart.caption);
          }
        }
        text(panel, 'small', '预测报告正文 · 可滚动查看', 'hint');
        const report = text(panel, 'pre', detail.report);
        report.tabIndex = 0;
        report.setAttribute('aria-label', '待复核的预测报告');
        if (!buttons.querySelector('[data-action=skip]').disabled) send.disabled = false;
      } catch (error) {
        if (!current()) return;
        status.textContent = error.message;
        const retry = text(preview, 'button', '重新读取报告', 'btn tiny');
        retry.type = 'button';
        retry.onclick = load;
      }
    };
    queueMicrotask(load);
  }
  return {labels, configure, inputs, show};
})();
