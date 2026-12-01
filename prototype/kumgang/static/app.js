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
      const active = control.dataset.printTarget === printScope.value;
      control.closest(".field").hidden = !active;
      control.disabled = !active;
      control.required = active && (control.dataset.printTarget !== "selected" || !hasNumbers);
    }
  };
  printScope.addEventListener("change", update);
  for (const control of alternateNumbers) control.addEventListener("input", update);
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
