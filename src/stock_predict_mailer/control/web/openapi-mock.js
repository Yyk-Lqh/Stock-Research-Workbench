/* 本机预览与显式保存分开。 */
(() => {
  const opener = document.getElementById('openapi-mock');
  if (!opener) return;
  opener.onclick = () => {
    const dialog = document.createElement('dialog');
    dialog.className = 'tools-dialog tools-dialog-mock';
    dialog.setAttribute('aria-labelledby', 'mock-heading');
    dialog.innerHTML = `
      <header class="tools-dialog-head">
        <div><p class="tools-kicker">工具中心</p><h2 id="mock-heading">接入 OpenAPI 测试服务</h2>
          <p class="tools-dialog-subtitle">默认返回固定示例。可选本机 GET，仅连接控制台许可的测试端口，忽略规范中的服务地址。路径会保存到工作区，请勿使用凭据或私有数据。</p>
        </div><button type="button" class="tools-dialog-close" aria-label="关闭">×</button>
      </header>
      <form class="tools-dialog-form">
        <section class="tools-form-section">
          <label class="tools-field"><span class="tools-field-label">规范来源</span>
            <select class="tools-input"><option value="demo">固定示例 · 内置行情</option><option value="file">固定示例 · JSON 或 YAML 文件</option>
              <option value="get-demo">本机 GET · 内置行情规范</option><option value="get-file">本机 GET · JSON 或 YAML 文件</option></select>
          </label>
          <label class="tools-field" hidden><span class="tools-field-label">控制台所在电脑的文件绝对路径</span>
            <input type="text" class="tools-input" maxlength="2000" placeholder="例如 D:/research/demo.yaml" autocomplete="off" spellcheck="false">
          </label>
          <p class="tools-field-hint"></p>
        </section>
        <section class="tools-form-section" hidden><h3>只读接口</h3><div></div>
          <p class="tools-field-hint">新服务默认未授权。保存后从服务详情选择“测试与发现”，核对参数并授予只读权限。使用前还需主 Agent 授权。</p>
        </section>
        <footer class="tools-dialog-foot"><p class="tools-dialog-status" role="status"></p>
          <span class="tools-dialog-foot-spacer"></span><button type="submit" class="tools-primary-button">预览接口</button>
        </footer>
      </form>`;
    const form = dialog.querySelector('form'), source = form.querySelector('select'), input = form.querySelector('input');
    const status = form.querySelector('[role=status]'), submit = form.querySelector('button');
    const preview = form.querySelectorAll('section')[1];
    const scope = AnalysisMode.capture();
    let sha256;
    function reset() {
      sha256 = undefined;
      preview.hidden = true;
      input.closest('label').hidden = !(input.required = source.value.endsWith('file'));
      form.querySelector('p').textContent = input.required ?
        '限 128 KiB。OpenAPI 3.0 或 3.1，须有 operationId、200 JSON 内联 schema。固定示例还须有 example。' :
        '示例参数 {"symbol":"DEMO.SZ","days":3}，用于验证调用、授权与工作流。';
      status.textContent = '';
      submit.textContent = '预览接口';
    }
    reset();
    source.onchange = input.oninput = reset;
    dialog.querySelector('.tools-dialog-close').onclick = () => dialog.close();
    dialog.onclose = () => dialog.remove();
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      if (!AnalysisMode.current(scope)) return dialog.close();
      submit.disabled = source.disabled = input.disabled = true;
      status.textContent = sha256 ? '正在保存…' : '正在检查规范…';
      try {
        const body = input.required ? {path: input.value.trim(), sha256} : {sha256};
        if (source.value.startsWith('get-')) body.local_get = true;
        const result = await api('mcp/presets/openapi-mock', 'POST', body, AbortSignal.timeout(10000), scope);
        if (!dialog.open || !AnalysisMode.current(scope)) return dialog.close();
        if (result.profile) {
          await ToolsCenter.refresh();
          if (!dialog.open || !AnalysisMode.current(scope)) return dialog.close();
          dialog.close();
          ToolsCenter.service(result.profile);
          return;
        }
        sha256 = result.sha256;
        preview.querySelector('h3').textContent = result.port ? '本机 GET · 127.0.0.1 端口 ' + result.port : '只读接口 · 固定示例';
        const locations = {path:'路径', query:'查询', header:'请求头'};
        preview.querySelector('div').replaceChildren(...result.operations.map(op => {
          const row = document.createElement('article');
          const params = Object.entries(op.parameters).map(([key, value]) =>
            key + '（' + locations[value] + (op.required.includes(key) ? '，必填' : '，可选') + '） ' + op.input_types[key]);
          row.style.overflowWrap = 'anywhere';
          text(row,'strong',op.name+' · GET '+op.path);
          text(row,'p',params.length ? '输入　'+params.join(' · ') : '无需输入');
          const details=document.createElement('details');
          text(details,'summary','输出字段 · 最多预览 64 项');
          for (const item of op.output_paths) text(details,'p',item.path+'　'+item.types.join(' / '));
          row.append(details);
          return row;
        }));
        preview.hidden = false;
        status.textContent = '已校验 ' + result.operations.length + ' 个接口';
        submit.textContent = '保存并查看服务';
      } catch (error) {
        reset();
        status.textContent = error.message;
      } finally { submit.disabled = source.disabled = input.disabled = false; }
    };
    document.body.append(dialog);
    dialog.showModal();
    source.focus();
  };
})();
