/* Only counts and fixed descriptions are safe to copy into a review. */
window.McpDraftReview = (form,transport,timeout,env,token,grants,status) => {
  const section = text(form,'section','','tools-form-section');
  const label = text(section,'label','','tools-switch');
  const toggle = document.createElement('input');
  toggle.type = 'checkbox';
  label.append(toggle,document.createTextNode('核对将保存的连接与工具授权'));
  const summary = text(section,'p','','tools-field-hint');
  summary.dataset.mcpReview = '';
  summary.setAttribute('role','status');
  function render() {
    summary.hidden = !toggle.checked;
    if (summary.hidden) { summary.textContent=''; return; }
    const local = transport.value==='stdio';
    const values = Array.from(grants.values(),item=>item.select.value);
    const count = value=>values.filter(item=>item===value).length;
    const delay = Number(timeout.value)||30;
    summary.textContent = [
      local?'本机进程 · 核对程序和参数来源':'HTTP 连接 · 核对服务端点',
      Number.isInteger(delay)&&delay>=1&&delay<=120?'超时 '+delay+' 秒':'超时设置待核对',
      local ? (env.value.trim()?'本次更新环境变量':'本次未填环境变量') :
        (token.value?'本次填写凭据':'本次未填凭据'),
      '只读 '+count('read')+' 项，邮件投递 '+count('email')+' 项，拒绝 '+count('deny')+' 项',
      '此处只核对草稿。使用工具前仍需检查已保存的契约和角色权限。'
    ].join('。');
  }
  form.addEventListener('input',render);
  form.addEventListener('change',render);
  render();
  status.tabIndex = -1;
  status.setAttribute('role','status');
  return message => {
    if (!status.closest('dialog[open]')) return;
    status.dataset.state = 'error';
    status.textContent = message;
    status.focus({preventScroll:true});
    status.parentElement.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  };
};
