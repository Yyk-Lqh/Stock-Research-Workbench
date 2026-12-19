/* 限隔离控制台运行。预览、保存、未授权发现与只读模拟调用。 */
(() => {
  if (location.origin !== 'http://127.0.0.1:19621') throw Error('请使用 OpenAPI 模拟服务隔离环境');
  const result = window.openApiMockQA = {stage:'running'};
  const expect = (value, label) => { if (!value) throw Error(label); };
  const wait = async (read, label) => {
    const deadline = Date.now() + 24000;
    while (Date.now() < deadline) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 60));
    }
    throw Error('超时 ' + label);
  };
  const button = label => [...document.querySelectorAll('dialog[open] button')].find(item => item.textContent.trim() === label);
  const profiles = async () => (await api('mcp')).filter(item => item.args?.includes('mcp_server.openapi_mock'));
  async function preview(local = false) {
    document.getElementById('openapi-mock').click();
    const form = await wait(() => document.querySelector('.tools-dialog-mock[open] form'), '预览表单');
    if (local) {
      const source = form.querySelector('select');
      source.value = 'get-demo';
      source.dispatchEvent(new Event('change'));
    }
    form.requestSubmit();
    await wait(() => button('保存并查看服务') && !button('保存并查看服务').disabled, '预览规范');
    expect(form.textContent.includes('demo_quote') && form.textContent.includes('GET /quotes/{symbol}'), '未展示接口名与路径');
    expect(form.textContent.includes('symbol（路径，必填）'), '缺少必填说明');
    expect(form.textContent.includes('symbol（路径，必填） string') &&
      form.textContent.includes('days（查询，可选） integer') &&
      form.textContent.includes('X-Region（请求头，可选） string'), '未核对路径、查询及请求头的输入类型');
    form.querySelector('details summary').click();
    expect(form.querySelector('details').open && form.textContent.includes('data.close　number') &&
      form.textContent.includes('data.symbol　string'),'未展示可映射的输出字段和类型');
    return form;
  }
  async function grantAndCall(form, local) {
    form.requestSubmit();
    const inspect = await wait(() => button('测试与发现'), '服务详情');
    const profile = (await profiles()).find(item => item.args.includes('--port') === local);
    expect(profile && !profile.allowed_tools.length, '应默认拒绝授权');
    inspect.click();
    const row = await wait(() => document.querySelector('.tools-dialog-mcp-discovery[open] .tools-discovery-row'), '发现工具');
    expect(row.textContent.includes('demo_quote') && row.textContent.includes('未授权'), '发现的信息不符');
    button('编辑授权').click();
    const grant = await wait(() => document.querySelector('.tools-dialog-mcp[open] form'), '编辑授权');
    grant.querySelector('[data-mcp-tool="demo_quote"]').value = 'read';
    grant.requestSubmit();
    await wait(() => !grant.isConnected, '复核工具');
    return api('mcp/' + profile.id + '/call', 'POST', {tool:'demo_quote',arguments:{symbol:'DEMO.SZ',days:3}});
  }
  (async () => {
    await wait(() => memoryKey && consoleConfigState === 'ready', '控制台加载');
    const form = await preview();
    expect(!(await profiles()).length, '预览前不应保存配置');
    result.call = await grantAndCall(form, false);
    expect(result.call.synthetic && result.call.data.close === 12.5, '缺少模拟标记或结果错误');
    expect(result.call.request.path === '/quotes/DEMO.SZ?days=3', '请求参数错误');
    const local = await preview(true);
    expect(local.textContent.includes('127.0.0.1 端口'), '预览未显示本机许可目标');
    expect((await profiles()).length === 1, '本机预览提前创建配置');
    result.stage = 'local-get';
    await wait(() => window.openApiMockContinue === 'local-get', '本机预览截图');
    result.http = await grantAndCall(local, true);
    expect(result.http.synthetic && result.http.data.close === 19.75 && !result.http.request, '本机 GET 结果错误或回显请求');
    await preview(true);
    result.stage = 'passed';
  })().catch(error => { result.stage = 'failed'; result.error = error.stack; });
})();
