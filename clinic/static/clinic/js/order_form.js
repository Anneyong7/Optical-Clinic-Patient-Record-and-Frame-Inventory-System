(function () {
  const formEl = document.getElementById('orderCreateForm');
  const priceDataEl = document.getElementById('frame-prices-data');
  if (!formEl || !priceDataEl) return;

  const framePrices = JSON.parse(priceDataEl.textContent || '{}');
  const frameSelect = document.getElementById(formEl.dataset.frameId);
  const framePriceInput = document.getElementById(formEl.dataset.framePriceId);
  const patientSelect = document.getElementById(formEl.dataset.patientId);
  const rxSelect = document.getElementById(formEl.dataset.prescriptionId);
  const lensInput = document.getElementById(formEl.dataset.lensId);

  if (frameSelect && framePriceInput) {
    frameSelect.addEventListener('change', function () {
      const price = framePrices[this.value];
      framePriceInput.value = price !== undefined ? price : '0.00';
    });
    if (!framePriceInput.value && frameSelect.value && framePrices[frameSelect.value]) {
      framePriceInput.value = framePrices[frameSelect.value];
    }
  }

  if (patientSelect && rxSelect) {
    patientSelect.addEventListener('change', async function () {
      const pid = this.value;
      rxSelect.innerHTML = '<option value="">---------</option>';
      if (!pid) return;
      try {
        const resp = await fetch(`/api/patients/${pid}/prescriptions/`);
        if (!resp.ok) return;
        const data = await resp.json();
        data.prescriptions.forEach((rx, idx) => {
          const opt = document.createElement('option');
          opt.value = rx.id;
          opt.textContent = rx.label;
          if (idx === 0) {
            opt.selected = true;
            if (lensInput && !lensInput.value && rx.lens_recommendation) {
              lensInput.value = rx.lens_recommendation;
            }
          }
          rxSelect.appendChild(opt);
        });
      } catch (e) {
        console.error(e);
      }
    });
  }
})();
