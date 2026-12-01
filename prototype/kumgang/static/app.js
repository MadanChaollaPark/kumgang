"use strict";

function isEditing(element) {
  return element instanceof HTMLElement &&
    (element.matches("input, textarea, select") || element.isContentEditable);
}

document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey) return;

  if (event.altKey && /^(Digit[0-9]|Key[MSNYKTG])$/.test(event.code)) {
    const shortcut = document.querySelector(`[data-shortcut="${event.code.slice(-1)}"]`);
    if (shortcut) {
      event.preventDefault();
      shortcut.click();
    }
    return;
  }

  if (!event.altKey && event.key === "/" && !isEditing(event.target)) {
    const search = document.querySelector("[data-search]");
    event.preventDefault();
    if (search) search.focus();
    else window.location.assign("/chukwon");
  }

  if (!event.altKey && event.key === "Escape" &&
      !(event.target instanceof Element && event.target.matches("select"))) {
    const back = document.querySelector("[data-back-link]");
    if (back) {
      event.preventDefault();
      back.click();
    }
  }
});

document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

const error = document.querySelector("[role=alert]");
if (error) {
  error.focus();
} else if (window.location.hash) {
  const destination = document.getElementById(window.location.hash.slice(1));
  if (destination) {
    destination.tabIndex = -1;
    destination.focus();
  }
}

document.querySelectorAll("[data-free-slots]").forEach((toggle) => {
  const slots = toggle.closest("fieldset").querySelectorAll(".slot.occupied");
  toggle.addEventListener("change", () => {
    slots.forEach((slot) => { slot.hidden = toggle.checked; });
  });
});

const intakeType = document.querySelector("[data-intake-type]");
if (intakeType) {
  const lampFields = document.querySelector("[data-lamp-fields]");
  const count = lampFields.querySelector("[data-lamp-count]");
  const update = () => {
    const active = intakeType.value === "등접수";
    lampFields.hidden = !active;
    count.required = active;
    count.min = active ? "1" : "0";
  };
  intakeType.addEventListener("change", update);
  update();
}

for (const accountForm of document.querySelectorAll("[data-account-form]")) {
  const direction = accountForm.querySelector("[data-account-direction]");
  const root = accountForm.querySelector("[data-account-root]");
  const middle = accountForm.querySelector("[data-account-middle]");
  const leaf = accountForm.querySelector("[data-account-leaf]");

  function filter(select, matches) {
    for (const option of select.options) {
      const visible = !option.value || matches(option.dataset);
      option.hidden = !visible;
      option.disabled = !visible;
    }
    if (select.selectedOptions[0]?.disabled) select.value = "";
  }

  function update() {
    filter(root, (option) => option.direction === direction.value);
    filter(middle, (option) => option.direction === direction.value && (!root.value || option.parent === root.value));
    filter(leaf, (option) => option.direction === direction.value &&
      (!root.value || option.root === root.value) && (!middle.value || option.parent === middle.value));
  }

  for (const select of [direction, root, middle]) select.addEventListener("change", update);
  update();
}

const period = document.querySelector("[data-report-period]");
if (period) {
  const end = document.querySelector("[data-report-end]");
  const update = () => {
    const custom = period.value === "기간";
    end.closest(".field").hidden = !custom;
    end.disabled = !custom;
    end.required = custom;
  };
  period.addEventListener("change", update);
  update();
}

const printButton = document.querySelector("[data-print-button]");
if (printButton) printButton.addEventListener("click", () => window.print());

const printScope = document.querySelector("[data-print-scope]");
if (printScope) {
  const targets = printScope.form.querySelectorAll("[data-print-target]");
  const alternateNumbers = ["household", "household_ids", "ids", "number_first", "number_last"]
    .map((name) => printScope.form.elements.namedItem(name))
    .filter(Boolean);
  const update = () => {
    const hasNumbers = alternateNumbers.some((control) => control.value.trim());
    for (const control of targets) {
      const target = control.dataset.printTarget;
      const required = target === printScope.value;
      const optionalEvent = target === "event" && ["search", "selected"].includes(printScope.value);
      const active = required || optionalEvent;
      control.closest(".field").hidden = !active;
      control.disabled = !active;
      control.required = required && (target !== "selected" || !hasNumbers);
    }
  };
  printScope.addEventListener("change", update);
  for (const control of alternateNumbers) control.addEventListener("input", update);
  update();
}

const printFormat = document.querySelector("[data-print-format]");
if (printFormat) {
  const lanternOptions = printFormat.form.querySelector("[data-lantern-options]");
  const update = () => {
    lanternOptions.hidden = printFormat.value !== "lamp";
    lanternOptions.disabled = lanternOptions.hidden;
  };
  printFormat.addEventListener("change", update);
  update();
}

