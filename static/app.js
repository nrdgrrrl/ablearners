(function () {
  const answerForms = document.querySelectorAll('[data-answer-form]');
  answerForms.forEach((form) => {
    form.addEventListener('submit', (event) => {
      const submitter = event.submitter;
      if (submitter && submitter.name) {
        const preservedValue = document.createElement('input');
        preservedValue.type = 'hidden';
        preservedValue.name = submitter.name;
        preservedValue.value = submitter.value;
        form.appendChild(preservedValue);
      }
      form.querySelectorAll('button').forEach((button) => { button.disabled = true; });
    });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      document.querySelectorAll('.flash').forEach((flash) => flash.remove());
      return;
    }
    if (document.activeElement && ['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
    if (event.key === 'Enter') {
      const next = document.querySelector('.next-button');
      if (next) { event.preventDefault(); next.click(); }
      return;
    }
    const form = document.querySelector('[data-answer-form]');
    if (!form) return;
    if (['1', '2', '3', '4'].includes(event.key)) {
      const button = form.querySelectorAll('button')[Number(event.key) - 1];
      if (button) { event.preventDefault(); button.click(); }
    }
  });
  document.querySelectorAll('[data-confirm-submit]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm('Submit this exam? Unanswered questions will be scored incorrect.')) event.preventDefault();
    });
  });
  document.querySelectorAll('[data-reset-form]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm('Clear all learner progress and exam history?')) event.preventDefault();
    });
  });
}());
