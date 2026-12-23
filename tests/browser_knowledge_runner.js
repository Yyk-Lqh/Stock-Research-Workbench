/* Adapt the standalone browser assertions to the gstack console test runner. */
window.runKnowledgeFixture = name => {
  const qa = window.knowledgeSuiteQA = {stage:'running',checks:[]};
  const run = async () => {
    if (location.hostname !== '127.0.0.1' || !['19671','19672','19673','19674','19675','19679'].includes(location.port))
      throw Error('Use only a disposable test console.');
    if (name === 'kb-segments') {
      const preview = await window.verifyKnowledgeSegmentation(false);
      return {...preview,...await window.verifyKnowledgeSegmentation(true)};
    }
    if (name === 'kb-companies') return window.verifyKnowledgeCompanyLabels();
    if (name === 'kb-wizard') return window.verifyKnowledgeImportFlow();
    if (name === 'kb-wizard-paused') return window.verifyKnowledgeImportFlow({pausedWorker:true});
    if (name === 'kb-late-receipt') {
      await window.knowledgeImportQA.lateUpload();
      return {lateReceipt:true};
    }
    if (name !== 'kb-sources') throw Error('Unknown console case');
    const marker = 'browser.knowledge.source-progress';
    if (!sessionStorage.getItem(marker)) {
      for (const step of ['create','upload','notionUnbound','notionBind','notionImport','webUnconfigured','webImport']) {
        qa.current = step;
        await window.knowledgeImportQA[step]();
        qa.checks.push(step);
      }
      sessionStorage.setItem(marker,JSON.stringify(qa.checks));
      qa.stage='reload';
      return;
    }
    qa.checks=JSON.parse(sessionStorage.getItem(marker));
    for(const step of ['afterRefresh','existingLibrary']) {
      qa.current=step;
      await window.knowledgeImportQA[step]();
      qa.checks.push(step);
    }
    qa.current='evidence';
    return window.knowledgeCutoverQA();
  };
  run().then(result => {
    if (qa.stage==='reload') return;
    if (!result) throw Error('No evidence returned');
    qa.result=result;qa.stage='passed';
  }).catch(error=>{qa.error=String(error);qa.stack=error.stack;qa.stage='failed';});
};
