document.addEventListener("DOMContentLoaded", () => {
  const university = document.getElementById("academic-university");

  const fields = [
    document.getElementById("academic-campus"),
    document.getElementById("academic-faculty"),
    document.getElementById("academic-department"),
    document.getElementById("academic-programme"),
    document.getElementById("academic-level"),
  ];

  if (!university || fields.some((field) => !field)) return;

  const placeholders = [
    "Select campus",
    "Select faculty",
    "Select department",
    "Select programme",
    "Select level",
  ];

  function resetField(index) {
    const field = fields[index];
    field.innerHTML = "";

    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = placeholders[index];

    field.appendChild(placeholder);
    field.disabled = true;

    for (let i = index + 1; i < fields.length; i += 1) {
      resetField(i);
    }
  }

  async function loadField(index, parentId, selectedId = "") {
    const field = fields[index];
    resetField(index);

    if (!parentId) return;

    const endpoint = field.dataset.endpoint.replace(
      "__ID__",
      encodeURIComponent(parentId)
    );

    try {
      const response = await fetch(endpoint, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });

      if (!response.ok) {
        throw new Error("Unable to load academic options.");
      }

      const options = await response.json();

      options.forEach((item) => {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = item.name;
        field.appendChild(option);
      });

      field.disabled = options.length === 0;

      if (selectedId && options.some((item) => item.id === selectedId)) {
        field.value = selectedId;
      }
    } catch (error) {
      console.error(error);
      field.disabled = true;
    }
  }

  university.addEventListener("change", async () => {
    fields.forEach((_, index) => resetField(index));

    if (university.value) {
      await loadField(0, university.value);
    }
  });

  fields.forEach((field, index) => {
    field.addEventListener("change", async () => {
      for (let i = index + 1; i < fields.length; i += 1) {
        resetField(i);
      }

      if (field.value && index + 1 < fields.length) {
        await loadField(index + 1, field.value);
      }
    });
  });

  // Restore saved selections from top to bottom.
  async function restoreSelections() {
    if (!university.value) return;

    let parentId = university.value;

    for (let index = 0; index < fields.length; index += 1) {
      const selectedId = fields[index].dataset.selected || "";

      await loadField(index, parentId, selectedId);

      if (!fields[index].value) break;

      parentId = fields[index].value;
    }
  }

  restoreSelections();
});