const selectionForm = document.querySelector("[data-selection-form]");
if (selectionForm) {
  const choices = selectionForm.querySelectorAll('input[name="household_ids"]');
  const actions = selectionForm.querySelectorAll("[data-selection-action], button[name='action']:not([data-all-matches])");
  const update = () => {
    const selected = [...choices].some((choice) => choice.checked);
    for (const action of actions) action.disabled = !selected;
  };
  selectionForm.addEventListener("change", update);
  update();
}

const ledgerBatch = document.querySelector("[data-ledger-batch]");
if (ledgerBatch) {
  const all = ledgerBatch.querySelector("[data-ledger-batch-all]");
  const count = ledgerBatch.querySelector("[data-ledger-batch-count]");
  const review = ledgerBatch.querySelector("[data-ledger-batch-review]");
  const choice = ledgerBatch.querySelector("[data-ledger-batch-action]");
  const dateInput = ledgerBatch.querySelector("[data-ledger-batch-date]");
  const rows = [...ledgerBatch.elements].filter((element) => element.name === "ledger_ids");
  const updateSelection = () => {
    const selected = rows.filter((row) => row.checked).length;
    all.checked = selected === rows.length;
    all.indeterminate = selected > 0 && selected < rows.length;
    count.textContent = `${selected.toLocaleString("ko-KR")}건 선택`;
    review.disabled = selected === 0;
  };
  const updateDate = () => {
    if (!dateInput) return;
    const changingDate = choice.value === "date";
    dateInput.closest(".field").hidden = !changingDate;
    dateInput.disabled = !changingDate;
    dateInput.required = changingDate;
  };
  all.addEventListener("change", () => {
    for (const row of rows) row.checked = all.checked;
    updateSelection();
  });
  for (const row of rows) row.addEventListener("change", updateSelection);
  choice.addEventListener("change", updateDate);
  updateSelection();
  updateDate();
}

const smsAudience = document.querySelector("[data-sms-audience]");
if (smsAudience) {
  const groups = smsAudience.form.querySelector("[data-sms-modum]");
  const households = smsAudience.form.querySelector("[data-sms-households]");
  const update = () => {
    const byGroup = smsAudience.value === "modum";
    groups.closest(".field").hidden = !byGroup;
    groups.disabled = !byGroup;
    groups.required = byGroup;
    households.hidden = byGroup;
    households.disabled = byGroup;
  };
  smsAudience.addEventListener("change", update);
  update();
}

const roadLookup = document.querySelector("[data-road-lookup]");
if (roadLookup) {
  const query = roadLookup.querySelector("[data-road-lookup-query]");
  const submit = roadLookup.querySelector("[data-road-lookup-submit]");
  const status = roadLookup.querySelector("[data-road-lookup-status]");
  const choices = roadLookup.querySelector("[data-road-lookup-choices]");
  const form = roadLookup.closest("form");
  const postalCode = form.elements.namedItem("zipcode");
  const roadAddress = form.elements.namedItem("road_addr");
  const detail = form.elements.namedItem("addr_detail");
  let searchGeneration = 0;

  function addChoice(result) {
    const choice = document.createElement("button");
    choice.type = "button";
    choice.className = "quiet";
    choice.textContent = result.textContent;
    choice.addEventListener("click", () => {
      postalCode.value = result.dataset.roadResultZip;
      roadAddress.value = result.dataset.roadResultAddress;
      status.textContent = "우편번호와 도로명주소를 채웠습니다.";
      detail.focus();
    });
    choices.append(choice);
  }

  async function searchRoadAddresses() {
    const generation = ++searchGeneration;
    choices.replaceChildren();
    status.textContent = "저장 주소를 찾고 있습니다.";
    try {
      const params = new URLSearchParams({ q: query.value.trim() });
      const response = await fetch(`/chukwon/road-addresses?${params}`);
      if (!response.ok && response.status !== 422) throw new Error("Lookup failed");
      const documentText = await response.text();
      if (generation !== searchGeneration) return;
      const fragment = new DOMParser().parseFromString(documentText, "text/html")
        .querySelector("[data-road-lookup-response]");
      if (!fragment) throw new Error("Lookup response missing");
      status.textContent = fragment.querySelector("[data-road-result-status]").textContent;
      for (const result of fragment.querySelectorAll("[data-road-result-zip]")) addChoice(result);
    } catch {
      if (generation === searchGeneration) status.textContent = "저장 주소를 불러오지 못했습니다. 주소를 직접 입력할 수 있습니다.";
    }
  }

  query.addEventListener("input", () => {
    searchGeneration++;
    choices.replaceChildren();
    status.textContent = "";
  });
  query.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    searchRoadAddresses();
  });
  submit.addEventListener("click", searchRoadAddresses);
  roadLookup.hidden = false;
}
